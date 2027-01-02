# -*- coding: utf-8 -*-
"""
Structured topology intermediate-layer exporter (`diagram-topology/v1`).

Extracts nodes (cards / accent nodes / banners), pixel-verified connectors/edges
(never hallucinated), annotations (page title / footnote), and optional Mermaid
flowchart output so downstream AI agents can inspect or re-author the diagram.

Usage:
    python export_topology.py <image> --spec spec.json --out topology.json
                              [--mermaid-out diagram.mmd]
"""
import argparse
import json
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import VERSION, detect_canvas_polarity, ensure_utf8_stdio, rgb_to_hsv_metrics


def _rect_center(box):
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


def _point_in_rect(px, py, box, pad=2):
    return (box[0] - pad <= px <= box[2] + pad) and (box[1] - pad <= py <= box[3] + pad)


def _median_hex(arr, box):
    h, w = arr.shape[:2]
    x0 = max(0, int(box[0]))
    y0 = max(0, int(box[1]))
    x1 = min(w - 1, int(box[2]))
    y1 = min(h - 1, int(box[3]))
    if x1 <= x0 or y1 <= y0:
        return '#FFFFFF'
    reg = arr[y0:y1 + 1, x0:x1 + 1].reshape(-1, 3)
    med = np.median(reg, axis=0).astype(int)
    return '#%02X%02X%02X' % tuple(int(v) for v in med)


def _edge_distance_to_rect(px, py, box):
    dx = max(box[0] - px, 0.0, px - box[2])
    dy = max(box[1] - py, 0.0, py - box[3])
    return float((dx * dx + dy * dy) ** 0.5)


def _extract_nodes_and_annotations(arr, spec):
    W, H = spec['size']
    raw_nodes = []
    for c in spec.get('cards', []):
        cw, ch = c[2] - c[0] + 1, c[3] - c[1] + 1
        if cw > 0.80 * W or ch > 0.80 * H:
            continue
        raw_nodes.append({'kind': 'card', 'bbox': [int(v) for v in c]})
    for b in spec.get('accent_blocks', []):
        bw = b[2] - b[0] + 1
        kind = 'banner' if bw > 0.65 * W else 'node'
        raw_nodes.append({'kind': kind, 'bbox': [int(v) for v in b]})

    raw_nodes.sort(key=lambda n: (n['bbox'][1], n['bbox'][0]))
    nodes = []
    for idx, rn in enumerate(raw_nodes, start=1):
        box = rn['bbox']
        cx, cy = _rect_center(box)
        nodes.append({
            'id': f'N{idx}',
            'kind': rn['kind'],
            'bbox': box,
            'center': [round(cx, 1), round(cy, 1)],
            'fill_colour': _median_hex(arr, box),
            'title': '',
            'lines': [],
            'text_block_indices': [],
            'has_icon': False,
            'icon_bbox': None,
        })

    # Attach icons
    for ic in spec.get('icon_boxes', []):
        icx, icy = _rect_center(ic)
        for node in nodes:
            if _point_in_rect(icx, icy, node['bbox'], pad=4):
                node['has_icon'] = True
                node['icon_bbox'] = [int(v) for v in ic]
                break

    # Attach text blocks to containing nodes; leftover -> annotations
    annotations = []
    for tidx, tb in enumerate(spec.get('text_blocks', [])):
        tbox = [tb['x'], tb['y'], tb['x'] + tb['w'], tb['y'] + tb['h']]
        tcx, tcy = _rect_center(tbox)
        owner = None
        if tb.get('source') != 'page':
            for node in nodes:
                if _point_in_rect(tcx, tcy, node['bbox'], pad=6):
                    owner = node
                    break
        txt = str(tb.get('text') or '').strip()
        if owner is not None:
            owner['text_block_indices'].append(tidx)
            if txt:
                owner['lines'].append(txt)
                if not owner['title'] and (tb.get('bold') or len(owner['lines']) == 1):
                    owner['title'] = txt
        else:
            if tcy < 0.16 * H:
                role = 'page_title'
            elif tcy > 0.86 * H:
                role = 'footnote'
            else:
                role = 'label'
            annotations.append({
                'text_block_index': tidx,
                'role': role,
                'text': txt,
                'bbox': [int(round(v)) for v in tbox],
            })

    for node in nodes:
        if not node['title'] and node['lines']:
            node['title'] = node['lines'][0]
    return nodes, annotations


def _detect_edges(arr, spec, nodes):
    if len(nodes) < 2:
        return []
    H, W = arr.shape[:2]
    _, _, bg_lum = detect_canvas_polarity(arr)
    lum, _, chroma = rgb_to_hsv_metrics(arr)

    fg = (np.abs(lum - bg_lum) > 25.0) | (chroma > 45.0)

    # Mask out all nodes (slightly shrunk inward so arrows touching borders stay intact)
    excl = np.zeros((H, W), bool)
    for node in nodes:
        x0, y0, x1, y1 = node['bbox']
        excl[max(0, y0 - 2):min(H, y1 + 3), max(0, x0 - 2):min(W, x1 + 3)] = True
    # Exclude page text rects (titles / footnotes)
    for r in spec.get('page_text_rects', []):
        excl[max(0, int(r[1]) - 4):min(H, int(r[3]) + 5),
             max(0, int(r[0]) - 4):min(W, int(r[2]) + 5)] = True
    # Exclude explicit text blocks sitting on page
    for tb in spec.get('text_blocks', []):
        if tb.get('source') == 'page':
            excl[max(0, int(tb['y']) - 6):min(H, int(tb['y'] + tb['h']) + 7),
                 max(0, int(tb['x']) - 6):min(W, int(tb['x'] + tb['w']) + 7)] = True

    cand = fg & (~excl)
    # Slight dilation bridges tiny gaps between shaft and arrowhead
    cand = ndimage.binary_dilation(cand, np.ones((3, 3), bool))
    lab, _ = ndimage.label(cand)
    max_snap = max(56.0, 0.06 * max(W, H))

    edges = []
    seen = set()
    for i, sl in enumerate(ndimage.find_objects(lab), start=1):
        comp = (lab[sl] == i)
        area = int(comp.sum())
        if area < 45:
            continue
        x0, y0 = sl[1].start, sl[0].start
        x1, y1 = sl[1].stop - 1, sl[0].stop - 1
        bw, bh = x1 - x0 + 1, y1 - y0 + 1
        # Skip huge stray background regions
        if bw > 0.75 * W and bh > 0.75 * H:
            continue

        if bh >= bw * 1.15:
            orientation = 'vertical'
            cx = (x0 + x1) / 2.0
            p_start, p_end = (cx, float(y0)), (cx, float(y1))
            band = max(4, bh // 4)
            w_start = float(comp[:band, :].any(axis=0).sum())
            w_end = float(comp[-band:, :].any(axis=0).sum())
        elif bw >= bh * 1.15:
            orientation = 'horizontal'
            cy = (y0 + y1) / 2.0
            p_start, p_end = (float(x0), cy), (float(x1), cy)
            band = max(4, bw // 4)
            w_start = float(comp[:, :band].any(axis=1).sum())
            w_end = float(comp[:, -band:].any(axis=1).sum())
        else:
            orientation = 'diagonal'
            p_start, p_end = (float(x0), float(y0)), (float(x1), float(y1))
            w_start = w_end = 0.0

        def _snap(pt):
            best_id, best_d = None, 1e9
            for n in nodes:
                d = _edge_distance_to_rect(pt[0], pt[1], n['bbox'])
                if d < best_d:
                    best_d, best_id = d, n['id']
            return best_id, best_d

        src_id, d_src = _snap(p_start)
        dst_id, d_dst = _snap(p_end)
        if not src_id or not dst_id or src_id == dst_id:
            continue
        if d_src > max_snap or d_dst > max_snap:
            continue

        directed = False
        if w_end > w_start * 1.35 and w_end - w_start >= 4:
            directed = True
        elif w_start > w_end * 1.35 and w_start - w_end >= 4:
            directed = True
            src_id, dst_id = dst_id, src_id
            p_start, p_end = p_end, p_start

        key = (src_id, dst_id)
        if key in seen:
            continue
        seen.add(key)
        dist_penalty = min(0.30, (d_src + d_dst) / (2.0 * max_snap) * 0.25)
        conf = round(max(0.65, min(0.98, 0.95 - dist_penalty)), 2)
        edges.append({
            'id': f'E{len(edges) + 1}',
            'from': src_id,
            'to': dst_id,
            'orientation': orientation,
            'directed': directed,
            'bbox': [int(x0), int(y0), int(x1), int(y1)],
            'confidence': conf,
        })
    return edges


def extract_topology(image_path, spec):
    """Build a `diagram-topology/v1` dict from source image + spec dict."""
    with Image.open(image_path) as im:
        arr = np.asarray(im.convert('RGB'))
    is_dark, _, _ = detect_canvas_polarity(arr)
    nodes, annotations = _extract_nodes_and_annotations(arr, spec)
    edges = _detect_edges(arr, spec, nodes)
    return {
        'schema': 'diagram-topology/v1',
        'version': VERSION,
        'source_image': os.path.basename(spec.get('source_image') or image_path),
        'size': [int(spec['size'][0]), int(spec['size'][1])],
        'theme': spec.get('theme') or ('dark' if is_dark else 'light'),
        'nodes': nodes,
        'edges': edges,
        'annotations': annotations,
        'stats': {
            'node_count': len(nodes),
            'edge_count': len(edges),
            'annotation_count': len(annotations),
        },
    }


def _mermaid_label(text):
    clean = str(text or '').replace('"', "'").replace('\n', ' ').strip()
    return clean or 'Node'


def topology_to_mermaid(topology):
    """Render a `diagram-topology/v1` dict into Mermaid flowchart syntax."""
    edges = topology.get('edges') or []
    horiz = sum(1 for e in edges if e.get('orientation') == 'horizontal')
    vert = sum(1 for e in edges if e.get('orientation') == 'vertical')
    direction = 'LR' if horiz > vert else 'TD'

    lines = [f'flowchart {direction}']
    for n in topology.get('nodes') or []:
        nid = n['id']
        lbl = _mermaid_label(n.get('title') or nid)
        if n.get('kind') == 'banner':
            lines.append(f'  {nid}["{lbl}"]')
        else:
            lines.append(f'  {nid}("{lbl}")')
    for e in edges:
        arrow = '-->' if e.get('directed') else '---'
        lines.append(f'  {e["from"]} {arrow} {e["to"]}')
    return '\n'.join(lines) + '\n'


def main():
    ensure_utf8_stdio()
    ap = argparse.ArgumentParser(
        description='Export structured diagram topology JSON (and optional Mermaid).'
    )
    ap.add_argument('image', help='Source diagram PNG/JPG')
    ap.add_argument('--spec', required=True, help='Path to spec.json')
    ap.add_argument('--out', required=True, help='Output topology JSON path')
    ap.add_argument('--mermaid-out', default=None, help='Optional Mermaid .mmd output path')
    args = ap.parse_args()

    with open(args.spec, encoding='utf-8') as f:
        spec = json.load(f)

    topo = extract_topology(args.image, spec)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(topo, f, ensure_ascii=False, indent=2)
    print('topology -> %s (nodes=%d, edges=%d, annotations=%d)'
          % (args.out, topo['stats']['node_count'], topo['stats']['edge_count'],
             topo['stats']['annotation_count']))

    if args.mermaid_out:
        mmd = topology_to_mermaid(topo)
        os.makedirs(os.path.dirname(os.path.abspath(args.mermaid_out)), exist_ok=True)
        with open(args.mermaid_out, 'w', encoding='utf-8') as f:
            f.write(mmd)
        print('mermaid  -> %s' % args.mermaid_out)


if __name__ == '__main__':
    main()
