# -*- coding: utf-8 -*-
"""
Step 4 — assemble the PPTX: clean background + native editable text boxes.

Usage:
    python build_pptx.py --spec spec.json --bg bg_clean.png --out "diagram.pptx"
                         [--font "Microsoft YaHei"] [--min-pt 8] [--max-pt 42]
                         [--include-review] [--strict]

Text boxes are deliberately over-wide so PowerPoint / WPS / LibreOffice never
wrap a line unexpectedly:
  * left-aligned  : expand rightwards  (x, w + 220)
  * center-aligned: expand symmetrically (x - 200, w + 400)
  * right-aligned : expand leftwards   (x - 220, w + 220)
"""
import argparse
import json
import sys

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

DEFAULT_SIZE_LO_PT, DEFAULT_SIZE_HI_PT = 8.0, 42.0


def rgb(hexstr, default=(0, 0, 0)):
    s = str(hexstr or '').strip().lstrip('#')
    if len(s) != 6:
        return RGBColor(*default)
    try:
        return RGBColor(int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return RGBColor(*default)


def compute_box_bounds(x, w, align):
    """Return over-wide (bx, bw) that preserves the anchor edge/centre."""
    if align == 'center':
        return x - 200, w + 400
    if align == 'right':
        return x - 220, w + 220
    return x, w + 220


def set_cjk_font_slots(run, font_name):
    """Set latin, east-Asian (a:ea), and complex-script (a:cs) typeface slots."""
    run.font.name = font_name
    rPr = run._r.get_or_add_rPr()
    for tag in ('a:ea', 'a:cs'):
        existing = rPr.find(qn(tag))
        if existing is not None:
            existing.set('typeface', font_name)
        else:
            rPr.append(rPr.makeelement(qn(tag), {'typeface': font_name}))


def build(spec, bg, out, skip_review=False, font_override=None,
          size_lo_pt=DEFAULT_SIZE_LO_PT, size_hi_pt=DEFAULT_SIZE_HI_PT):
    W, H = spec['size']
    slide_w_in = float(spec.get('slide_width_in', 13.3333))
    slide_w = int(round(slide_w_in * 914400))
    slide_h = int(round(slide_w * H / W))
    PXE = slide_w / W                       # EMU per source pixel
    PT_PER_PX = slide_w_in * 72.0 / W       # points per source pixel

    font = font_override or spec.get('font', 'Microsoft YaHei')

    prs = Presentation()
    prs.slide_width = Emu(slide_w)
    prs.slide_height = Emu(slide_h)
    slide = prs.slides.add_slide(prs.slide_layouts[6])      # blank layout

    slide.shapes.add_picture(bg, 0, 0, width=Emu(slide_w), height=Emu(slide_h))

    n = 0
    skipped, suspicious = [], []
    for b in spec['text_blocks']:
        txt = b.get('text')
        if not txt or str(txt).startswith('['):
            skipped.append((txt, 'placeholder — real text not filled in'))
            continue
        if b.get('size_px') is None:
            skipped.append((txt, 'no calibrated size'))
            continue
        if b.get('needs_review') and skip_review:
            skipped.append((txt, 'still in the review queue'))
            continue
        pts = b['size_px'] * PT_PER_PX
        if not (size_lo_pt <= pts <= size_hi_pt):
            suspicious.append((txt, round(pts, 1)))
        align = b.get('align', 'left')
        x, y, w, h = b['x'], b['y'], b['w'], b['h']
        bx, bw = compute_box_bounds(x, w, align)

        box = slide.shapes.add_textbox(
            Emu(int(round(bx * PXE))), Emu(int(round(y * PXE))),
            Emu(int(round(bw * PXE))), Emu(int(round(h * PXE))))
        tf = box.text_frame
        tf.word_wrap = False
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.margin_left = tf.margin_right = 0
        tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = {'left': PP_ALIGN.LEFT, 'center': PP_ALIGN.CENTER,
                       'right': PP_ALIGN.RIGHT}.get(align, PP_ALIGN.LEFT)
        r = p.add_run()
        r.text = txt
        r.font.size = Pt(round(pts, 1))
        r.font.bold = bool(b.get('bold'))
        r.font.color.rgb = rgb(b.get('colour'))
        set_cjk_font_slots(r, font)
        n += 1

    prs.save(out)
    return slide_w / 914400, slide_h / 914400, n, skipped, suspicious


def main():
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, 'reconfigure', None)
        if reconf is not None:
            try:
                reconf(encoding='utf-8', errors='replace')
            except Exception:
                pass
    ap = argparse.ArgumentParser(
        description='Assemble clean background + native editable text boxes into PPTX.'
    )
    ap.add_argument('--spec', required=True, help='Path to spec.json')
    ap.add_argument('--bg', required=True, help='Clean background PNG')
    ap.add_argument('--out', required=True, help='Output PPTX path')
    ap.add_argument('--font', default=None, help='Override font family name')
    ap.add_argument('--min-pt', type=float, default=DEFAULT_SIZE_LO_PT)
    ap.add_argument('--max-pt', type=float, default=DEFAULT_SIZE_HI_PT)
    ap.add_argument('--include-review', action='store_true',
                    help='Also emit blocks still flagged in the review queue')
    ap.add_argument('--strict', action='store_true',
                    help='Exit with code 1 if any block is skipped or suspicious')
    args = ap.parse_args()

    with open(args.spec, encoding='utf-8') as f:
        spec = json.load(f)

    w, h, n, skipped, suspicious = build(
        spec, args.bg, args.out,
        skip_review=(not args.include_review),
        font_override=args.font,
        size_lo_pt=args.min_pt,
        size_hi_pt=args.max_pt,
    )
    print('saved            : %s' % args.out)
    print('slide            : %.4f x %.4f in' % (w, h))
    print('editable boxes   : %d' % n)
    if skipped:
        print('\n!! %d block(s) NOT written:' % len(skipped))
        for t, why in skipped:
            print('   %-26s %s' % (str(t)[:24], why))
    if suspicious:
        print('\n!! %d block(s) have an implausible font size '
              '(expected %.0f-%.0f pt):' % (len(suspicious), args.min_pt, args.max_pt))
        for t, pts in suspicious:
            print('   %-26s %.1f pt' % (str(t)[:24], pts))
        print('   This usually means a block rect covered a whole panel and')
        print('   calibration capped out. Fix the rect, then re-calibrate.')
    if not skipped and not suspicious:
        print('\nno warnings — every calibrated block was written.')
    if args.strict and (skipped or suspicious):
        sys.exit(1)
    print('\nNEXT: run check_editable.py, then verify.py')


if __name__ == '__main__':
    main()
