# -*- coding: utf-8 -*-
"""
Generate synthetic business/architecture diagrams for demos and tests.

Contains ZERO real company or private data. Outputs clean, representative
diagrams featuring:
  * demo_blue_source.png       (1600x900 classic blue/white architecture diagram)
  * demo_multitheme_source.png (1440x810 orange / emerald / purple theme diagram)

Also provides a helper `fill_spec_from_truth()` that simulates the human / VLM
step of replacing [L*] / [B] / [P*] placeholders with actual text strings by
matching detected block centroids to known ground-truth labels.
"""
import argparse
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO_ROOT, 'scripts'))
from _common import find_default_fonts


def _load_fonts():
    bold_p, reg_p, family = find_default_fonts()
    if not bold_p or not reg_p:
        raise RuntimeError(
            'No usable font found for generating demo images. '
            'Set DIAGRAM_FONT_BOLD and DIAGRAM_FONT_REG.'
        )
    return bold_p, reg_p, family


def _draw_label(draw, text, x, y, font, fill, anchor='la', truth=None, align='left', bold=False):
    draw.text((x, y), text, font=font, fill=fill, anchor=anchor)
    bbox = draw.textbbox((x, y), text, font=font, anchor=anchor)
    if truth is not None:
        truth.append({
            'text': text,
            'bbox': list(bbox),
            'cx': (bbox[0] + bbox[2]) / 2.0,
            'cy': (bbox[1] + bbox[3]) / 2.0,
            'align': align,
            'bold': bold,
            'colour': '#%02X%02X%02X' % fill if isinstance(fill, tuple) else str(fill),
        })
    return bbox


def _draw_icon(draw, box, primary, accent, shape='grid'):
    x0, y0, x1, y1 = box
    draw.rounded_rectangle(box, radius=12, fill=primary)
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    if shape == 'grid':
        for dx in (-10, 4):
            for dy in (-10, 4):
                draw.rectangle((cx + dx, cy + dy, cx + dx + 9, cy + dy + 9), fill=accent)
    elif shape == 'bars':
        draw.rectangle((cx - 12, cy + 2, cx - 6, cy + 13), fill=accent)
        draw.rectangle((cx - 3, cy - 6, cx + 3, cy + 13), fill=accent)
        draw.rectangle((cx + 6, cy - 13, cx + 12, cy + 13), fill=accent)
    elif shape == 'nodes':
        draw.line((cx - 10, cy + 8, cx, cy - 10), fill=accent, width=3)
        draw.line((cx, cy - 10, cx + 10, cy + 8), fill=accent, width=3)
        for px, py in ((cx - 10, cy + 8), (cx, cy - 10), (cx + 10, cy + 8)):
            draw.ellipse((px - 5, py - 5, px + 5, py + 5), fill=accent)
    else:
        draw.polygon([(cx, cy - 13), (cx + 13, cy), (cx, cy + 13), (cx - 13, cy)], fill=accent)


def _horizontal_gradient_bar(img, box, left_rgb, right_rgb, radius=12):
    x0, y0, x1, y1 = box
    w, h = x1 - x0 + 1, y1 - y0 + 1
    grad = Image.new('RGB', (w, h))
    px = grad.load()
    for x in range(w):
        t = x / max(w - 1, 1)
        col = tuple(int(round(left_rgb[c] * (1 - t) + right_rgb[c] * t)) for c in range(3))
        for y in range(h):
            px[x, y] = col
    mask = Image.new('L', (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
    img.paste(grad, (x0, y0), mask)


def generate_blue_demo(out_path, truth_path=None):
    """1600x900 classic blue/white workflow architecture diagram."""
    bold_p, reg_p, family = _load_fonts()
    W, H = 1600, 900
    img = Image.new('RGB', (W, H), (239, 244, 251))
    draw = ImageDraw.Draw(img)
    truth = []

    f_title = ImageFont.truetype(bold_p, 46)
    f_bar = ImageFont.truetype(bold_p, 26)
    f_card_title = ImageFont.truetype(bold_p, 24)
    f_card_body = ImageFont.truetype(reg_p, 19)
    f_banner = ImageFont.truetype(bold_p, 24)
    f_note = ImageFont.truetype(reg_p, 18)

    # Header title (page text)
    _draw_label(draw, '企业数据处理与分析标准架构图', W // 2, 58, f_title,
                (18, 42, 76), anchor='mm', truth=truth, align='center', bold=True)

    # Two blue gradient section bars
    _horizontal_gradient_bar(img, (60, 128, 1540, 184), (24, 96, 204), (54, 146, 232), radius=10)
    _draw_label(draw, '核心采集与治理层', W // 2, 156, f_bar,
                (255, 255, 255), anchor='mm', truth=truth, align='center', bold=True)

    cards_top = [
        (60, 214, 780, 394, '数据接入中心', '支持 API、数据库与日志流实时接入', 'grid'),
        (820, 214, 1540, 394, '质量校验引擎', '自动执行规则校验、去重与异常告警', 'bars'),
    ]
    for x0, y0, x1, y1, title, body, shape in cards_top:
        draw.rounded_rectangle((x0, y0, x1, y1), radius=16, fill=(255, 255, 255),
                               outline=(214, 226, 242), width=2)
        _draw_icon(draw, (x0 + 36, y0 + 54, x0 + 108, y0 + 126),
                   (29, 108, 219), (255, 255, 255), shape=shape)
        _draw_label(draw, title, x0 + 138, y0 + 56, f_card_title,
                    (20, 38, 66), anchor='lt', truth=truth, align='left', bold=True)
        _draw_label(draw, body, x0 + 138, y0 + 106, f_card_body,
                    (78, 96, 120), anchor='lt', truth=truth, align='left', bold=False)

    # Connector arrows
    for cx in (420, 1180):
        draw.line((cx, 398, cx, 434), fill=(52, 126, 222), width=4)
        draw.polygon([(cx - 9, 424), (cx + 9, 424), (cx, 440)], fill=(52, 126, 222))

    _horizontal_gradient_bar(img, (60, 446, 1540, 502), (24, 96, 204), (54, 146, 232), radius=10)
    _draw_label(draw, '模型计算与服务交付层', W // 2, 474, f_bar,
                (255, 255, 255), anchor='mm', truth=truth, align='center', bold=True)

    cards_bot = [
        (60, 532, 780, 712, '指标计算服务', '统一口径汇总 KPI 与趋势分析结果', 'nodes'),
        (820, 532, 1540, 712, '开放接口网关', '通过 REST 与 Webhook 对接下游系统', 'diamond'),
    ]
    for x0, y0, x1, y1, title, body, shape in cards_bot:
        draw.rounded_rectangle((x0, y0, x1, y1), radius=16, fill=(255, 255, 255),
                               outline=(214, 226, 242), width=2)
        _draw_icon(draw, (x0 + 36, y0 + 54, x0 + 108, y0 + 126),
                   (18, 128, 196), (255, 255, 255), shape=shape)
        _draw_label(draw, title, x0 + 138, y0 + 56, f_card_title,
                    (20, 38, 66), anchor='lt', truth=truth, align='left', bold=True)
        _draw_label(draw, body, x0 + 138, y0 + 106, f_card_body,
                    (78, 96, 120), anchor='lt', truth=truth, align='left', bold=False)

    # Bottom dark banner
    _horizontal_gradient_bar(img, (60, 750, 1540, 814), (16, 46, 94), (28, 72, 138), radius=12)
    _draw_label(draw, '统一安全策略｜全链路审计追踪｜跨环境一键部署', W // 2, 782, f_banner,
                (255, 255, 255), anchor='mm', truth=truth, align='center', bold=True)

    # Footer note (left-aligned to match typical diagram footnotes)
    _draw_label(draw, '注：本图为自动化测试与开源演示生成的合成架构图，不含任何真实业务数据。',
                60, 856, f_note, (88, 104, 128), anchor='lm', truth=truth, align='left', bold=False)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    img.save(out_path)
    if truth_path:
        with open(truth_path, 'w', encoding='utf-8') as f:
            json.dump({'font': family, 'size': [W, H], 'labels': truth},
                      f, ensure_ascii=False, indent=2)
    return truth


def generate_multitheme_demo(out_path, truth_path=None):
    """1440x810 orange / emerald / purple diagram verifying non-blue HSV detection."""
    bold_p, reg_p, family = _load_fonts()
    W, H = 1440, 810
    img = Image.new('RGB', (W, H), (247, 245, 242))
    draw = ImageDraw.Draw(img)
    truth = []

    f_title = ImageFont.truetype(bold_p, 40)
    f_bar = ImageFont.truetype(bold_p, 24)
    f_card_title = ImageFont.truetype(bold_p, 22)
    f_card_body = ImageFont.truetype(reg_p, 18)
    f_banner = ImageFont.truetype(bold_p, 22)

    _draw_label(draw, '多主题配色自动化管线总览', W // 2, 54, f_title,
                (40, 34, 30), anchor='mm', truth=truth, align='center', bold=True)

    # Orange bar + card
    _horizontal_gradient_bar(img, (60, 120, 460, 174), (214, 92, 20), (240, 134, 46), radius=10)
    _draw_label(draw, '橙色输入阶段', 260, 147, f_bar, (255, 255, 255),
                anchor='mm', truth=truth, align='center', bold=True)
    draw.rounded_rectangle((60, 200, 460, 560), radius=14, fill=(255, 255, 255),
                           outline=(236, 224, 212), width=2)
    _draw_icon(draw, (90, 232, 156, 298), (228, 108, 28), (255, 255, 255), shape='grid')
    _draw_label(draw, '图像预处理', 180, 244, f_card_title, (46, 36, 28),
                anchor='lt', truth=truth, align='left', bold=True)
    _draw_label(draw, '自动定位白卡与彩色图标', 90, 336, f_card_body, (92, 82, 74),
                anchor='lt', truth=truth, align='left', bold=False)

    # Emerald green bar + card
    _horizontal_gradient_bar(img, (520, 120, 920, 174), (22, 138, 88), (46, 176, 118), radius=10)
    _draw_label(draw, '绿色处理阶段', 720, 147, f_bar, (255, 255, 255),
                anchor='mm', truth=truth, align='center', bold=True)
    draw.rounded_rectangle((520, 200, 920, 560), radius=14, fill=(255, 255, 255),
                           outline=(212, 236, 224), width=2)
    _draw_icon(draw, (550, 232, 616, 298), (28, 152, 98), (255, 255, 255), shape='bars')
    _draw_label(draw, '逐块像素标定', 640, 244, f_card_title, (28, 48, 38),
                anchor='lt', truth=truth, align='left', bold=True)
    _draw_label(draw, '插值去字保留完整渐变背景', 550, 336, f_card_body, (72, 96, 84),
                anchor='lt', truth=truth, align='left', bold=False)

    # Purple bar + card
    _horizontal_gradient_bar(img, (980, 120, 1380, 174), (108, 52, 168), (146, 86, 206), radius=10)
    _draw_label(draw, '紫色验收阶段', 1180, 147, f_bar, (255, 255, 255),
                anchor='mm', truth=truth, align='center', bold=True)
    draw.rounded_rectangle((980, 200, 1380, 560), radius=14, fill=(255, 255, 255),
                           outline=(226, 214, 238), width=2)
    _draw_icon(draw, (1010, 232, 1076, 298), (122, 64, 184), (255, 255, 255), shape='nodes')
    _draw_label(draw, '自动化门禁', 1100, 244, f_card_title, (42, 28, 56),
                anchor='lt', truth=truth, align='left', bold=True)
    _draw_label(draw, '校验可编辑性与排版对齐偏差', 1010, 336, f_card_body, (86, 72, 102),
                anchor='lt', truth=truth, align='left', bold=False)

    # Dark charcoal banner at bottom
    _horizontal_gradient_bar(img, (60, 632, 1380, 696), (44, 48, 56), (62, 68, 78), radius=12)
    _draw_label(draw, '多主题通用色块检测｜兼容橙绿紫及深色横幅', W // 2, 664, f_banner,
                (255, 255, 255), anchor='mm', truth=truth, align='center', bold=True)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    img.save(out_path)
    if truth_path:
        with open(truth_path, 'w', encoding='utf-8') as f:
            json.dump({'font': family, 'size': [W, H], 'labels': truth},
                      f, ensure_ascii=False, indent=2)
    return truth


def fill_spec_from_truth(spec_path, truth_path):
    """Match detected text_blocks to nearest ground-truth label & clear review."""
    with open(spec_path, encoding='utf-8') as f:
        spec = json.load(f)
    with open(truth_path, encoding='utf-8') as f:
        truth = json.load(f)

    labels = list(truth['labels'])
    used = set()
    matched = 0
    for blk in spec['text_blocks']:
        cx = blk['x'] + blk['w'] / 2.0
        cy = blk['y'] + blk['h'] / 2.0
        best_i, best_d = None, 1e9
        for i, lab in enumerate(labels):
            if i in used:
                continue
            d = abs(cx - lab['cx']) + abs(cy - lab['cy'])
            if d < best_d:
                best_d, best_i = d, i
        if best_i is not None and best_d < 80:
            lab = labels[best_i]
            used.add(best_i)
            blk['text'] = lab['text']
            blk['align'] = lab['align']
            blk['bold'] = lab['bold']
            blk['colour'] = lab['colour']
            blk['needs_review'] = False
            blk['review_reason'] = ''
            matched += 1

    spec['review_queue'] = []
    with open(spec_path, 'w', encoding='utf-8') as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    return matched, len(labels)


def main():
    ap = argparse.ArgumentParser(description='Generate synthetic demo diagrams.')
    ap.add_argument('--out-dir', default=os.path.dirname(os.path.abspath(__file__)))
    args = ap.parse_args()

    blue_png = os.path.join(args.out_dir, 'demo_blue_source.png')
    blue_truth = os.path.join(args.out_dir, 'demo_blue_truth.json')
    generate_blue_demo(blue_png, blue_truth)
    print('generated:', blue_png)

    multi_png = os.path.join(args.out_dir, 'demo_multitheme_source.png')
    multi_truth = os.path.join(args.out_dir, 'demo_multitheme_truth.json')
    generate_multitheme_demo(multi_png, multi_truth)
    print('generated:', multi_png)


if __name__ == '__main__':
    main()
