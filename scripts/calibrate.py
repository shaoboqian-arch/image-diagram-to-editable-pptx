# -*- coding: utf-8 -*-
"""
Step 3 — calibrate font sizes so rendered text matches measured ink boxes.

For every text block, renders the real string across a range of pixel sizes
and keeps the size whose ink bounding box best matches the source image.
Writes size_px / rendered_w / rendered_h back into spec.json.

Usage:
    python calibrate.py <image> --spec spec.json [--font-bold ... --font-reg ...]
                        [--min-px 10] [--max-px 120] [--strict]
"""
import argparse
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import ensure_utf8_stdio, find_default_fonts, rgb_hex_luminance


def ink_box(txt, path, size):
    """Return rendered (ink_width, ink_height) for `txt` at pixel `size`.

    Uses a dynamically sized canvas derived from `font.getbbox()` so ultra-long
    banners or headings are never silently clipped.
    """
    f = ImageFont.truetype(path, size)
    try:
        bx0, by0, bx1, by1 = f.getbbox(txt)
        est_w = max(64, int(bx1 - bx0) + 80)
        est_h = max(64, int(by1 - by0) + 80)
    except Exception:
        est_w = max(256, int(size * max(len(txt), 1) * 1.3) + 120)
        est_h = max(128, int(size * 2.5) + 80)

    pad = 24
    im = Image.new('L', (est_w + pad * 2, est_h + pad * 2), 255)
    ImageDraw.Draw(im).text((pad + 10, pad + 10), txt, font=f, fill=0)
    m = np.asarray(im) < 170
    if not m.any():
        return None
    ys, xs = np.where(m)
    return int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)


def measure_source(arr, blk, light=False, thr=None):
    """Ink box of the ORIGINAL text inside the block's search window.

    Polarity picks whichever mask (dark vs light) is sparser when `light` is
    set, so dark digits inside white badge circles are measured accurately.
    For light/grey text on dark cards, an adaptive threshold prevents clipping.
    """
    x0 = max(0, int(blk['x']) - 4)
    y0 = max(0, int(blk['y']) - 4)
    x1 = min(arr.shape[1], int(blk['x']) + int(blk['w']) + 6)
    y1 = min(arr.shape[0], int(blk['y']) + int(blk['h']) + 4)
    reg = np.asarray(arr[y0:y1, x0:x1], dtype=np.float32)
    g = reg if reg.ndim == 2 else reg.mean(axis=2)

    if thr is None:
        bg_med = float(np.median(g))
        if light and bg_med < 120.0:
            thr_val = max(110.0, min(175.0, bg_med + 45.0))
        else:
            thr_val = 175.0
    else:
        thr_val = float(thr)

    dark = g < thr_val
    lite = g > thr_val
    if light and float(np.median(g)) < 120.0:
        m = lite
    else:
        m = dark if (not light or dark.mean() <= lite.mean()) else lite

    if m.sum() < 8:
        return None
    ys, xs = np.where(m)
    bw = int(xs.max() - xs.min() + 1)
    bh = int(ys.max() - ys.min() + 1)
    if m.mean() > 0.90:
        raise ValueError(
            'block "%s" is a filled shape, not text (ink coverage %.0f%%). '
            'Its rectangle is probably a whole panel/bar — narrow it to the '
            'glyphs before calibrating.' % (blk.get('text', '?')[:20],
                                             100 * m.mean()))
    return bw, bh


def calibrate(txt, tw, th, bold, fbold, freg, min_px=10, max_px=120):
    path = fbold if bold else freg
    best = None
    for s in range(int(min_px), int(max_px)):
        r = ink_box(txt, path, s)
        if r is None:
            continue
        d = abs(r[0] - tw) + 2 * abs(r[1] - th)
        if best is None or d < best[0]:
            best = (d, s, r[0], r[1])
    return best


def calibrate_spec(image_path, spec, font_bold, font_reg, min_px=10, max_px=120):
    """Calibrate all text_blocks in `spec` in place; return structured diagnostics."""
    with Image.open(image_path) as im:
        arr = np.asarray(im.convert('L'))

    is_dark_theme = spec.get('theme') == 'dark'
    rows = []
    problems = []
    for idx, blk in enumerate(spec['text_blocks']):
        txt = blk.get('text', '')
        if not txt or str(txt).startswith('['):
            rows.append({'index': idx, 'text': str(txt), 'status': 'placeholder'})
            continue
        col_lum = rgb_hex_luminance(blk.get('colour'), default=0.0)
        light = col_lum > (145.0 if is_dark_theme else 180.0)
        try:
            t = measure_source(arr, blk, light)
        except ValueError as e:
            problems.append({
                'index': idx, 'text': txt, 'kind': 'PANEL_COVERAGE',
                'detail': str(e), 'dw_pct': None, 'size_px': None,
            })
            blk['size_px'] = None
            rows.append({'index': idx, 'text': txt, 'status': 'skipped', 'detail': str(e)})
            continue
        if t is None:
            problems.append({
                'index': idx, 'text': txt, 'kind': 'NO_INK',
                'detail': 'no ink found in the source box', 'dw_pct': None, 'size_px': None,
            })
            rows.append({'index': idx, 'text': txt, 'status': 'no_ink'})
            continue
        bold = bool(blk.get('bold'))
        best = calibrate(txt, t[0], t[1], bold, font_bold, font_reg,
                         min_px=min_px, max_px=max_px)
        if best is None:
            problems.append({
                'index': idx, 'text': txt, 'kind': 'NO_FIT',
                'detail': 'no font size produced measurable ink', 'dw_pct': None, 'size_px': None,
            })
            rows.append({'index': idx, 'text': txt, 'status': 'no_fit'})
            continue
        _, size, w, h = best
        blk['size_px'] = size
        blk['rendered_w'] = w
        blk['rendered_h'] = h
        dw = 100.0 * (w - t[0]) / max(t[0], 1)
        err = abs(w - t[0]) + 2 * abs(h - t[1])
        flags = []
        if size >= max_px - 1:
            flags.append('HIT-SEARCH-CAP')
            problems.append({
                'index': idx, 'text': txt, 'kind': 'HIT_SEARCH_CAP',
                'detail': f'size_px reached cap {max_px - 1}', 'dw_pct': round(dw, 2), 'size_px': size,
            })
        if abs(dw) > 3:
            flags.append('WIDTH-OFF %+.1f%%' % dw)
            problems.append({
                'index': idx, 'text': txt, 'kind': 'WIDTH_OFF',
                'detail': f'width off {dw:+.1f}%', 'dw_pct': round(dw, 2), 'size_px': size,
            })
        rows.append({
            'index': idx, 'text': txt, 'status': 'ok' if not flags else 'warn',
            'target_w': t[0], 'target_h': t[1], 'size_px': size,
            'rendered_w': w, 'rendered_h': h, 'err': err,
            'dw_pct': round(dw, 2), 'flags': flags,
        })
    return {'spec': spec, 'blocks': rows, 'problems': problems}


def main():
    ensure_utf8_stdio()
    def_bold, def_reg, _ = find_default_fonts()
    ap = argparse.ArgumentParser(
        description='Calibrate per-block font sizes against source ink boxes.'
    )
    ap.add_argument('image', help='Source diagram PNG/JPG')
    ap.add_argument('--spec', required=True, help='Path to spec.json (updated in place)')
    ap.add_argument('--font-bold', default=def_bold, help='Bold TTF/TTC font path')
    ap.add_argument('--font-reg', default=def_reg, help='Regular TTF/TTC font path')
    ap.add_argument('--min-px', type=int, default=10, help='Minimum search size (px)')
    ap.add_argument('--max-px', type=int, default=120, help='Maximum search size (px, exclusive)')
    ap.add_argument('--strict', action='store_true',
                    help='Exit with code 1 if any block triggers a warning')
    args = ap.parse_args()

    if not args.font_bold or not os.path.isfile(args.font_bold):
        print('ERROR: bold font not found (%r). Pass --font-bold /path/to/font.ttc '
              'or set DIAGRAM_FONT_BOLD.' % args.font_bold, file=sys.stderr)
        sys.exit(2)
    if not args.font_reg or not os.path.isfile(args.font_reg):
        print('ERROR: regular font not found (%r). Pass --font-reg /path/to/font.ttc '
              'or set DIAGRAM_FONT_REG.' % args.font_reg, file=sys.stderr)
        sys.exit(2)

    with open(args.spec, encoding='utf-8') as f:
        spec = json.load(f)

    result = calibrate_spec(
        args.image, spec, args.font_bold, args.font_reg,
        min_px=args.min_px, max_px=args.max_px,
    )
    print(f'{"text":<30}{"target":>10}{"-> px":>7}{"rendered":>12}  err')
    for row in result['blocks']:
        txt = row['text']
        st = row['status']
        if st == 'placeholder':
            print(f'{txt[:28]:<30}  (placeholder - fill in real text first)')
        elif st == 'skipped':
            print(f'{txt[:28]:<30}  SKIPPED: {row["detail"]}')
        elif st == 'no_ink':
            print(f'{txt[:28]:<30}  (no ink found in the source box)')
        elif st == 'no_fit':
            print(f'{txt[:28]:<30}  (no size fit)')
        else:
            flag = '' if row['err'] <= 12 else '  <<'
            if row['flags']:
                flag += '  ' + '  '.join(row['flags'])
            print(f'{txt[:28]:<30}{row["target_w"]:>5}x{row["target_h"]:<4}'
                  f'{row["size_px"]:>7}{row["rendered_w"]:>6}x{row["rendered_h"]:<5}  {row["err"]}{flag}')

    with open(args.spec, 'w', encoding='utf-8') as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    print('\nsizes written back to', args.spec)
    problem_names = list(dict.fromkeys(p['text'] for p in result['problems']))
    if problem_names:
        print('\n!! %d block(s) need attention (see SKILL.md):' % len(problem_names))
        for p in problem_names:
            print('   -', p)
        print('   Narrow the block rectangle to the glyphs, or fix the font,')
        print('   then re-run. Do NOT ship a >3%% width error on centred text.')
        if args.strict:
            sys.exit(1)
    print('NEXT: run build_pptx.py')


if __name__ == '__main__':
    main()
