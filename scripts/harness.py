# -*- coding: utf-8 -*-
"""
Self-healing Agent Harness for image-diagram-to-editable-pptx.

Runs the full deterministic pipeline (erase -> calibrate -> build_pptx ->
check_editable -> optional verify -> export_topology) with bounded automatic
diagnosis and repair loops (`max_retries=3`):
  * Healer A (RESIDUAL_TEXT): expand only offending text_rects + dilate=1
  * Healer B (PANEL_COVERAGE / NO_INK / HIT_SEARCH_CAP / WIDTH_OFF / FONT_SIZE_OOB):
              shrink box to ink, raise max_px, locally tune size_px, clamp pt band
  * Healer C (VERIFY_POS / VERIFY_SIZE): apply damped dx/dy and width-ratio fixes

Usage:
    python harness.py <image> --out out.pptx [--spec spec.json]
                      [--bg bg_clean.png] [--topology topology.json]
                      [--mermaid diagram.mmd] [--diff diff.png]
                      [--report report.json] [--max-retries 3] [--skip-verify]
"""
import argparse
import contextlib
import copy
import io
import json
import os
import re
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_pptx
import calibrate
import check_editable
import erase_text
import export_topology
import measure
import verify
from _common import VERSION, ensure_utf8_stdio, find_default_fonts, find_soffice, rgb_hex_luminance


def _has_libreoffice(explicit=None):
    try:
        find_soffice(explicit)
        return True
    except FileNotFoundError:
        return False


def _shrink_block_to_ink(arr_gray, blk, is_dark_theme):
    H, W = arr_gray.shape
    x0 = max(0, int(blk['x']))
    y0 = max(0, int(blk['y']))
    x1 = min(W, int(blk['x'] + blk['w']))
    y1 = min(H, int(blk['y'] + blk['h']))
    if x1 <= x0 + 2 or y1 <= y0 + 2:
        return False
    reg = arr_gray[y0:y1, x0:x1].astype(np.float32)
    bg_med = float(np.median(reg))
    col_lum = rgb_hex_luminance(blk.get('colour'), default=0.0)
    light = col_lum > (145.0 if is_dark_theme else 180.0)
    if light:
        m = reg > max(120.0, bg_med + 35.0)
    else:
        m = reg < min(210.0, bg_med - 35.0)
    if m.sum() < 8 or m.mean() > 0.85:
        return False
    ys, xs = np.where(m)
    nx0 = max(0, x0 + int(xs.min()) - 2)
    ny0 = max(0, y0 + int(ys.min()) - 2)
    nx1 = min(W, x0 + int(xs.max()) + 3)
    ny1 = min(H, y0 + int(ys.max()) + 3)
    if nx1 <= nx0 or ny1 <= ny0:
        return False
    blk['x'], blk['y'], blk['w'], blk['h'] = nx0, ny0, nx1 - nx0, ny1 - ny0
    return True


def _apply_text_overrides(spec, overrides):
    """Apply optional index/id -> text overrides onto spec['text_blocks']."""
    if not overrides:
        return
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            try:
                idx = int(k)
            except (TypeError, ValueError):
                continue
            if 0 <= idx < len(spec['text_blocks']) and isinstance(v, str):
                spec['text_blocks'][idx]['text'] = v
                spec['text_blocks'][idx]['needs_review'] = False
                spec['text_blocks'][idx]['review_reason'] = ''
    spec['review_queue'] = [
        q for q in spec.get('review_queue', [])
        if spec['text_blocks'][q['index']].get('needs_review')
    ]


def _local_tune_size(blk, tw, fbold, freg, min_px, max_px):
    path = fbold if blk.get('bold') else freg
    cur = int(blk.get('size_px') or min_px)
    best = None
    for s in range(max(min_px, cur - 3), min(max_px, cur + 4)):
        r = calibrate.ink_box(blk['text'], path, s)
        if r is None:
            continue
        dw_pct = abs(100.0 * (r[0] - tw) / max(tw, 1))
        cand = (dw_pct, s, r[0], r[1])
        if best is None or cand[0] < best[0]:
            best = cand
    if best is not None:
        _, s, rw, rh = best
        blk['size_px'] = s
        blk['rendered_w'] = rw
        blk['rendered_h'] = rh
        return True
    return False


def run_harness(
    image_path,
    out_pptx,
    *,
    spec_path=None,
    spec=None,
    out_bg=None,
    out_spec=None,
    out_topology=None,
    out_mermaid=None,
    out_diff=None,
    text_overrides=None,
    font_override=None,
    min_pt=8.0,
    max_pt=42.0,
    max_retries=3,
    skip_verify=False,
    soffice=None,
    include_review=True,
):
    """Run full pipeline with self-healing retry loop and return structured report."""
    out_dir = os.path.dirname(os.path.abspath(out_pptx))
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(out_pptx))[0]
    bg_path = out_bg or os.path.join(out_dir, f'{stem}_clean_bg.png')
    topo_path = out_topology
    diff_path = out_diff

    if spec is None:
        if spec_path and os.path.isfile(spec_path):
            with open(spec_path, encoding='utf-8') as f:
                work_spec = json.load(f)
        else:
            work_spec, _ = measure.measure_image(image_path, font_override=font_override)
    else:
        work_spec = copy.deepcopy(spec)

    if text_overrides:
        _apply_text_overrides(work_spec, text_overrides)

    if font_override:
        work_spec['font'] = font_override

    bold_p, reg_p, _ = find_default_fonts()
    if not bold_p or not reg_p or not os.path.isfile(bold_p) or not os.path.isfile(reg_p):
        raise RuntimeError(
            'No usable TTF/TTC font found. Set DIAGRAM_FONT_BOLD and DIAGRAM_FONT_REG.'
        )

    with Image.open(image_path) as src_im:
        src_arr = np.asarray(src_im.convert('RGB'))
        src_gray = np.asarray(src_im.convert('L'))
    H, W = src_arr.shape[:2]
    is_dark_theme = work_spec.get('theme') == 'dark'

    can_verify = (not skip_verify) and _has_libreoffice(soffice)
    diagnostics = []
    healed = False
    dilate = 0
    cal_max_px = 120
    cal_min_px = 10
    had_failure = False
    attempts_used = 0
    gates = {}
    topo = None

    # ---- Stage A: Erase with residual-text self-healing ------------------
    residual_clean = False
    for attempt in range(max_retries + 1):
        attempts_used = max(attempts_used, attempt + 1)
        mask = erase_text.build_mask(src_arr, work_spec, dilate=dilate)
        clean = erase_text.fill(mask, src_arr)
        Image.fromarray(clean).save(bg_path)
        bad_res = erase_text.check_residual(src_arr, clean, work_spec)
        if not bad_res:
            residual_clean = True
            if attempt > 0:
                healed = True
            break
        had_failure = True
        expand = 4 * (attempt + 1)
        if attempt >= 1:
            dilate = 1
        fixed_indices = []
        for idx, r, sb, sa in bad_res:
            if 0 <= idx < len(work_spec['text_rects']):
                work_spec['text_rects'][idx] = [
                    max(0, int(r[0]) - expand),
                    max(0, int(r[1]) - expand),
                    min(W - 1, int(r[2]) + expand),
                    min(H - 1, int(r[3]) + expand),
                ]
                fixed_indices.append(idx)
        diagnostics.append({
            'stage': 'erase_text',
            'attempt': attempt + 1,
            'code': 'RESIDUAL_TEXT',
            'count': len(bad_res),
            'action': f'expanded {len(fixed_indices)} rect(s) by {expand}px, dilate={dilate}',
            'indices': fixed_indices,
        })

    # ---- Stage B: Calibrate with box/cap/width self-healing --------------
    cal_problems = []
    for attempt in range(max_retries + 1):
        attempts_used = max(attempts_used, attempt + 1)
        cal_res = calibrate.calibrate_spec(
            image_path, work_spec, bold_p, reg_p,
            min_px=cal_min_px, max_px=cal_max_px,
        )
        cal_problems = list(cal_res['problems'])
        # Ignore mixed CJK/Latin width warning within <= 6%
        actionable = []
        for prob in cal_problems:
            if prob['kind'] == 'WIDTH_OFF' and prob.get('dw_pct') is not None:
                mixed = bool(re.search(
                    r'[A-Za-z0-9]\s*[\u4e00-\u9fff]|[\u4e00-\u9fff]\s*[A-Za-z0-9]',
                    prob['text'],
                ))
                if mixed and abs(prob['dw_pct']) <= 6.0:
                    continue
            actionable.append(prob)
        cal_problems = actionable
        if not cal_problems:
            if had_failure and attempt > 0:
                healed = True
            break
        if attempt >= max_retries:
            break
        had_failure = True
        actions = []
        for prob in cal_problems:
            idx = prob['index']
            blk = work_spec['text_blocks'][idx]
            if prob['kind'] in ('PANEL_COVERAGE', 'NO_INK'):
                if _shrink_block_to_ink(src_gray, blk, is_dark_theme):
                    actions.append(f'shrink[{idx}]')
            elif prob['kind'] == 'HIT_SEARCH_CAP':
                cal_max_px = min(240, cal_max_px + 60)
                actions.append(f'max_px={cal_max_px}')
            elif prob['kind'] == 'WIDTH_OFF':
                row = next((r for r in cal_res['blocks'] if r['index'] == idx), None)
                if row and row.get('target_w'):
                    if _local_tune_size(blk, row['target_w'], bold_p, reg_p, cal_min_px, cal_max_px):
                        actions.append(f'tune_size[{idx}]')
        diagnostics.append({
            'stage': 'calibrate',
            'attempt': attempt + 1,
            'code': cal_problems[0]['kind'],
            'count': len(cal_problems),
            'action': ', '.join(actions) or 'no-op',
        })
        if not actions:
            break

    # ---- Stage C: Build + Check Editable + Verify with alignment heal ----
    editable_ok = False
    skipped, suspicious = [], []
    verify_rep = None
    slide_w_in = float(work_spec.get('slide_width_in', 13.3333))
    pt_per_px = slide_w_in * 72.0 / float(work_spec['size'][0])

    for attempt in range(max_retries + 1):
        attempts_used = max(attempts_used, attempt + 1)
        _, _, n_boxes, skipped, suspicious = build_pptx.build(
            work_spec, bg_path, out_pptx,
            skip_review=(not include_review),
            font_override=font_override,
            size_lo_pt=min_pt,
            size_hi_pt=max_pt,
        )
        # Clamp suspicious font sizes if any
        if suspicious and attempt < max_retries:
            had_failure = True
            clamped = []
            for txt, pts in suspicious:
                for idx, blk in enumerate(work_spec['text_blocks']):
                    if blk.get('text') == txt and blk.get('size_px') is not None:
                        target_pt = min(max(pts, min_pt), max_pt)
                        blk['size_px'] = max(cal_min_px, int(round(target_pt / pt_per_px)))
                        clamped.append(idx)
            diagnostics.append({
                'stage': 'build_pptx',
                'attempt': attempt + 1,
                'code': 'FONT_SIZE_OOB',
                'count': len(suspicious),
                'action': f'clamped {len(clamped)} block(s) to [{min_pt}, {max_pt}] pt',
            })
            if clamped:
                continue

        with contextlib.redirect_stdout(io.StringIO()):
            editable_ok = check_editable.inspect_pptx(
                out_pptx, size_lo_pt=min_pt, size_hi_pt=max_pt
            )

        if not can_verify:
            if had_failure and editable_ok and not suspicious:
                healed = True
            break

        verify_rep = verify.verify_pptx(
            out_pptx, image_path, spec=work_spec, diff_out=diff_path, soffice=soffice
        )
        bad_blocks = [b for b in verify_rep['blocks'] if any(f in ('POS', 'SIZE') for f in b['flags'])]
        if verify_rep['blocks_to_review'] == 0 and editable_ok and not suspicious:
            if had_failure:
                healed = True
            break
        if attempt >= max_retries or not bad_blocks:
            break

        had_failure = True
        actions = []
        for b in bad_blocks:
            idx = b['index']
            blk = work_spec['text_blocks'][idx]
            if 'POS' in b['flags'] and b.get('dx') is not None and b.get('dy') is not None:
                # Apply exact opposing shift (clamped for stability)
                dx_fix = max(-40, min(40, int(b['dx'])))
                dy_fix = max(-40, min(40, int(b['dy'])))
                blk['x'] = int(blk['x']) - dx_fix
                blk['y'] = int(blk['y']) - dy_fix
                actions.append(f'shift[{idx}]({-dx_fix},{-dy_fix})')
            if 'SIZE' in b['flags'] and b.get('src_w') and b.get('ren_w'):
                cur_sz = float(blk.get('size_px') or 16)
                new_sz = max(cal_min_px, min(cal_max_px, int(round(cur_sz * b['src_w'] / max(b['ren_w'], 1)))))
                if new_sz == int(cur_sz):
                    new_sz = int(cur_sz) + (1 if b['ren_w'] < b['src_w'] else -1)
                blk['size_px'] = max(cal_min_px, new_sz)
                actions.append(f'resize[{idx}]({int(cur_sz)}->{blk["size_px"]})')
        diagnostics.append({
            'stage': 'verify',
            'attempt': attempt + 1,
            'code': 'VERIFY_ALIGN',
            'count': len(bad_blocks),
            'action': ', '.join(actions),
        })
        if not actions:
            break

    # ---- Stage D: Export structured topology intermediate layer ----------
    topo = export_topology.extract_topology(image_path, work_spec)
    if topo_path:
        os.makedirs(os.path.dirname(os.path.abspath(topo_path)), exist_ok=True)
        with open(topo_path, 'w', encoding='utf-8') as f:
            json.dump(topo, f, ensure_ascii=False, indent=2)
    if out_mermaid:
        os.makedirs(os.path.dirname(os.path.abspath(out_mermaid)), exist_ok=True)
        with open(out_mermaid, 'w', encoding='utf-8') as f:
            f.write(export_topology.topology_to_mermaid(topo))
    if out_spec:
        os.makedirs(os.path.dirname(os.path.abspath(out_spec)), exist_ok=True)
        with open(out_spec, 'w', encoding='utf-8') as f:
            json.dump(work_spec, f, ensure_ascii=False, indent=2)

    verify_ok = (verify_rep is None) or (verify_rep['blocks_to_review'] == 0)
    ok = bool(residual_clean and editable_ok and (not suspicious) and verify_ok)

    gates = {
        'residual_clean': residual_clean,
        'calibration_problems': len(cal_problems),
        'editable_pass': editable_ok,
        'boxes_written': n_boxes,
        'skipped_blocks': len(skipped),
        'suspicious_sizes': len(suspicious),
        'verify_ran': verify_rep is not None,
        'page_ink_iou': verify_rep['page_ink_iou'] if verify_rep else None,
        'verify_bad_blocks': verify_rep['blocks_to_review'] if verify_rep else None,
        'topology_nodes': topo['stats']['node_count'],
        'topology_edges': topo['stats']['edge_count'],
    }
    return {
        'ok': ok,
        'version': VERSION,
        'theme': work_spec.get('theme', 'light'),
        'attempts': attempts_used,
        'healed': bool(ok and healed),
        'out_pptx': os.path.basename(out_pptx),
        'out_bg': os.path.basename(bg_path),
        'gates': gates,
        'diagnostics': diagnostics,
        'topology': topo,
    }


def main():
    ensure_utf8_stdio()
    ap = argparse.ArgumentParser(
        description='Run full self-healing diagram-to-editable-pptx harness.'
    )
    ap.add_argument('image', help='Source diagram PNG/JPG')
    ap.add_argument('--spec', default=None, help='Optional pre-filled spec.json')
    ap.add_argument('--out', required=True, help='Output editable PPTX path')
    ap.add_argument('--bg', default=None, help='Output clean background PNG path')
    ap.add_argument('--spec-out', default=None, help='Optional updated spec JSON path')
    ap.add_argument('--topology', default=None, help='Optional topology JSON output path')
    ap.add_argument('--mermaid', default=None, help='Optional Mermaid .mmd output path')
    ap.add_argument('--diff', default=None, help='Optional verify diff overlay PNG path')
    ap.add_argument('--report', default=None, help='Optional harness report JSON path')
    ap.add_argument('--font', default=None, help='Override font family name')
    ap.add_argument('--max-retries', type=int, default=3)
    ap.add_argument('--skip-verify', action='store_true')
    ap.add_argument('--soffice', default=None)
    args = ap.parse_args()

    rep = run_harness(
        args.image, args.out,
        spec_path=args.spec,
        out_bg=args.bg,
        out_spec=args.spec_out,
        out_topology=args.topology,
        out_mermaid=args.mermaid,
        out_diff=args.diff,
        font_override=args.font,
        max_retries=args.max_retries,
        skip_verify=args.skip_verify,
        soffice=args.soffice,
    )
    if args.report:
        summary = {k: v for k, v in rep.items() if k != 'topology'}
        with open(args.report, 'w', encoding='utf-8') as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

    print(json.dumps({k: v for k, v in rep.items() if k != 'topology'}, ensure_ascii=False, indent=2))
    sys.exit(0 if rep['ok'] else 1)


if __name__ == '__main__':
    main()
