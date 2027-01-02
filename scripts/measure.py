# -*- coding: utf-8 -*-
"""
Step 1 — measure a diagram image: locate text blocks, icons, cards and
accent/dark header bars (works on ANY theme colour, not just blue).

Writes a JSON spec that drives steps 2-6. All coordinates are source pixels.

Usage:
    python measure.py <image> --out spec.json [--font "Microsoft YaHei"]

Spec keys:
    size            [w, h]
    source_image    basename of the source image (no absolute local paths)
    text_blocks     [{text,x,y,w,h,size_px,bold,colour,align,ink_w,ink_h,
                      source,needs_review,review_reason}]
    text_rects      [[x0,y0,x1,y1], ...]   drives erase_text.py
    icon_boxes      [[x0,y0,x1,y1], ...]   preserved, never erased
    cards           [[x0,y0,x1,y1], ...]
    accent_blocks   [[x0,y0,x1,y1], ...]   coloured/dark bars (any hue)
    blue_blocks     [[x0,y0,x1,y1], ...]   legacy alias of accent_blocks
    page_text_rects [[x0,y0,x1,y1], ...]   standalone text outside cards/bars
    review_queue    [{index,reason,detail}] blocks a human must verify by eye

Design note — why explicit rectangles and not automatic glyph masks: these
diagrams are scaled screenshots whose letter edges have wide anti-aliased
feathers that no brightness threshold separates cleanly from backgrounds.
"""
import argparse
import json
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (
    detect_canvas_polarity,
    ensure_utf8_stdio,
    find_default_fonts,
    is_accent_pixel,
    rgb_to_hsv_metrics,
)


# --------------------------------------------------------------------- utils
def comp_bbox(lab, i, sl):
    """Absolute (x0, y0, x1, y1) of connected-component label `i`."""
    ys, xs = np.where(lab[sl] == i)
    return (int(xs.min()) + sl[1].start, int(ys.min()) + sl[0].start,
            int(xs.max()) + sl[1].start, int(ys.max()) + sl[0].start)


def dominant_colour(arr, x0, y0, x1, y1, light=False):
    reg = arr[y0:y1 + 1, x0:x1 + 1].reshape(-1, 3).astype(np.float32)
    lum = 0.299 * reg[:, 0] + 0.587 * reg[:, 1] + 0.114 * reg[:, 2]
    pct = 93 if light else 6
    sel = reg[lum >= np.percentile(lum, pct)] if light else \
        reg[lum <= np.percentile(lum, pct)]
    if len(sel) == 0:
        sel = reg
    med = np.median(sel, axis=0).astype(int)
    return '#%02X%02X%02X' % tuple(int(v) for v in med)


def _rect_contains(outer, inner, pad=4):
    return (outer[0] - pad <= inner[0] and outer[1] - pad <= inner[1]
            and outer[2] + pad >= inner[2] and outer[3] + pad >= inner[3])


def _rect_overlaps(a, b, pad=0):
    return not (a[2] + pad < b[0] or a[0] - pad > b[2]
                or a[3] + pad < b[1] or a[1] - pad > b[3])


# -------------------------------------------------------------------- shapes
def find_cards(arr):
    """Rounded content cards — supports both light and dark canvases.

    On light canvases: white/near-white panels (all channels > 242).
    On dark canvases: neutral/slate panels noticeably brighter than the border
    canvas background. Border-touching components are rejected.
    """
    is_dark, _, bg_lum = detect_canvas_polarity(arr)
    H, W = arr.shape[:2]
    if is_dark:
        lum, _, chroma = rgb_to_hsv_metrics(arr)
        panel = (lum >= bg_lum + 8.0) & (lum <= 140.0) & (chroma <= 55.0)
        opened = ndimage.binary_opening(panel, np.ones((3, 3), bool))
        closed = ndimage.binary_fill_holes(
            ndimage.binary_closing(opened, np.ones((1, 11), bool)))
        min_area = max(4500, int(0.0035 * W * H))
        min_w = max(90, int(0.06 * W))
        min_h = max(40, int(0.04 * H))
    else:
        a = np.asarray(arr, dtype=np.int16)
        r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
        white = (r > 242) & (g > 242) & (b > 242)
        closed = ndimage.binary_fill_holes(
            ndimage.binary_closing(white, np.ones((1, 11), bool)))
        min_area = max(6000, int(0.005 * W * H))
        min_w = max(100, int(0.07 * W))
        min_h = max(44, int(0.045 * H))

    lab, _ = ndimage.label(closed)
    cards = []
    for i, sl in enumerate(ndimage.find_objects(lab), start=1):
        ys, xs = sl
        if xs.start <= 1 or ys.start <= 1 or xs.stop >= W - 1 or ys.stop >= H - 1:
            continue
        w, h = xs.stop - xs.start, ys.stop - ys.start
        if w > min_w and h > min_h and int((lab[sl] == i).sum()) > min_area:
            cards.append([int(xs.start), int(ys.start),
                          int(xs.stop - 1), int(ys.stop - 1)])
    return sorted(cards, key=lambda c: (c[1], c[0]))


def is_canvas(card, W, H):
    """True for a page-sized white blob that hosts the whole diagram."""
    x0, y0, x1, y1 = card
    w, h = x1 - x0 + 1, y1 - y0 + 1
    return w > 0.80 * W or h > 0.80 * H


def find_accent_blocks(arr, cards=None):
    """Solid/gradient coloured bars (ANY hue) and dark neutral banners.

    Uses HSV-inspired saturation/chroma so blue, orange, green, red, purple,
    teal, and charcoal bars are all detected without hard-coding a theme hue.
    Containers that wrap white content cards are excluded so outer section
    backgrounds are not mistaken for text bars.
    """
    H, W = arr.shape[:2]
    is_dark, _, _ = detect_canvas_polarity(arr)
    lum, sat, chroma = rgb_to_hsv_metrics(arr)
    cards = [c for c in (cards or []) if not is_canvas(c, W, H)]

    # 1) Saturated colour blocks of any hue (blue/orange/green/red/purple/teal)
    sat_raw = is_accent_pixel(lum, sat, chroma,
                              min_chroma=55.0, min_sat=0.28, max_lum=215.0)
    sat_mask = ndimage.binary_opening(sat_raw, np.ones((5, 5), bool))

    if is_dark:
        # On dark canvases skip neutral dark_mask so the canvas/cards aren't swallowed
        masks = (sat_mask,)
        min_area = max(2400, int(0.002 * W * H))
        min_w = max(72, int(0.05 * W))
        min_h = max(26, int(0.025 * H))
    else:
        # 2) Dark neutral bars/banners (charcoal/black), heavier opening filters
        #    out thick glyph strokes of dark headings on light backgrounds.
        dark_raw = (lum < 90.0) & (chroma <= 55.0)
        dark_mask = ndimage.binary_opening(dark_raw, np.ones((15, 15), bool))
        masks = (sat_mask, dark_mask)
        min_area = max(3000, int(0.0025 * W * H))
        min_w = max(80, int(0.06 * W))
        min_h = max(28, int(0.028 * H))

    out = []
    for mask in masks:
        lab, _ = ndimage.label(mask)
        for i, sl in enumerate(ndimage.find_objects(lab), start=1):
            ys, xs = sl
            w, h = xs.stop - xs.start, ys.stop - ys.start
            area = int((lab[sl] == i).sum())
            if not (w > min_w and h > min_h and area > min_area):
                continue
            box = [int(xs.start), int(ys.start),
                   int(xs.stop - 1), int(ys.stop - 1)]
            # Skip large canvas-like blocks or containers wrapping white cards
            if w > 0.96 * W and h > 0.80 * H:
                continue
            if any(_rect_contains(box, c) for c in cards):
                continue
            if any(_rect_overlaps(box, ex, pad=-2) for ex in out):
                # Prefer the larger block if two detections overlap heavily
                continue
            out.append(box)
    return sorted(out, key=lambda b: (b[1], b[0]))


def split_card(lum, sat, chroma, card):
    """Inside one card: separate any-hue coloured icon from dark text lines."""
    x0, y0, x1, y1 = card
    sl = (slice(y0, y1 + 1), slice(x0, x1 + 1))
    # Require higher chroma (70) so dark-navy / dark-purple text (chroma ~35-55,
    # low luminance) is never misclassified as a coloured icon.
    card_lum = float(np.median(lum[sl]))
    is_dark_card = card_lum < 128.0
    iconish = is_accent_pixel(lum[sl], sat[sl], chroma[sl],
                              min_chroma=70.0, min_sat=0.32, max_lum=220.0)
    if is_dark_card:
        ink = (lum[sl] > card_lum + 45.0) & (~iconish)
    else:
        ink = (lum[sl] < 205.0) & (~iconish)
    mask = ndimage.binary_closing(iconish | ink, np.ones((3, 5), bool))
    lab, _ = ndimage.label(mask)

    icons, texts = [], []
    for i, sl2 in enumerate(ndimage.find_objects(lab), start=1):
        comp = (lab[sl2] == i)
        if int(comp.sum()) < 12:
            continue
        is_icon = bool(iconish[sl2][comp].mean() > 0.45) if comp.any() else False
        rec = {'x0': sl2[1].start, 'y0': sl2[0].start,
               'x1': sl2[1].stop - 1, 'y1': sl2[0].stop - 1}
        (icons if is_icon else texts).append(rec)

    # Filter out text blobs that overlap the icon bounding box, supporting
    # icons placed on the left, top, OR right side of a card.
    icon_box = None
    if icons:
        raw_icon = [min(b['x0'] for b in icons),
                    min(b['y0'] for b in icons),
                    max(b['x1'] for b in icons),
                    max(b['y1'] for b in icons)]
        cw = x1 - x0 + 1
        ch = y1 - y0 + 1
        iw = raw_icon[2] - raw_icon[0] + 1
        ih = raw_icon[3] - raw_icon[1] + 1
        if not (iw > 0.6 * cw and ih > 0.6 * ch):
            icon_box = [x0 + raw_icon[0], y0 + raw_icon[1],
                        x0 + raw_icon[2], y0 + raw_icon[3]]
            texts = [b for b in texts
                     if not _rect_overlaps(
                         [b['x0'], b['y0'], b['x1'], b['y1']],
                         raw_icon, pad=-2)]

    # Merge blobs that share a horizontal row band into text lines
    lines = []
    for b in sorted(texts, key=lambda z: (z['y0'], z['x0'])):
        for L in lines:
            if not (b['y1'] < L['y0'] - 4 or b['y0'] > L['y1'] + 4):
                L['x0'] = min(L['x0'], b['x0'])
                L['y0'] = min(L['y0'], b['y0'])
                L['x1'] = max(L['x1'], b['x1'])
                L['y1'] = max(L['y1'], b['y1'])
                break
        else:
            lines.append(dict(b))

    for L in lines:
        L['light'] = is_dark_card
    return icon_box, sorted(lines, key=lambda z: z['y0'])


def light_in_block(arr, box):
    """Light glyphs inside a coloured/dark block -> candidate line boxes.

    Insets slightly from the outer bounding box so white rounded corners of
    accent nodes are never mistaken for light text glyphs. Splits at wide
    horizontal gaps so decorative icons and separate labels become distinct.
    """
    x0, y0, x1, y1 = box
    H, W, _ = arr.shape
    bw, bh = x1 - x0 + 1, y1 - y0 + 1
    inset_x = min(14, max(4, bw // 12))
    inset_y = min(8, max(2, bh // 10))
    x0, y0 = max(0, x0 + inset_x), max(0, y0 + inset_y)
    x1, y1 = min(W - 1, x1 - inset_x), min(H - 1, y1 - inset_y)
    if x1 <= x0 or y1 <= y0:
        return []
    reg = np.asarray(arr[y0:y1 + 1, x0:x1 + 1], dtype=np.float32)
    lum = 0.299 * reg[:, :, 0] + 0.587 * reg[:, :, 1] + 0.114 * reg[:, :, 2]
    thr = max(175.0, min(200.0, float(np.median(lum)) + 55.0))
    m = ndimage.binary_opening(
        ndimage.binary_closing(lum > thr, np.ones((3, 3), bool)),
        np.ones((2, 2), bool))
    if m.sum() < 30:
        return []
    lab, _ = ndimage.label(m)

    blobs = []
    for i, sl in enumerate(ndimage.find_objects(lab), start=1):
        if int((lab[sl] == i).sum()) >= 20:
            blobs.append(list(comp_bbox(lab, i, sl)))
    blobs.sort(key=lambda b: b[1])

    lines = []
    for b in blobs:
        for L in lines:
            if not (b[3] < L[1] - 6 or b[1] > L[3] + 6):
                L[0] = min(L[0], b[0])
                L[1] = min(L[1], b[1])
                L[2] = max(L[2], b[2])
                L[3] = max(L[3], b[3])
                break
        else:
            lines.append(list(b))

    out = []
    gap_px = max(32, int(0.025 * W))
    for L in sorted(lines, key=lambda z: z[1]):
        strip = m[L[1]:L[3] + 1, L[0]:L[2] + 1]
        idx = np.where(strip.any(axis=0))[0]
        if len(idx) == 0:
            continue
        segs, gs, prev = [], idx[0], idx[0]
        for i in idx[1:]:
            if i - prev > gap_px:
                segs.append((gs, prev))
                gs = i
            prev = i
        segs.append((gs, prev))
        for (sa, sb) in segs:
            rows = np.where(strip[:, sa:sb + 1].any(axis=1))[0]
            if len(rows) == 0:
                continue
            out.append([x0 + L[0] + int(sa), y0 + L[1] + int(rows.min()),
                        x0 + L[0] + int(sb), y0 + L[1] + int(rows.max())])
    return out


def dark_outside(arr, cards, accent_boxes):
    """Dark text sitting directly on the page background (title, footnote).

    Excludes cards, accent bars, and saturated coloured graphics (such as
    connector arrows), and applies a fill-ratio filter so faint decorative
    curves are ignored.
    """
    H, W, _ = arr.shape
    is_dark, _, bg_lum = detect_canvas_polarity(arr)
    lum, sat, chroma = rgb_to_hsv_metrics(arr)
    accent_gfx = is_accent_pixel(lum, sat, chroma,
                                 min_chroma=65.0, min_sat=0.35, max_lum=220.0)
    if is_dark:
        m = (lum > bg_lum + 65.0) & (~accent_gfx)
    else:
        m = (lum < 165.0) & (~accent_gfx)
    excl = np.zeros((H, W), bool)
    for (x0, y0, x1, y1) in list(cards) + list(accent_boxes):
        excl[max(0, y0 - 4):min(H - 1, y1) + 5,
             max(0, x0 - 4):min(W - 1, x1) + 5] = True
    m &= ~excl
    m = ndimage.binary_opening(
        ndimage.binary_closing(m, np.ones((3, 15), bool)),
        np.ones((3, 3), bool))
    if m.sum() < 60:
        return []
    lab, _ = ndimage.label(m)

    blobs = []
    for i, sl in enumerate(ndimage.find_objects(lab), start=1):
        comp = (lab[sl] == i)
        area = int(comp.sum())
        if area < 60:
            continue
        x0, y0, x1, y1 = comp_bbox(lab, i, sl)
        if area / float((x1 - x0 + 1) * (y1 - y0 + 1)) < 0.12:
            continue
        blobs.append([x0, y0, x1, y1])

    # Merge blobs on the same horizontal row band with modest gap (e.g. spaces
    # after full-width Chinese punctuation like "，", "：", "。").
    row_gap_x = max(40, int(0.03 * W))
    merged = []
    for b in sorted(blobs, key=lambda z: (z[1], z[0])):
        for L in merged:
            same_row = not (b[3] < L[1] - 4 or b[1] > L[3] + 4)
            close_x = not (b[0] > L[2] + row_gap_x or b[2] < L[0] - row_gap_x)
            if same_row and close_x:
                L[0] = min(L[0], b[0])
                L[1] = min(L[1], b[1])
                L[2] = max(L[2], b[2])
                L[3] = max(L[3], b[3])
                break
        else:
            merged.append(list(b))
    return sorted(merged, key=lambda z: (z[1], z[0]))


# ------------------------------------------------------------------ review
def flag_for_review(b, accent_blocks, W, H):
    """Decide whether a detected block needs human confirmation before build.

    Uses actual image dimensions (W, H) rather than hard-coded resolution.
    """
    bw, bh = b['w'], b['h']
    txt = b.get('text', '')
    src = b.get('source', '')

    # 1) Text on a coloured/dark bar must be confirmed by eye: white circles,
    #    decorative icons, and labels all read as "light on dark/accent".
    if src in ('accent', 'blue'):
        for (bx0, by0, bx1, by1) in accent_blocks:
            if (b['x'] <= bx0 + 4 and b['y'] <= by0 + 4
                    and b['x'] + bw >= bx1 - 4 and b['y'] + bh >= by1 - 4):
                return True, ('rect covers a whole accent block (%dx%d) — '
                              'narrow it to the glyphs'
                              % (bx1 - bx0, by1 - by0))
        return True, 'light-on-accent text: confirm the rect and string by eye'

    # 2) Lone short token in a near-square box is probably a badge circle.
    if len(txt) <= 2 and bw <= 60 and abs(bw - bh) <= 8 and bh >= 28:
        return True, 'short token in a square box — is this a badge circle?'

    # 3) Dynamic page-size check (titles/banners on 'page' may be wider).
    if src == 'page':
        if bw > 0.90 * W or bh > 0.25 * H:
            return True, 'page text box is unusually large (%dx%d)' % (bw, bh)
    else:
        if bw > 0.55 * W or bh > 0.55 * H:
            return True, 'box is a large share of the page (%dx%d)' % (bw, bh)
    return False, ''


def measure_image(image_path, font_override=None):
    """Measure a diagram image and return a spec dict (no absolute paths stored)."""
    with Image.open(image_path) as im:
        arr = np.asarray(im.convert('RGB'))
    H, W = arr.shape[:2]
    is_dark, bg_rgb, _ = detect_canvas_polarity(arr)
    lum, sat, chroma = rgb_to_hsv_metrics(arr)

    cards = find_cards(arr)
    accent_blocks = find_accent_blocks(arr, cards)

    blocks, icons, n_card, n_accent, n_page = [], [], 0, 0, 0
    for card in cards:
        if is_canvas(card, W, H):
            continue
        icon_box, lines = split_card(lum, sat, chroma, card)
        if icon_box:
            icons.append(icon_box)
        for i, ln in enumerate(lines, start=1):
            w = ln['x1'] - ln['x0'] + 1
            h = ln['y1'] - ln['y0'] + 1
            light_line = bool(ln.get('light', False))
            blocks.append({
                'text': '[L%d]' % i,
                'x': card[0] + ln['x0'] - 3, 'y': card[1] + ln['y0'] - 3,
                'w': w + 6, 'h': h + 6,
                'ink_w': w, 'ink_h': h,
                'size_px': None, 'bold': (i == 1),
                'colour': dominant_colour(arr, card[0] + ln['x0'],
                                          card[1] + ln['y0'],
                                          card[0] + ln['x1'],
                                          card[1] + ln['y1'],
                                          light=light_line),
                'align': 'left', 'source': 'card',
            })
            n_card += 1

    for bx in accent_blocks:
        for (x0, y0, x1, y1) in light_in_block(arr, bx):
            blocks.append({
                'text': '[B]',
                'x': x0 - 3, 'y': y0 - 3,
                'w': (x1 - x0) + 6, 'h': (y1 - y0) + 6,
                'ink_w': x1 - x0 + 1, 'ink_h': y1 - y0 + 1,
                'size_px': None, 'bold': True,
                'colour': '#FFFFFF', 'align': 'left', 'source': 'accent',
            })
            n_accent += 1

    page_rects = dark_outside(arr, cards, accent_blocks)
    for i, (x0, y0, x1, y1) in enumerate(page_rects, start=1):
        w = x1 - x0 + 1
        h = y1 - y0 + 1
        cx = (x0 + x1) / 2.0
        align = 'center' if abs(cx - W / 2.0) <= 0.10 * W else 'left'
        blocks.append({
            'text': '[P%d]' % i,
            'x': x0 - 3, 'y': y0 - 3,
            'w': w + 6, 'h': h + 6,
            'ink_w': w, 'ink_h': h,
            'size_px': None, 'bold': (h >= int(0.03 * H)),
            'colour': dominant_colour(arr, x0, y0, x1, y1, light=is_dark),
            'align': align, 'source': 'page',
        })
        n_page += 1

    # ---- review queue ----------------------------------------------------
    queue = []
    for i, b in enumerate(blocks):
        need, why = flag_for_review(b, accent_blocks, W, H)
        b['needs_review'] = need
        b['review_reason'] = why
        if need:
            queue.append({'index': i, 'text': b['text'],
                          'x': b['x'], 'y': b['y'],
                          'w': b['w'], 'h': b['h'], 'reason': why})

    # Every block (card, accent, page) emits exactly one padded erase rect.
    rects = [[b['x'] - 4, b['y'] - 4, b['x'] + b['w'] + 4, b['y'] + b['h'] + 4]
             for b in blocks]

    _, _, detected_font = find_default_fonts()
    spec = {
        'size': [W, H],
        'theme': 'dark' if is_dark else 'light',
        'canvas_bg': '#%02X%02X%02X' % bg_rgb,
        'source_image': os.path.basename(image_path),
        'text_blocks': blocks,
        'text_rects': rects,
        'icon_boxes': icons,
        'cards': cards,
        'accent_blocks': accent_blocks,
        'blue_blocks': accent_blocks,   # legacy alias for backward compat
        'page_text_rects': page_rects,
        'slide_width_in': 13.3333,
        'font': font_override or detected_font,
        'review_queue': queue,
        'notes': ('Replace every [L*] / [B] / [P*] placeholder with real text, '
                  'verify every entry in review_queue, then run calibrate.py.'),
    }
    return spec, {'cards': len(cards), 'accent_blocks': len(accent_blocks),
                  'icons': len(icons), 'card_text': n_card,
                  'accent_text': n_accent, 'page_text': n_page}


def main():
    ensure_utf8_stdio()
    ap = argparse.ArgumentParser(
        description='Measure a diagram image into spec.json (multi-theme HSV).'
    )
    ap.add_argument('image', help='Source diagram PNG/JPG')
    ap.add_argument('--out', required=True, help='Output spec.json path')
    ap.add_argument('--font', default=None,
                    help='Override default font family name in spec.json')
    args = ap.parse_args()

    spec, counts = measure_image(args.image, font_override=args.font)
    W, H = spec['size']
    queue = spec['review_queue']
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)

    print('size          : %d x %d (theme=%s, bg=%s)' % (W, H, spec['theme'], spec['canvas_bg']))
    print('cards         : %d' % counts['cards'])
    print('accent blocks : %d' % counts['accent_blocks'])
    print('icons         : %d' % counts['icons'])
    print('card text     : %d' % counts['card_text'])
    print('accent text   : %d' % counts['accent_text'])
    print('page text     : %d' % counts['page_text'])
    print('-> %s' % args.out)

    if queue:
        print('\n!! REVIEW QUEUE — %d block(s) cannot be trusted as-is:' % len(queue))
        for q in queue:
            print('   #%-3d %-8s x%-5d y%-5d w%-5d h%-4d  %s'
                  % (q['index'], q['text'], q['x'], q['y'], q['w'], q['h'],
                     q['reason']))
        print('   Every accent/dark-bar block is queued by design: white circles,')
        print('   decorative icons and labels all read as "light on dark".')
    else:
        print('\nreview queue  : empty')

    print('\nNEXT: run erase_text.py, fill in real text & clear review_queue,')
    print('      then run calibrate.py')


if __name__ == '__main__':
    main()
