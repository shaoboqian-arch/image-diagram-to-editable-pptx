# -*- coding: utf-8 -*-
"""Integration tests for v1.1.0 golden suite, self-healing harness, and stdio MCP."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, 'scripts')
EXAMPLES_DIR = os.path.join(REPO_ROOT, 'examples')
for p in (SCRIPTS_DIR, EXAMPLES_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import _common
import erase_text
import generate_demo
import golden_benchmark
import harness
import measure


def _has_libreoffice():
    try:
        _common.find_soffice()
        return True
    except FileNotFoundError:
        return False


class DiagramMcpClient:
    def __init__(self, framing='ndjson'):
        self.framing = framing
        self._id = 0
        self.proc = subprocess.Popen(
            [sys.executable, os.path.join(SCRIPTS_DIR, 'mcp_server.py')],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=REPO_ROOT,
        )

    def call(self, method, params=None):
        self._id += 1
        msg = {'jsonrpc': '2.0', 'id': self._id, 'method': method, 'params': params or {}}
        raw = json.dumps(msg, ensure_ascii=False).encode('utf-8')
        assert self.proc.stdin and self.proc.stdout
        if self.framing == 'lsp':
            header = f'Content-Length: {len(raw)}\r\n\r\n'.encode('ascii')
            self.proc.stdin.write(header + raw)
        else:
            self.proc.stdin.write(raw + b'\n')
        self.proc.stdin.flush()

        if self.framing == 'lsp':
            length = None
            while True:
                line = self.proc.stdout.readline()
                if not line:
                    err = self.proc.stderr.read().decode('utf-8', errors='replace') if self.proc.stderr else ''
                    raise RuntimeError(f'MCP EOF; stderr={err[:400]}')
                if line in (b'\r\n', b'\n'):
                    break
                if line.lower().startswith(b'content-length:'):
                    length = int(line.split(b':', 1)[1].strip())
            body = self.proc.stdout.read(length)
            return json.loads(body.decode('utf-8'))

        line = self.proc.stdout.readline()
        if not line:
            err = self.proc.stderr.read().decode('utf-8', errors='replace') if self.proc.stderr else ''
            raise RuntimeError(f'MCP EOF; stderr={err[:400]}')
        return json.loads(line.decode('utf-8'))

    def close(self):
        try:
            if self.proc.stdin and not self.proc.stdin.closed:
                self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=2)
        finally:
            for stream in (self.proc.stdout, self.proc.stderr):
                if stream and not stream.closed:
                    try:
                        stream.close()
                    except Exception:
                        pass


class TestGoldenBenchmarkSuite(unittest.TestCase):
    def test_four_new_multistyle_golden_scenarios(self):
        bold_p, reg_p, _ = _common.find_default_fonts()
        if not bold_p or not reg_p or not os.path.isfile(bold_p):
            self.skipTest('No TTF/TTC font available')
        lo = _has_libreoffice()
        summary = golden_benchmark.run_golden_suite(include_legacy=False, with_libreoffice=lo)
        self.assertEqual(summary['scenarios'], 4)
        self.assertEqual(summary['passed'], 4, msg=json.dumps(summary, ensure_ascii=False, indent=2))
        self.assertEqual(summary['residual_clean'], 4)
        self.assertEqual(summary['editable_pass'], 4)
        if lo:
            self.assertEqual(summary['verify_pass'], 4)
        for r in summary['results']:
            self.assertEqual(r['label_recall'], 1.0, msg=r)
            self.assertGreater(r['gates']['topology_nodes'], 0, msg=r)
            if r['expect_edges']:
                self.assertGreaterEqual(r['gates']['topology_edges'], 1, msg=r)
            if lo:
                self.assertGreaterEqual(r['gates']['page_ink_iou'], 0.40, msg=r)
                self.assertEqual(r['gates']['verify_bad_blocks'], 0, msg=r)


class TestSelfHealingHarness(unittest.TestCase):
    def test_heals_residual_text_from_narrow_rect(self):
        bold_p, reg_p, _ = _common.find_default_fonts()
        if not bold_p or not reg_p or not os.path.isfile(bold_p):
            self.skipTest('No TTF/TTC font available')
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, 'blue.png')
            truth = os.path.join(tmp, 'blue_truth.json')
            spec_p = os.path.join(tmp, 'blue_spec.json')
            out_pptx = os.path.join(tmp, 'blue.pptx')
            generate_demo.generate_blue_demo(src, truth)
            spec, _ = measure.measure_image(src)
            with open(spec_p, 'w', encoding='utf-8') as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)
            generate_demo.fill_spec_from_truth(spec_p, truth)
            with open(spec_p, encoding='utf-8') as f:
                spec = json.load(f)

            # Inject fault: shrink the card text_rect inward so unmasked strokes remain
            from PIL import Image
            import numpy as np
            arr = np.asarray(Image.open(src).convert('RGB'))
            card_idx = next(i for i, b in enumerate(spec['text_blocks']) if b['source'] == 'card')
            r = spec['text_rects'][card_idx]
            spec['text_rects'][card_idx] = [r[0] + 10, r[1] + 6, r[2] - 10, r[3] - 6]
            # Confirm fault actually triggers residual check before harness
            m0 = erase_text.build_mask(arr, spec)
            bad0 = erase_text.check_residual(arr, erase_text.fill(m0, arr), spec)
            self.assertTrue(len(bad0) >= 1, 'Fault injection should leave residual text')

            rep = harness.run_harness(
                src, out_pptx, spec=spec, skip_verify=True, max_retries=3
            )
            self.assertTrue(rep['ok'], msg=rep)
            self.assertTrue(rep['healed'], msg=rep)
            self.assertTrue(rep['gates']['residual_clean'])
            self.assertTrue(any(d['code'] == 'RESIDUAL_TEXT' for d in rep['diagnostics']))

    def test_heals_alignment_shift_via_verify_loop(self):
        if not _has_libreoffice():
            self.skipTest('LibreOffice not installed')
        bold_p, reg_p, _ = _common.find_default_fonts()
        if not bold_p or not reg_p or not os.path.isfile(bold_p):
            self.skipTest('No TTF/TTC font available')
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, 'blue.png')
            truth = os.path.join(tmp, 'blue_truth.json')
            spec_p = os.path.join(tmp, 'blue_spec.json')
            out_pptx = os.path.join(tmp, 'blue.pptx')
            generate_demo.generate_blue_demo(src, truth)
            spec, _ = measure.measure_image(src)
            with open(spec_p, 'w', encoding='utf-8') as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)
            generate_demo.fill_spec_from_truth(spec_p, truth)
            with open(spec_p, encoding='utf-8') as f:
                spec = json.load(f)

            # Inject fault: shift a card title block right by 10px
            card_idx = next(i for i, b in enumerate(spec['text_blocks']) if b['source'] == 'card')
            spec['text_blocks'][card_idx]['x'] += 10
            # Keep text_rect covering the real glyphs so Stage A stays clean
            rep = harness.run_harness(
                src, out_pptx, spec=spec, skip_verify=False, max_retries=3
            )
            self.assertTrue(rep['ok'], msg=rep)
            self.assertTrue(rep['healed'], msg=rep)
            self.assertEqual(rep['gates']['verify_bad_blocks'], 0)
            self.assertTrue(any(d['code'] == 'VERIFY_ALIGN' for d in rep['diagnostics']))


class TestDiagramMcpServer(unittest.TestCase):
    def test_mcp_ndjson_end_to_end(self):
        client = DiagramMcpClient(framing='ndjson')
        self.addCleanup(client.close)
        init = client.call('initialize', {'protocolVersion': '2024-11-05'})
        self.assertEqual(init['result']['serverInfo']['name'], 'diagram-to-pptx-mcp')
        tools = client.call('tools/list')
        names = {t['name'] for t in tools['result']['tools']}
        self.assertEqual(names, {
            'diagram_doctor',
            'diagram_measure',
            'diagram_export_topology',
            'diagram_build_and_verify',
            'diagram_check_editable',
        })

        doc = json.loads(client.call('tools/call', {'name': 'diagram_doctor', 'arguments': {}})['result']['content'][0]['text'])
        self.assertTrue(doc['ok'], msg=doc)

        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, 'dark.png')
            truth = os.path.join(tmp, 'dark_truth.json')
            spec_p = os.path.join(tmp, 'dark_spec.json')
            topo_p = os.path.join(tmp, 'dark_topo.json')
            mmd_p = os.path.join(tmp, 'dark.mmd')
            pptx_p = os.path.join(tmp, 'dark.pptx')
            golden_benchmark.generate_dark_architecture(src, truth)

            mres = json.loads(client.call('tools/call', {
                'name': 'diagram_measure',
                'arguments': {'image_path': src, 'out_spec_path': spec_p},
            })['result']['content'][0]['text'])
            self.assertTrue(mres['ok'])
            self.assertEqual(mres['theme'], 'dark')

            generate_demo.fill_spec_from_truth(spec_p, truth)
            tres = json.loads(client.call('tools/call', {
                'name': 'diagram_export_topology',
                'arguments': {
                    'image_path': src, 'spec_path': spec_p,
                    'out_json_path': topo_p, 'out_mermaid_path': mmd_p,
                },
            })['result']['content'][0]['text'])
            self.assertEqual(tres['topology']['schema'], 'diagram-topology/v1')
            self.assertIn('flowchart', tres['mermaid'])

            bres = json.loads(client.call('tools/call', {
                'name': 'diagram_build_and_verify',
                'arguments': {
                    'image_path': src, 'spec_path': spec_p,
                    'out_pptx_path': pptx_p, 'skip_verify': True,
                },
            })['result']['content'][0]['text'])
            self.assertTrue(bres['ok'], msg=bres)

            cres = json.loads(client.call('tools/call', {
                'name': 'diagram_check_editable',
                'arguments': {'pptx_path': pptx_p},
            })['result']['content'][0]['text'])
            self.assertTrue(cres['ok'], msg=cres)

            bad = client.call('tools/call', {
                'name': 'diagram_measure',
                'arguments': {'image_path': os.path.join(tmp, 'missing.png')},
            })
            self.assertTrue(bad['result'].get('isError'))

    def test_mcp_lsp_framing_initialize(self):
        client = DiagramMcpClient(framing='lsp')
        self.addCleanup(client.close)
        init = client.call('initialize', {'protocolVersion': '2024-11-05'})
        self.assertEqual(init['result']['serverInfo']['name'], 'diagram-to-pptx-mcp')


if __name__ == '__main__':
    unittest.main()
