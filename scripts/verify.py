# -*- coding: utf-8 -*-
"""
Step 6 — render the PPTX via LibreOffice and diff it against the source image.

Prints page ink IoU + per-block dx/dy/dw table and writes a diff overlay PNG
(red = source only, green = render only, grey = both).

Usage:
    python verify.py --pptx out.pptx --src source.png --spec spec.json
                     [--width AUTO] [--diff-out diff_overlay.png]
                     [--render-out rendered.png] [--soffice ...] [--strict]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import detect_canvas_polarity, ensure_utf8_stdio, find_soffice, rgb_hex_luminance


def render(pptx, outdir, soffice_exe):
    subprocess.run(
        [soffice_exe, '--headless', '--convert-to', 'png',
         '--outdir', outdir, pptx],
        check=True, capture_output=True
    )
    files = sorted(f for f in os.listdir(outdir) if f.lower().endswith('.png'))
    if not files:
        raise RuntimeError('LibreOffice produced no PNG output')
    return os.path.join(outdir, files[0])


def ink_bbox(img, x0, y0, x1, y1, light=False, thr=None):
    H, W = img.shape
    x0 = max(0, int(x0))
    y0 = max(0, int(y0))
    x1 = min(W - 1, int(x1))
    y1 = min(H - 1, int(y1))
    if x1 < x0 or y1 < y0:
        return None
    reg = img[y0:y1 + 1, x0:x1 + 1]
    if thr is None:
        thr_val = 135 if light else 175
    else:
        thr_val = thr
    m = reg > thr_val if light else reg < thr_val
    if m.sum() < 8:
        return None
    ys, xs = np.where(m)
    return (int(xs.min()) + x0, int(ys.min()) + y0,
            int(xs.max()) + x0, int(ys.max()) + y0)


def verify_pptx(pptx_path, src_path, spec_path=None, spec=None, width=None,
                diff_out=None, render_out=None, soffice=None):
    """Render PPTX via LibreOffice and compute structured IoU & block alignment report."""
    soffice_exe = find_soffice(soffice)
    with Image.open(src_path) as src_im:
        src_rgb = src_im.convert('RGB')
    sw, sh = src_rgb.size
    cmp_w = width if width is not None else sw
    cmp_h = int(round(cmp_w * sh / sw))

    if (sw, sh) != (cmp_w, cmp_h):
        src_rgb = src_rgb.resize((cmp_w, cmp_h), Image.LANCZOS)

    with tempfile.TemporaryDirectory() as tmp:
        rendered_path = render(pptx_path, tmp, soffice_exe)
        with Image.open(rendered_path) as ren_im:
            ren = ren_im.convert('RGB').resize((cmp_w, cmp_h), Image.LANCZOS)

    if render_out:
        ren.save(render_out)

    is_dark, _, bg_lum = detect_canvas_polarity(np.asarray(src_rgb))
    S = np.asarray(src_rgb.convert('L'), dtype=np.int16)
    R = np.asarray(ren.convert('L'), dtype=np.int16)

    if is_dark:
        fg_thr = bg_lum + 50.0
        ms, mr = S > fg_thr, R > fg_thr
    else:
        ms, mr = S < 175, R < 175
    iou = float((ms & mr).sum()) / float(max((ms | mr).sum(), 1))

    if diff_out:
        vis = np.full(S.shape + (3,), 255, np.uint8)
        vis[ms & mr] = (150, 150, 150)
        vis[ms & ~mr] = (220, 40, 40)
        vis[~ms & mr] = (30, 160, 60)
        Image.fromarray(vis).save(diff_out)

    if spec is None and spec_path:
        with open(spec_path, encoding='utf-8') as f:
            spec = json.load(f)

    report = {
        'page_ink_iou': round(iou, 4),
        'diff_out': diff_out,
        'blocks_to_review': 0,
        'blocks': [],
        'theme': 'dark' if is_dark else 'light',
    }
    if not spec:
        return report

    sx = cmp_w / float(spec['size'][0])
    sy = cmp_h / float(spec['size'][1])
    bad = 0
    for idx, b in enumerate(spec['text_blocks']):
        txt = b.get('text')
        if not txt or str(txt).startswith('[') or b.get('size_px') is None:
            continue
        col_lum = rgb_hex_luminance(b.get('colour'), default=0.0)
        light = col_lum > (145.0 if is_dark else 180.0)
        x0 = int(round((b['x'] - 4) * sx))
        y0 = int(round((b['y'] - 4) * sy))
        x1 = int(round((b['x'] + b['w'] + 6) * sx))
        y1 = int(round((b['y'] + b['h'] + 4) * sy))
        a = ink_bbox(S, x0, y0, x1, y1, light)
        c = ink_bbox(R, x0, y0, x1, y1, light)
        if a is None or c is None:
            bad += 1
            report['blocks'].append({
                'index': idx, 'text': txt, 'measurable': False,
                'dx': None, 'dy': None, 'dw': None, 'dw_pct': None,
                'src_w': None, 'ren_w': None, 'flags': ['UNMEASURABLE'],
            })
            continue
        dx, dy = c[0] - a[0], c[1] - a[1]
        src_w = max(1, a[2] - a[0])
        ren_w = max(1, c[2] - c[0])
        dw = (c[2] - c[0]) - (a[2] - a[0])
        dwp = 100.0 * dw / src_w

        bad_pos = abs(dx) > 3 or abs(dy) > 3
        bad_w = abs(dwp) > 3.0
        mixed = bool(re.search(
            r'[A-Za-z0-9]\s*[\u4e00-\u9fff]|[\u4e00-\u9fff]\s*[A-Za-z0-9]', txt
        ))
        if mixed and abs(dwp) <= 6.0:
            bad_w = False

        flags = []
        if bad_pos:
            flags.append('POS')
        if bad_w:
            flags.append('SIZE')
        if flags:
            bad += 1
        elif mixed and abs(dwp) > 3.0:
            flags.append('MIXED_EXEMPT')

        report['blocks'].append({
            'index': idx, 'text': txt, 'measurable': True,
            'dx': int(dx), 'dy': int(dy), 'dw': int(dw), 'dw_pct': round(dwp, 2),
            'src_w': int(src_w), 'ren_w': int(ren_w), 'flags': flags,
        })
    report['blocks_to_review'] = bad
    return report


def main():
    ensure_utf8_stdio()
    ap = argparse.ArgumentParser(
        description='Render PPTX with LibreOffice and verify ink alignment against source.'
    )
    ap.add_argument('--pptx', required=True, help='Generated PPTX path')
    ap.add_argument('--src', required=True, help='Source diagram PNG/JPG')
    ap.add_argument('--spec', help='Optional spec.json for per-block table')
    ap.add_argument('--width', type=int, default=None,
                    help='Comparison width in px (default: source image width)')
    ap.add_argument('--diff-out', default='diff_overlay.png')
    ap.add_argument('--render-out', help='Optional path to save resized render PNG')
    ap.add_argument('--soffice', default=None,
                    help='Path to LibreOffice soffice executable')
    ap.add_argument('--strict', action='store_true',
                    help='Exit with code 1 if any block fails acceptance thresholds')
    args = ap.parse_args()

    rep = verify_pptx(
        args.pptx, args.src, spec_path=args.spec, width=args.width,
        diff_out=args.diff_out, render_out=args.render_out, soffice=args.soffice,
    )
    print('page ink IoU: %.4f' % rep['page_ink_iou'])
    print('overlay ->', args.diff_out)
    if not args.spec:
        return

    print('\n%-26s %5s %5s %8s %8s' % ('text', 'dx', 'dy', 'dw(px)', 'dw(%)'))
    for row in rep['blocks']:
        txt = row['text']
        if not row['measurable']:
            print('%-26s  (not measurable — check the block rectangle)' % txt[:24])
            continue
        flags = row['flags']
        if 'POS' in flags and 'SIZE' in flags:
            flag = '  << POS+SIZE'
        elif 'POS' in flags:
            flag = '  << POS'
        elif 'SIZE' in flags:
            flag = '  << SIZE'
        elif 'MIXED_EXEMPT' in flags:
            flag = '  ~ cjk/latin auto-gap (exempt)'
        else:
            flag = ''
        print('%-26s %5d %5d %8.0f %+7.1f%%%s'
              % (txt[:24], row['dx'], row['dy'], row['dw'], row['dw_pct'], flag))

    print('\nblocks to review: %d' % rep['blocks_to_review'])
    print('acceptance: |dx|,|dy| <= 3px and |dw| <= 3%'
          '  (CJK/Latin mixed text exempt up to 6% — renderer auto-gap)')
    if args.strict and rep['blocks_to_review'] > 0:
        sys.exit(1)


if __name__ == '__main__':
    main()
