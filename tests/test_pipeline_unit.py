# -*- coding: utf-8 -*-
"""Unit tests covering multi-theme HSV detection and all regression fixes."""
import json
import os
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.oxml.ns import qn
from pptx.util import Pt

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, 'scripts')
sys.path.insert(0, SCRIPTS_DIR)

import _common
import build_pptx
import calibrate
import check_editable
import erase_text
import measure


class TestCommonHelpers(unittest.TestCase):
    def test_hsv_metrics_distinguish_accent_from_grey(self):
        arr = np.array([
            [[255, 255, 255], [30, 30, 30], [20, 38, 66]],      # white, grey, dark navy
            [[24, 96, 204], [228, 108, 28], [28, 152, 98]],     # blue, orange, green
        ], dtype=np.uint8)
        lum, sat, chroma = _common.rgb_to_hsv_metrics(arr)
        is_acc = _common.is_accent_pixel(lum, sat, chroma, min_chroma=70.0, min_sat=0.32)
        self.assertFalse(is_acc[0, 0])  # white
        self.assertFalse(is_acc[0, 1])  # dark grey
        self.assertFalse(is_acc[0, 2])  # dark navy text (must NOT be icon!)
        self.assertTrue(is_acc[1, 0])   # blue
        self.assertTrue(is_acc[1, 1])   # orange
        self.assertTrue(is_acc[1, 2])   # green

    def test_rgb_hex_luminance(self):
        self.assertAlmostEqual(_common.rgb_hex_luminance('#FFFFFF'), 255.0, places=1)
        self.assertAlmostEqual(_common.rgb_hex_luminance('#000000'), 0.0, places=1)
        self.assertGreater(_common.rgb_hex_luminance('#F8F8F8'), 180.0)
        self.assertLess(_common.rgb_hex_luminance('#142642'), 100.0)


class TestMeasureRegressions(unittest.TestCase):
    def test_find_accent_blocks_multi_hue_and_dark_neutral(self):
        W, H = 1200, 700
        img = Image.new('RGB', (W, H), (246, 246, 246))
        d = ImageDraw.Draw(img)
        # Orange, emerald, purple, and dark charcoal horizontal bars
        d.rectangle((40, 40, 560, 96), fill=(224, 104, 24))
        d.rectangle((620, 40, 1140, 96), fill=(26, 148, 92))
        d.rectangle((40, 140, 560, 196), fill=(116, 56, 178))
        d.rectangle((40, 580, 1140, 640), fill=(42, 46, 54))
        arr = np.asarray(img)
        blocks = measure.find_accent_blocks(arr, cards=[])
        self.assertEqual(len(blocks), 4, f'Expected 4 accent blocks, got: {blocks}')

    def test_flag_for_review_uses_dynamic_dimensions(self):
        # On a 800x600 image, width 500 is > 0.55 * 800 (440) -> flagged
        need, why = measure.flag_for_review(
            {'x': 10, 'y': 10, 'w': 500, 'h': 30, 'text': 'wide', 'source': 'card'},
            accent_blocks=[], W=800, H=600
        )
        self.assertTrue(need)
        self.assertIn('500x30', why)

        # Same 500px box on a 2000x1000 image is < 0.55 * 2000 (1100) -> NOT flagged
        need2, _ = measure.flag_for_review(
            {'x': 10, 'y': 10, 'w': 500, 'h': 30, 'text': 'wide', 'source': 'card'},
            accent_blocks=[], W=2000, H=1000
        )
        self.assertFalse(need2)

    def test_measure_emits_page_text_blocks_and_relative_source_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            img_path = os.path.join(tmp, 'sample_page.png')
            spec_path = os.path.join(tmp, 'spec.json')
            img = Image.new('RGB', (1000, 600), (242, 245, 250))
            d = ImageDraw.Draw(img)
            # Draw a bold dark header block simulating page title ink
            for x in range(300, 700, 22):
                d.rectangle((x, 40, x + 14, 76), fill=(25, 35, 50))
            img.save(img_path)

            import subprocess
            subprocess.run(
                [sys.executable, os.path.join(SCRIPTS_DIR, 'measure.py'),
                 img_path, '--out', spec_path],
                check=True, capture_output=True
            )
            with open(spec_path, encoding='utf-8') as f:
                spec = json.load(f)

            self.assertEqual(spec['source_image'], 'sample_page.png')
            self.assertNotIn(tmp, spec['source_image'])
            page_blocks = [b for b in spec['text_blocks'] if b['source'] == 'page']
            self.assertGreaterEqual(len(page_blocks), 1)
            self.assertEqual(len(spec['text_rects']), len(spec['text_blocks']))
            self.assertIn('accent_blocks', spec)
            self.assertIn('blue_blocks', spec)


class TestEraseAndCalibrate(unittest.TestCase):
    def test_check_residual_catches_narrow_rect(self):
        img = np.full((200, 400, 3), 255, dtype=np.uint8)
        # Draw high-contrast black bars across x=50..250, y=80..120
        for x in range(50, 250, 12):
            img[80:120, x:x + 6] = 10
        # Spec rect only covers part of the bars horizontally, leaving contrast high
        spec = {'text_rects': [[50, 80, 120, 120]], 'icon_boxes': []}
        # Simulate leaving ink untouched inside half of the rect
        after = img.copy()
        after[80:120, 50:80] = 255
        bad = erase_text.check_residual(img, after, spec)
        self.assertEqual(len(bad), 1)

    def test_erase_protects_orange_icon_core(self):
        img = np.full((120, 200, 3), 255, dtype=np.uint8)
        # Saturated orange icon square at (20, 20, 60, 60)
        img[20:61, 20:61] = (232, 108, 24)
        spec = {'text_rects': [[10, 10, 100, 70]], 'icon_boxes': [[20, 20, 60, 60]]}
        M = erase_text.build_mask(img, spec)
        # Centre of the orange icon must remain unmasked (protected)
        self.assertFalse(M[40, 40])
        # Adjacent white background inside text_rect must be masked
        self.assertTrue(M[40, 80])

    def test_calibrate_rejects_solid_filled_bar(self):
        arr = np.full((100, 500), 20, dtype=np.uint8)  # 100% dark filled block
        blk = {'text': '标题', 'x': 20, 'y': 20, 'w': 400, 'h': 40}
        with self.assertRaises(ValueError):
            calibrate.measure_source(arr, blk, light=False)

    def test_ink_box_handles_long_string_without_clipping(self):
        bold_p, _, _ = _common.find_default_fonts()
        if not bold_p or not os.path.isfile(bold_p):
            self.skipTest('No TTF/TTC font available in this environment')
        short_w, _ = calibrate.ink_box('ABCDEFGH', bold_p, 48)
        long_w, _ = calibrate.ink_box('ABCDEFGH' * 12, bold_p, 48)
        self.assertGreater(long_w, short_w * 8)


class TestBuildAndCheckEditable(unittest.TestCase):
    def test_compute_box_bounds_preserves_right_edge(self):
        bx_r, bw_r = build_pptx.compute_box_bounds(500, 120, 'right')
        self.assertEqual(bx_r + bw_r, 500 + 120)
        self.assertLess(bx_r, 500)

        bx_c, bw_c = build_pptx.compute_box_bounds(500, 120, 'center')
        self.assertEqual(bx_c + bw_c / 2.0, 500 + 60.0)

        bx_l, bw_l = build_pptx.compute_box_bounds(500, 120, 'left')
        self.assertEqual(bx_l, 500)
        self.assertGreater(bw_l, 120)

    def test_check_editable_flags_missing_cjk_slots_and_wild_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 1) Missing a:ea / a:cs on CJK text -> FAIL
            p1 = os.path.join(tmp, 'no_slots.pptx')
            prs = Presentation()
            sl = prs.slides.add_slide(prs.slide_layouts[6])
            tb = sl.shapes.add_textbox(Pt(50), Pt(50), Pt(300), Pt(60))
            r = tb.text_frame.paragraphs[0].add_run()
            r.text = '中文测试标题'
            r.font.name = 'Microsoft YaHei'
            r.font.size = Pt(18)
            prs.save(p1)
            self.assertFalse(check_editable.inspect_pptx(p1))

            # 2) Valid CJK slots + wild font size 62pt -> FAIL
            p2 = os.path.join(tmp, 'wild_size.pptx')
            prs2 = Presentation()
            sl2 = prs2.slides.add_slide(prs2.slide_layouts[6])
            tb2 = sl2.shapes.add_textbox(Pt(50), Pt(50), Pt(300), Pt(100))
            r2 = tb2.text_frame.paragraphs[0].add_run()
            r2.text = '过大字号'
            r2.font.size = Pt(62)
            build_pptx.set_cjk_font_slots(r2, 'Microsoft YaHei')
            prs2.save(p2)
            self.assertFalse(check_editable.inspect_pptx(p2))

            # 3) Valid CJK slots + normal size -> PASS
            p3 = os.path.join(tmp, 'good.pptx')
            prs3 = Presentation()
            sl3 = prs3.slides.add_slide(prs3.slide_layouts[6])
            tb3 = sl3.shapes.add_textbox(Pt(50), Pt(50), Pt(300), Pt(60))
            r3 = tb3.text_frame.paragraphs[0].add_run()
            r3.text = '正常中文标题'
            r3.font.size = Pt(18)
            build_pptx.set_cjk_font_slots(r3, 'Microsoft YaHei')
            prs3.save(p3)
            self.assertTrue(check_editable.inspect_pptx(p3))
            # Verify no duplicate a:ea nodes even if called twice
            build_pptx.set_cjk_font_slots(r3, 'Microsoft YaHei')
            rPr = r3._r.get_or_add_rPr()
            self.assertEqual(len(rPr.findall(qn('a:ea'))), 1)
            self.assertEqual(len(rPr.findall(qn('a:cs'))), 1)


if __name__ == '__main__':
    unittest.main()
