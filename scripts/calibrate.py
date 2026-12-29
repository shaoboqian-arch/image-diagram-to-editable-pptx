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


def measure_source(arr, blk, light=False, thr=175):
    """Ink box of the ORIGINAL text inside the block's search window.

    Polarity picks whichever mask (dark vs light) is sparser when `light` is
    set, so dark digits inside white badge circles are measured accurately.
    """
    x0 = max(0, int(blk['x']) - 4)
    y0 = max(0, int(blk['y']) - 4)
    x1 = min(arr.shape[1], int(blk['x']) + int(blk['w']) + 6)
    y1 = min(arr.shape[0], int(blk['y']) + int(blk['h']) + 4)
    reg = np.asarray(arr[y0:y1, x0:x1], dtype=np.float32)
    g = reg if reg.ndim == 2 else reg.mean(axis=2)

    dark = g < thr
    lite = g > thr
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

    arr = np.asarray(Image.open(args.image).convert('L'))
    with open(args.spec, encoding='utf-8') as f:
        spec = json.load(f)

    print(f'{"text":<30}{"target":>10}{"-> px":>7}{"rendered":>12}  err')
    problems = []
    for blk in spec['text_blocks']:
        txt = blk.get('text', '')
        if not txt or str(txt).startswith('['):
            print(f'{str(txt)[:28]:<30}  (placeholder - fill in real text first)')
            continue
        light = rgb_hex_luminance(blk.get('colour'), default=0.0) > 180.0
        try:
            t = measure_source(arr, blk, light)
        except ValueError as e:
            print(f'{txt[:28]:<30}  SKIPPED: {e}')
            problems.append(txt)
            blk['size_px'] = None
            continue
        if t is None:
            print(f'{txt[:28]:<30}  (no ink found in the source box)')
            problems.append(txt)
            continue
        bold = bool(blk.get('bold'))
        best = calibrate(txt, t[0], t[1], bold, args.font_bold, args.font_reg,
                         min_px=args.min_px, max_px=args.max_px)
        if best is None:
            problems.append(txt)
            continue
        _, size, w, h = best
        blk['size_px'] = size
        blk['rendered_w'] = w
        blk['rendered_h'] = h
        dw = 100.0 * (w - t[0]) / max(t[0], 1)
        err = abs(w - t[0]) + 2 * abs(h - t[1])
        flag = '' if err <= 12 else '  <<'
        if size >= args.max_px - 1:
            flag += '  HIT-SEARCH-CAP'
            problems.append(txt)
        if abs(dw) > 3:
            flag += '  WIDTH-OFF %+.1f%%' % dw
            if txt not in problems:
                problems.append(txt)
        print(f'{txt[:28]:<30}{t[0]:>5}x{t[1]:<4}{size:>7}{w:>6}x{h:<5}  {err}{flag}')

    with open(args.spec, 'w', encoding='utf-8') as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    print('\nsizes written back to', args.spec)
    if problems:
        print('\n!! %d block(s) need attention (see SKILL.md):' % len(problems))
        for p in problems:
            print('   -', p)
        print('   Narrow the block rectangle to the glyphs, or fix the font,')
        print('   then re-run. Do NOT ship a >3%% width error on centred text.')
        if args.strict:
            sys.exit(1)
    print('NEXT: run build_pptx.py')


if __name__ == '__main__':
    main()
