# -*- coding: utf-8 -*-
"""
Step 5 — verify the PPTX really contains editable native text.

Intentionally depends ONLY on python-pptx and reads the file back from disk.
Checks:
  * non-zero native text boxes and character count
  * font uniformity (unless --allow-mixed-fonts)
  * font size sanity band (--min-pt .. --max-pt)
  * CJK runs carry all three typeface slots (a:latin, a:ea, a:cs)

Usage:
    python check_editable.py <file.pptx> [--min-pt 8] [--max-pt 42]
                             [--allow-mixed-fonts]
"""
import argparse
import re
import sys

from pptx import Presentation
from pptx.oxml.ns import qn

PIC = 13          # MSO_SHAPE_TYPE.PICTURE
CJK_RE = re.compile(r'[\u4e00-\u9fff]')
DEFAULT_SIZE_LO_PT, DEFAULT_SIZE_HI_PT = 8.0, 42.0


def inspect_pptx(path, size_lo_pt=DEFAULT_SIZE_LO_PT,
                 size_hi_pt=DEFAULT_SIZE_HI_PT, allow_mixed_fonts=False):
    prs = Presentation(path)
    print('slide size : %.4f x %.4f in'
          % (prs.slide_width / 914400, prs.slide_height / 914400))
    print('slides     : %d' % len(prs.slides))

    ok = True
    total_chars = 0
    for idx, slide in enumerate(prs.slides, start=1):
        pics = texts = 0
        sizes, fonts, missing_slots = set(), set(), 0
        chars = 0
        for sh in slide.shapes:
            if sh.shape_type == PIC:
                pics += 1
            if not sh.has_text_frame:
                continue
            body = sh.text_frame.text
            if not body.strip():
                continue
            texts += 1
            chars += len(body)
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    if r.font.size:
                        sizes.add(round(r.font.size.pt, 1))
                    if r.font.name:
                        fonts.add(r.font.name)
                    if CJK_RE.search(r.text or ''):
                        rPr = r._r.find(qn('a:rPr'))
                        has_ea = (rPr is not None and rPr.find(qn('a:ea')) is not None)
                        has_cs = (rPr is not None and rPr.find(qn('a:cs')) is not None)
                        if not (has_ea and has_cs):
                            missing_slots += 1
        total_chars += chars
        print('\nslide %d: %d pictures, %d text boxes, %d chars'
              % (idx, pics, texts, chars))
        print('  font sizes : %s' % sorted(sizes))
        print('  fonts      : %s' % sorted(fonts))
        if texts == 0:
            print('  !! NO EDITABLE TEXT — the slide is a flat picture')
            ok = False
        if chars == 0:
            print('  !! text boxes carry no characters')
            ok = False
        if len(fonts) > 1 and not allow_mixed_fonts:
            print('  !! mixed fonts %s — unify before delivery' % sorted(fonts))
            ok = False
        if missing_slots > 0:
            print('  !! %d CJK run(s) missing a:ea / a:cs font slot '
                  '(risks falling back to SimSun)' % missing_slots)
            ok = False
        wild = [s for s in sorted(sizes) if not (size_lo_pt <= s <= size_hi_pt)]
        if wild:
            print('  !! implausible font size(s) %s pt (expected %.0f-%.0f)'
                  % (wild, size_lo_pt, size_hi_pt))
            print('     A size far outside the band means a block rectangle')
            print('     covered a whole panel and calibration capped out.')
            ok = False

    print('\n%d chars total' % total_chars)
    if ok:
        print('PASS — text is native and editable.')
    else:
        print('FAIL — fix the above before delivering.')
    return ok


def main():
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, 'reconfigure', None)
        if reconf is not None:
            try:
                reconf(encoding='utf-8', errors='replace')
            except Exception:
                pass
    ap = argparse.ArgumentParser(
        description='Verify PPTX contains native editable text with valid sizes and CJK slots.'
    )
    ap.add_argument('pptx', help='Path to PPTX file')
    ap.add_argument('--min-pt', type=float, default=DEFAULT_SIZE_LO_PT)
    ap.add_argument('--max-pt', type=float, default=DEFAULT_SIZE_HI_PT)
    ap.add_argument('--allow-mixed-fonts', action='store_true')
    args = ap.parse_args()

    ok = inspect_pptx(
        args.pptx,
        size_lo_pt=args.min_pt,
        size_hi_pt=args.max_pt,
        allow_mixed_fonts=args.allow_mixed_fonts,
    )
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
