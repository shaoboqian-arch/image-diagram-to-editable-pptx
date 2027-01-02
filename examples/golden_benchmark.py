# -*- coding: utf-8 -*-
"""
Synthetic multi-style visual golden benchmark suite (`v1.1.0`).

Generates 4 new representative diagram styles using pure Pillow drawing
(ZERO real business screenshots, ZERO local absolute paths):
  1. dark_arch      (1600x900) — dark charcoal canvas, slate cards, light ink
  2. dense_workflow (1600x960) — 3x3 dense rounded workflow cards + arrows
  3. cjk_latin_mix  (1500x860) — heavy CJK + Latin technical strings & banners
  4. multicolor     (1520x880) — 6-hue saturated accent nodes + arrows + banner
"""
import argparse
import json
import os
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPTS_DIR = os.path.join(REPO_ROOT, 'scripts')
if EXAMPLES_DIR not in sys.path:
    sys.path.insert(0, EXAMPLES_DIR)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import generate_demo
import harness
import measure
from generate_demo import _draw_icon, _draw_label, _horizontal_gradient_bar, _load_fonts


def _arrow_down(draw, cx, y0, y1, colour):
    draw.line((cx, y0, cx, y1 - 8), fill=colour, width=4)
    draw.polygon([(cx - 8, y1 - 12), (cx + 8, y1 - 12), (cx, y1)], fill=colour)


def _arrow_right(draw, x0, x1, cy, colour):
    draw.line((x0, cy, x1 - 8, cy), fill=colour, width=4)
    draw.polygon([(x1 - 12, cy - 8), (x1 - 12, cy + 8), (x1, cy)], fill=colour)


def generate_dark_architecture(out_path, truth_path=None):
    """1600x900 dark-mode architecture diagram with slate cards & bright text."""
    bold_p, reg_p, family = _load_fonts()
    W, H = 1600, 900
    img = Image.new('RGB', (W, H), (16, 22, 34))
    draw = ImageDraw.Draw(img)
    truth = []

    f_title = ImageFont.truetype(bold_p, 42)
    f_bar = ImageFont.truetype(bold_p, 24)
    f_card_t = ImageFont.truetype(bold_p, 23)
    f_card_b = ImageFont.truetype(reg_p, 18)

    _draw_label(draw, '深色主题云原生推理架构图', W // 2, 56, f_title,
                (238, 244, 255), anchor='mm', truth=truth, align='center', bold=True)

    _horizontal_gradient_bar(img, (60, 122, 1540, 178), (34, 118, 212), (42, 168, 198), radius=10)
    _draw_label(draw, '接入与安全校验层', W // 2, 150, f_bar,
                (255, 255, 255), anchor='mm', truth=truth, align='center', bold=True)

    cards = [
        (60, 214, 780, 410, '统一请求网关', '限流鉴权与协议路由转换', (32, 124, 224), 'grid'),
        (820, 214, 1540, 410, '策略风控中心', '敏感词脱敏与访问审计日志', (42, 168, 128), 'bars'),
        (60, 474, 780, 670, '本地推理集群', '多模型调度与缓存命中加速', (126, 78, 214), 'nodes'),
        (820, 474, 1540, 670, '可观测性看板', '延迟追踪与异常告警汇总', (228, 118, 36), 'diamond'),
    ]
    for x0, y0, x1, y1, title, body, ic_col, shape in cards:
        draw.rounded_rectangle((x0, y0, x1, y1), radius=16, fill=(28, 37, 54),
                               outline=(56, 72, 98), width=2)
        _draw_icon(draw, (x0 + 36, y0 + 62, x0 + 108, y0 + 134),
                   ic_col, (255, 255, 255), shape=shape)
        _draw_label(draw, title, x0 + 138, y0 + 64, f_card_t,
                    (236, 242, 252), anchor='lt', truth=truth, align='left', bold=True)
        _draw_label(draw, body, x0 + 138, y0 + 114, f_card_b,
                    (184, 197, 214), anchor='lt', truth=truth, align='left', bold=False)

    _arrow_down(draw, 420, 414, 470, (96, 172, 248))
    _arrow_down(draw, 1180, 414, 470, (96, 172, 248))

    _horizontal_gradient_bar(img, (60, 724, 1540, 788), (54, 76, 138), (82, 56, 148), radius=12)
    _draw_label(draw, '全链路加密传输｜零外发隔离运行', W // 2, 756, f_bar,
                (255, 255, 255), anchor='mm', truth=truth, align='center', bold=True)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    img.save(out_path)
    if truth_path:
        with open(truth_path, 'w', encoding='utf-8') as f:
            json.dump({'font': family, 'size': [W, H], 'labels': truth},
                      f, ensure_ascii=False, indent=2)
    return truth


def generate_dense_workflow(out_path, truth_path=None):
    """1600x960 dense 3x3 workflow diagram with arrows between cards."""
    bold_p, reg_p, family = _load_fonts()
    W, H = 1600, 960
    img = Image.new('RGB', (W, H), (242, 245, 250))
    draw = ImageDraw.Draw(img)
    truth = []

    f_title = ImageFont.truetype(bold_p, 38)
    f_card_t = ImageFont.truetype(bold_p, 21)
    f_card_b = ImageFont.truetype(reg_p, 16)

    _draw_label(draw, '密集型九宫格流程编排图', W // 2, 52, f_title,
                (22, 36, 62), anchor='mm', truth=truth, align='center', bold=True)

    grid = [
        [('需求采集', '汇集原始业务诉求'), ('边界梳理', '明确输入输出范围'), ('方案评审', '核验可行性与风险')],
        [('模块拆解', '划分职责与接口'), ('核心实现', '完成确定性编码'), ('单测护栏', '覆盖边界与异常')],
        [('集成联调', '验证端到端链路'), ('门禁检查', '隐私与质量双审'), ('版本发布', '归档说明与回溯')],
    ]
    cw, ch = 440, 190
    gx, gy = 60, 60
    x_starts = [80, 80 + cw + gx, 80 + 2 * (cw + gx)]
    y_starts = [130, 130 + ch + gy, 130 + 2 * (ch + gy)]

    for r in range(3):
        for c in range(3):
            x0, y0 = x_starts[c], y_starts[r]
            x1, y1 = x0 + cw, y0 + ch
            t, b = grid[r][c]
            draw.rounded_rectangle((x0, y0, x1, y1), radius=14, fill=(255, 255, 255),
                                   outline=(210, 222, 238), width=2)
            _draw_label(draw, t, x0 + 36, y0 + 54, f_card_t,
                        (24, 42, 72), anchor='lt', truth=truth, align='left', bold=True)
            _draw_label(draw, b, x0 + 36, y0 + 104, f_card_b,
                        (82, 98, 122), anchor='lt', truth=truth, align='left', bold=False)
            if c < 2:
                _arrow_right(draw, x1 + 4, x_starts[c + 1] - 4, (y0 + y1) // 2, (52, 122, 214))
        if r < 2:
            for c in range(3):
                cx = x_starts[c] + cw // 2
                _arrow_down(draw, cx, y_starts[r] + ch + 4, y_starts[r + 1] - 4, (52, 122, 214))

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    img.save(out_path)
    if truth_path:
        with open(truth_path, 'w', encoding='utf-8') as f:
            json.dump({'font': family, 'size': [W, H], 'labels': truth},
                      f, ensure_ascii=False, indent=2)
    return truth


def generate_cjk_latin_mixed(out_path, truth_path=None):
    """1500x860 diagram rich in CJK/Latin mixed technical labels."""
    bold_p, reg_p, family = _load_fonts()
    W, H = 1500, 860
    img = Image.new('RGB', (W, H), (244, 247, 251))
    draw = ImageDraw.Draw(img)
    truth = []

    f_title = ImageFont.truetype(bold_p, 38)
    f_bar = ImageFont.truetype(bold_p, 22)
    f_card_t = ImageFont.truetype(bold_p, 22)
    f_card_b = ImageFont.truetype(reg_p, 18)

    _draw_label(draw, 'Hybrid RAG 与 MCP 协议架构图', W // 2, 54, f_title,
                (18, 36, 68), anchor='mm', truth=truth, align='center', bold=True)

    _horizontal_gradient_bar(img, (60, 120, 1440, 174), (24, 92, 186), (48, 138, 222), radius=10)
    _draw_label(draw, 'SQLite FTS5 与 TF-IDF 双路检索层', W // 2, 147, f_bar,
                (255, 255, 255), anchor='mm', truth=truth, align='center', bold=True)

    cards = [
        (60, 214, 720, 444, 'stdio JSON-RPC 2.0 服务端', '支持 NDJSON 与 Content-Length 帧解析', 'grid'),
        (780, 214, 1440, 444, 'Token 预算硬裁剪引擎', '严格控制 max_tokens 防止爆窗溢出', 'bars'),
    ]
    for x0, y0, x1, y1, t, b, shape in cards:
        draw.rounded_rectangle((x0, y0, x1, y1), radius=16, fill=(255, 255, 255),
                               outline=(214, 224, 238), width=2)
        _draw_icon(draw, (x0 + 34, y0 + 70, x0 + 102, y0 + 138),
                   (28, 108, 212), (255, 255, 255), shape=shape)
        _draw_label(draw, t, x0 + 128, y0 + 70, f_card_t,
                    (20, 38, 66), anchor='lt', truth=truth, align='left', bold=True)
        _draw_label(draw, b, x0 + 128, y0 + 122, f_card_b,
                    (78, 94, 118), anchor='lt', truth=truth, align='left', bold=False)

    _horizontal_gradient_bar(img, (60, 504, 1440, 558), (22, 138, 104), (36, 172, 128), radius=10)
    _draw_label(draw, 'RRF 融合排序与 SKILL.md 调用协议', W // 2, 531, f_bar,
                (255, 255, 255), anchor='mm', truth=truth, align='center', bold=True)

    draw.rounded_rectangle((60, 598, 1440, 744), radius=16, fill=(255, 255, 255),
                           outline=(212, 232, 224), width=2)
    _draw_label(draw, 'Python 3.12 零依赖标准库运行时', 100, 636, f_card_t,
                (22, 52, 42), anchor='lt', truth=truth, align='left', bold=True)
    _draw_label(draw, '兼容 Windows macOS Linux 三端 GitHub Actions CI', 100, 686, f_card_b,
                (70, 98, 86), anchor='lt', truth=truth, align='left', bold=False)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    img.save(out_path)
    if truth_path:
        with open(truth_path, 'w', encoding='utf-8') as f:
            json.dump({'font': family, 'size': [W, H], 'labels': truth},
                      f, ensure_ascii=False, indent=2)
    return truth


def generate_multicolor_nodes(out_path, truth_path=None):
    """1520x880 6-hue saturated accent node diagram with arrows & dark banner."""
    bold_p, reg_p, family = _load_fonts()
    W, H = 1520, 880
    img = Image.new('RGB', (W, H), (247, 248, 250))
    draw = ImageDraw.Draw(img)
    truth = []

    f_title = ImageFont.truetype(bold_p, 40)
    f_node = ImageFont.truetype(bold_p, 24)
    f_banner = ImageFont.truetype(bold_p, 22)

    _draw_label(draw, '多色节点全链路自动化拓扑图', W // 2, 56, f_title,
                (30, 34, 42), anchor='mm', truth=truth, align='center', bold=True)

    rows = [
        [
            ((60, 150, 460, 290), (24, 102, 214), (48, 144, 240), '蓝色采集节点'),
            ((560, 150, 960, 290), (222, 104, 24), (242, 142, 52), '橙色清洗节点'),
            ((1060, 150, 1460, 290), (22, 144, 88), (48, 182, 122), '绿色标定节点'),
        ],
        [
            ((60, 400, 460, 540), (196, 42, 58), (226, 78, 92), '红色校验节点'),
            ((560, 400, 960, 540), (112, 54, 174), (148, 88, 208), '紫色导出节点'),
            ((1060, 400, 1460, 540), (16, 134, 156), (42, 172, 196), '青色归档节点'),
        ],
    ]
    for r_idx, row in enumerate(rows):
        for c_idx, (box, c1, c2, label) in enumerate(row):
            _horizontal_gradient_bar(img, box, c1, c2, radius=14)
            cx = (box[0] + box[2]) // 2
            cy = (box[1] + box[3]) // 2
            _draw_label(draw, label, cx, cy, f_node, (255, 255, 255),
                        anchor='mm', truth=truth, align='center', bold=True)
            if c_idx < 2:
                _arrow_right(draw, box[2] + 6, row[c_idx + 1][0][0] - 6, cy, (52, 122, 214))
        if r_idx == 0:
            for c_idx in range(3):
                cx = (row[c_idx][0][0] + row[c_idx][0][2]) // 2
                _arrow_down(draw, cx, 296, 394, (52, 122, 214))

    _horizontal_gradient_bar(img, (60, 650, 1460, 720), (42, 48, 58), (64, 72, 86), radius=12)
    _draw_label(draw, '六色高饱和节点｜跨色相通用检测｜自动拓扑导出', W // 2, 685, f_banner,
                (255, 255, 255), anchor='mm', truth=truth, align='center', bold=True)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    img.save(out_path)
    if truth_path:
        with open(truth_path, 'w', encoding='utf-8') as f:
            json.dump({'font': family, 'size': [W, H], 'labels': truth},
                      f, ensure_ascii=False, indent=2)
    return truth


SCENARIOS = {
    'dark_arch': (generate_dark_architecture, True),
    'dense_workflow': (generate_dense_workflow, True),
    'cjk_latin_mix': (generate_cjk_latin_mixed, False),
    'multicolor': (generate_multicolor_nodes, True),
}


def run_golden_suite(work_dir=None, include_legacy=True, with_libreoffice=True):
    """Run all golden benchmark scenarios via harness and return quantitative summary."""
    own_tmp = None
    if work_dir is None:
        own_tmp = tempfile.TemporaryDirectory(prefix='diagram-golden-')
        work_dir = own_tmp.name
    try:
        items = list(SCENARIOS.items())
        if include_legacy:
            items.append(('demo_blue', (generate_demo.generate_blue_demo, True)))
            items.append(('demo_multitheme', (generate_demo.generate_multitheme_demo, False)))

        results = []
        for name, (gen_fn, expect_edges) in items:
            src = os.path.join(work_dir, f'{name}.png')
            truth = os.path.join(work_dir, f'{name}_truth.json')
            spec_p = os.path.join(work_dir, f'{name}_spec.json')
            pptx_p = os.path.join(work_dir, f'{name}.pptx')
            bg_p = os.path.join(work_dir, f'{name}_bg.png')
            diff_p = os.path.join(work_dir, f'{name}_diff.png')

            labels = gen_fn(src, truth)
            spec, _ = measure.measure_image(src)
            with open(spec_p, 'w', encoding='utf-8') as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)
            matched, total = generate_demo.fill_spec_from_truth(spec_p, truth)

            rep = harness.run_harness(
                src, pptx_p, spec_path=spec_p, out_bg=bg_p, out_diff=diff_p,
                skip_verify=(not with_libreoffice),
            )
            results.append({
                'scenario': name,
                'theme': rep['theme'],
                'labels_matched': matched,
                'labels_total': total,
                'label_recall': round(matched / max(total, 1), 4),
                'ok': rep['ok'],
                'healed': rep['healed'],
                'attempts': rep['attempts'],
                'expect_edges': expect_edges,
                'gates': rep['gates'],
                'diagnostics': rep['diagnostics'],
            })

        total_sc = len(results)
        return {
            'scenarios': total_sc,
            'passed': sum(1 for r in results if r['ok']),
            'residual_clean': sum(1 for r in results if r['gates']['residual_clean']),
            'editable_pass': sum(1 for r in results if r['gates']['editable_pass']),
            'verify_pass': sum(
                1 for r in results
                if r['gates']['verify_bad_blocks'] == 0
            ),
            'results': results,
        }
    finally:
        if own_tmp is not None:
            own_tmp.cleanup()


def main():
    ap = argparse.ArgumentParser(description='Run synthetic multi-style golden benchmark.')
    ap.add_argument('--no-legacy', action='store_true')
    ap.add_argument('--skip-verify', action='store_true')
    args = ap.parse_args()
    summary = run_golden_suite(
        include_legacy=(not args.no_legacy),
        with_libreoffice=(not args.skip_verify),
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
