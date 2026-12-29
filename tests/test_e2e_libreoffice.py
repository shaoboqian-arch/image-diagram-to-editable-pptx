# -*- coding: utf-8 -*-
"""End-to-end pipeline tests for both blue/white and multi-theme diagrams."""
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, 'scripts')
EXAMPLES_DIR = os.path.join(REPO_ROOT, 'examples')
sys.path.insert(0, SCRIPTS_DIR)
sys.path.insert(0, EXAMPLES_DIR)

import _common
import generate_demo


def _run_py(script_name, args):
    cmd = [sys.executable, os.path.join(SCRIPTS_DIR, script_name)] + list(args)
    res = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    return res


def _has_libreoffice():
    try:
        _common.find_soffice()
        return True
    except FileNotFoundError:
        return False


class TestEndToEndPipeline(unittest.TestCase):
    def _run_full_pipeline(self, variant):
        bold_p, reg_p, _ = _common.find_default_fonts()
        if not bold_p or not reg_p or not os.path.isfile(bold_p):
            self.skipTest('No system TTF/TTC font detected for E2E diagram test')

        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, f'{variant}_source.png')
            truth = os.path.join(tmp, f'{variant}_truth.json')
            spec = os.path.join(tmp, f'{variant}_spec.json')
            bg = os.path.join(tmp, f'{variant}_clean_bg.png')
            pptx = os.path.join(tmp, f'{variant}_editable.pptx')
            diff = os.path.join(tmp, f'{variant}_diff.png')

            if variant == 'demo_blue':
                labels = generate_demo.generate_blue_demo(src, truth)
            else:
                labels = generate_demo.generate_multitheme_demo(src, truth)

            # 1) measure
            r1 = _run_py('measure.py', [src, '--out', spec])
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)

            # 1.5) simulate human/VLM text entry
            matched, total = generate_demo.fill_spec_from_truth(spec, truth)
            self.assertEqual(matched, total, f'{variant}: matched {matched}/{total} labels')
            self.assertEqual(total, len(labels))

            # 2) erase_text --strict
            r2 = _run_py('erase_text.py', [src, '--spec', spec, '--out', bg, '--strict'])
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)

            # 3) calibrate --strict
            r3 = _run_py('calibrate.py', [src, '--spec', spec, '--strict'])
            self.assertEqual(r3.returncode, 0, r3.stdout + r3.stderr)

            # 4) build_pptx --strict
            r4 = _run_py('build_pptx.py', ['--spec', spec, '--bg', bg, '--out', pptx, '--strict'])
            self.assertEqual(r4.returncode, 0, r4.stdout + r4.stderr)

            # 5) check_editable
            r5 = _run_py('check_editable.py', [pptx])
            self.assertEqual(r5.returncode, 0, r5.stdout + r5.stderr)

            # 6) verify --strict (runs when LibreOffice is installed)
            if _has_libreoffice():
                # Default --width omitted intentionally to test auto-width detection
                r6 = _run_py('verify.py', [
                    '--pptx', pptx, '--src', src, '--spec', spec,
                    '--diff-out', diff, '--strict',
                ])
                self.assertEqual(r6.returncode, 0, r6.stdout + r6.stderr)
                self.assertTrue(os.path.isfile(diff))

    def test_e2e_blue_diagram_1600x900(self):
        self._run_full_pipeline('demo_blue')

    def test_e2e_multitheme_diagram_1440x810(self):
        self._run_full_pipeline('demo_multitheme')


if __name__ == '__main__':
    unittest.main()
