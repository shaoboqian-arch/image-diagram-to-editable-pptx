# -*- coding: utf-8 -*-
"""
Standard stdio JSON-RPC 2.0 MCP Server for image-diagram-to-editable-pptx.

Supports both NDJSON and LSP Content-Length framing.
stdout is strictly reserved for JSON-RPC protocol messages; all internal engine
prints are captured via redirect_stdout.
"""
import argparse
import contextlib
import io
import json
import os
import sys
import tempfile

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import check_editable
import export_topology
import harness
import measure
from _common import VERSION, find_default_fonts, find_soffice

PROTOCOL_VERSION = '2024-11-05'
SUPPORTED_PROTOCOLS = ('2025-03-26', '2024-11-05')
SERVER_INFO = {'name': 'diagram-to-pptx-mcp', 'version': VERSION}

TOOLS = [
    {
        'name': 'diagram_doctor',
        'description': '只读环境体检：检测 Python、依赖包、跨平台中文字体与 LibreOffice 可用性。',
        'inputSchema': {
            'type': 'object',
            'properties': {},
            'additionalProperties': False,
        },
    },
    {
        'name': 'diagram_measure',
        'description': '测量流程图截图（支持浅色/深色画布与多色节点），输出结构化 spec.json 与 review_queue。',
        'inputSchema': {
            'type': 'object',
            'required': ['image_path'],
            'properties': {
                'image_path': {'type': 'string'},
                'out_spec_path': {'type': 'string'},
                'font': {'type': 'string'},
            },
            'additionalProperties': False,
        },
    },
    {
        'name': 'diagram_export_topology',
        'description': '导出 diagram-topology/v1 结构化节点/连线拓扑 JSON 与 Mermaid flowchart。',
        'inputSchema': {
            'type': 'object',
            'required': ['image_path', 'spec_path'],
            'properties': {
                'image_path': {'type': 'string'},
                'spec_path': {'type': 'string'},
                'out_json_path': {'type': 'string'},
                'out_mermaid_path': {'type': 'string'},
            },
            'additionalProperties': False,
        },
    },
    {
        'name': 'diagram_build_and_verify',
        'description': '运行自愈闭环 Harness（去字/标定/生成 PPTX/可编辑校验/渲染对齐/拓扑导出）。',
        'inputSchema': {
            'type': 'object',
            'required': ['image_path', 'out_pptx_path'],
            'properties': {
                'image_path': {'type': 'string'},
                'spec_path': {'type': 'string'},
                'text_overrides': {'type': 'object'},
                'out_pptx_path': {'type': 'string'},
                'out_bg_path': {'type': 'string'},
                'out_topology_path': {'type': 'string'},
                'out_mermaid_path': {'type': 'string'},
                'out_diff_path': {'type': 'string'},
                'font': {'type': 'string'},
                'max_retries': {'type': 'integer', 'minimum': 0, 'maximum': 6, 'default': 3},
                'skip_verify': {'type': 'boolean', 'default': False},
            },
            'additionalProperties': False,
        },
    },
    {
        'name': 'diagram_check_editable',
        'description': '离线检查生成的 PPTX 是否为原生可编辑文本框、字号合法且中文三字体槽齐全。',
        'inputSchema': {
            'type': 'object',
            'required': ['pptx_path'],
            'properties': {
                'pptx_path': {'type': 'string'},
                'min_pt': {'type': 'number', 'default': 8.0},
                'max_pt': {'type': 'number', 'default': 42.0},
                'allow_mixed_fonts': {'type': 'boolean', 'default': False},
            },
            'additionalProperties': False,
        },
    },
]


def _tool_result(payload, is_error=False):
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2)
    return {'content': [{'type': 'text', 'text': text}], 'isError': bool(is_error)}


def _pkg_version(name):
    try:
        mod = __import__(name)
        return getattr(mod, '__version__', 'installed')
    except Exception:
        return None


def _doctor_report():
    bold_p, reg_p, family = find_default_fonts()
    try:
        soffice = find_soffice()
        lo_ok = True
        lo_name = os.path.basename(soffice)
    except FileNotFoundError:
        lo_ok = False
        lo_name = None
    deps = {
        'pillow': _pkg_version('PIL'),
        'numpy': _pkg_version('numpy'),
        'scipy': _pkg_version('scipy'),
        'python-pptx': _pkg_version('pptx'),
    }
    return {
        'ok': all(v is not None for v in deps.values()) and bool(bold_p and os.path.isfile(bold_p)),
        'server': SERVER_INFO,
        'python': sys.version.split()[0],
        'dependencies': deps,
        'font': {
            'ready': bool(bold_p and reg_p and os.path.isfile(bold_p) and os.path.isfile(reg_p)),
            'family': family,
        },
        'libreoffice': {'ready': lo_ok, 'executable': lo_name},
        'tools': [t['name'] for t in TOOLS],
    }


def handle_tool_call(name, args):
    args = args or {}
    if name == 'diagram_doctor':
        return _tool_result(_doctor_report())

    if name == 'diagram_measure':
        img = args.get('image_path')
        if not isinstance(img, str) or not os.path.isfile(img):
            return _tool_result({'error': 'invalid_image_path', 'message': 'image_path must exist'}, is_error=True)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            spec, counts = measure.measure_image(img, font_override=args.get('font'))
        out_spec = args.get('out_spec_path')
        if not out_spec:
            fd, out_spec = tempfile.mkstemp(prefix='diagram_spec_', suffix='.json')
            os.close(fd)
        os.makedirs(os.path.dirname(os.path.abspath(out_spec)), exist_ok=True)
        with open(out_spec, 'w', encoding='utf-8') as f:
            json.dump(spec, f, ensure_ascii=False, indent=2)
        return _tool_result({
            'ok': True,
            'theme': spec['theme'],
            'canvas_bg': spec['canvas_bg'],
            'size': spec['size'],
            'spec_path': out_spec,
            'cards_count': counts['cards'],
            'accent_blocks_count': counts['accent_blocks'],
            'icons_count': counts['icons'],
            'text_blocks_count': len(spec['text_blocks']),
            'review_queue': spec['review_queue'],
        })

    if name == 'diagram_export_topology':
        img = args.get('image_path')
        spec_p = args.get('spec_path')
        if not isinstance(img, str) or not os.path.isfile(img):
            return _tool_result({'error': 'invalid_image_path'}, is_error=True)
        if not isinstance(spec_p, str) or not os.path.isfile(spec_p):
            return _tool_result({'error': 'invalid_spec_path'}, is_error=True)
        with open(spec_p, encoding='utf-8') as f:
            spec = json.load(f)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            topo = export_topology.extract_topology(img, spec)
        mmd = export_topology.topology_to_mermaid(topo)
        out_json = args.get('out_json_path')
        if out_json:
            os.makedirs(os.path.dirname(os.path.abspath(out_json)), exist_ok=True)
            with open(out_json, 'w', encoding='utf-8') as f:
                json.dump(topo, f, ensure_ascii=False, indent=2)
        out_mmd = args.get('out_mermaid_path')
        if out_mmd:
            os.makedirs(os.path.dirname(os.path.abspath(out_mmd)), exist_ok=True)
            with open(out_mmd, 'w', encoding='utf-8') as f:
                f.write(mmd)
        return _tool_result({'ok': True, 'topology': topo, 'mermaid': mmd})

    if name == 'diagram_build_and_verify':
        img = args.get('image_path')
        out_pptx = args.get('out_pptx_path')
        if not isinstance(img, str) or not os.path.isfile(img):
            return _tool_result({'error': 'invalid_image_path'}, is_error=True)
        if not isinstance(out_pptx, str) or not out_pptx.strip():
            return _tool_result({'error': 'invalid_out_pptx_path'}, is_error=True)
        max_retries = int(args.get('max_retries', 3))
        if max_retries < 0 or max_retries > 6:
            return _tool_result({'error': 'invalid_max_retries'}, is_error=True)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rep = harness.run_harness(
                img,
                out_pptx,
                spec_path=args.get('spec_path'),
                out_bg=args.get('out_bg_path'),
                out_topology=args.get('out_topology_path'),
                out_mermaid=args.get('out_mermaid_path'),
                out_diff=args.get('out_diff_path'),
                text_overrides=args.get('text_overrides'),
                font_override=args.get('font'),
                max_retries=max_retries,
                skip_verify=bool(args.get('skip_verify', False)),
            )
        summary = {k: v for k, v in rep.items() if k != 'topology'}
        return _tool_result(summary, is_error=(not rep['ok']))

    if name == 'diagram_check_editable':
        pptx_p = args.get('pptx_path')
        if not isinstance(pptx_p, str) or not os.path.isfile(pptx_p):
            return _tool_result({'error': 'invalid_pptx_path'}, is_error=True)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = check_editable.inspect_pptx(
                pptx_p,
                size_lo_pt=float(args.get('min_pt', 8.0)),
                size_hi_pt=float(args.get('max_pt', 42.0)),
                allow_mixed_fonts=bool(args.get('allow_mixed_fonts', False)),
            )
        return _tool_result({'ok': bool(ok), 'report': buf.getvalue().strip()})

    return _tool_result({'error': 'unknown_tool', 'name': name}, is_error=True)


def _read_message(stream):
    while True:
        line = stream.readline()
        if not line:
            return None, 'ndjson'
        if line in (b'\r\n', b'\n'):
            continue
        if line.lower().startswith(b'content-length:'):
            length = int(line.split(b':', 1)[1].strip())
            while True:
                hdr = stream.readline()
                if not hdr or hdr in (b'\r\n', b'\n'):
                    break
            body = stream.read(length)
            if not body:
                return None, 'lsp'
            return json.loads(body.decode('utf-8')), 'lsp'
        return json.loads(line.decode('utf-8')), 'ndjson'


def _write_message(stream, payload, mode):
    raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    if mode == 'lsp':
        header = f'Content-Length: {len(raw)}\r\n\r\n'.encode('ascii')
        stream.write(header + raw)
    else:
        stream.write(raw + b'\n')
    stream.flush()


def dispatch_rpc(msg):
    method = msg.get('method')
    msg_id = msg.get('id')
    params = msg.get('params') or {}
    if msg_id is None:
        return None
    if method == 'initialize':
        req_ver = str(params.get('protocolVersion') or PROTOCOL_VERSION)
        ver = req_ver if req_ver in SUPPORTED_PROTOCOLS else PROTOCOL_VERSION
        return {
            'jsonrpc': '2.0',
            'id': msg_id,
            'result': {
                'protocolVersion': ver,
                'capabilities': {'tools': {'listChanged': False}},
                'serverInfo': SERVER_INFO,
            },
        }
    if method == 'ping':
        return {'jsonrpc': '2.0', 'id': msg_id, 'result': {}}
    if method == 'tools/list':
        return {'jsonrpc': '2.0', 'id': msg_id, 'result': {'tools': TOOLS}}
    if method == 'tools/call':
        tname = str(params.get('name') or '')
        targs = params.get('arguments') or {}
        if not isinstance(targs, dict):
            return {
                'jsonrpc': '2.0',
                'id': msg_id,
                'error': {'code': -32602, 'message': 'arguments must be object'},
            }
        return {'jsonrpc': '2.0', 'id': msg_id, 'result': handle_tool_call(tname, targs)}
    return {
        'jsonrpc': '2.0',
        'id': msg_id,
        'error': {'code': -32601, 'message': f'Method not found: {method}'},
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--self-test', action='store_true')
    args, _ = ap.parse_known_args(argv)
    if args.self_test:
        print(json.dumps(_doctor_report(), ensure_ascii=False))
        return 0

    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    while True:
        try:
            msg, mode = _read_message(stdin)
        except Exception as exc:
            _write_message(
                stdout,
                {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': str(exc)}},
                'ndjson',
            )
            continue
        if msg is None:
            break
        try:
            resp = dispatch_rpc(msg)
        except Exception as exc:
            resp = {
                'jsonrpc': '2.0',
                'id': msg.get('id'),
                'error': {'code': -32603, 'message': str(exc)},
            }
        if resp is not None:
            _write_message(stdout, resp, mode)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
