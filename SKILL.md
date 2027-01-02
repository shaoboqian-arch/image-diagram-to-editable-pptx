---
name: image-diagram-to-editable-pptx
description: 把流程图、架构图、信息图的截图重建成「文字可编辑、图形像素级保真」的原生 PowerPoint（.pptx）。当用户说「把这张图做成 PPT」「图里的字要能改」「照着这张图还原成可编辑的」时使用。核心是「HSV 多色通用测量 + 去字干净底图 + 原生文本框」两层结构，而非用 PPT 图形重画。
---

# 图片 → 可编辑 PPTX（文字可改，图形不丢）

## 铁律

1. **不要用 PPT 图形重画。** 用两层结构：**底层** = 去字干净背景 PNG（铺满整页），**上层** = 原生 PowerPoint 文本框（可双击改字改色），图形与原图像素级一致。
2. **文字必须是原生文本框。** 交付前须通过 `check_editable.py`（`has_text_frame`、字号 8–42 pt、含中文 run 写全 `a:latin` / `a:ea` / `a:cs` 三字体槽）。
3. **字体按本机最接近字体并主动告知。** 逐块标定字号，目标墨宽误差 `<= 3%`。

> 算法与渲染细节（HSV 多色检测、EMU/pt 换算、防换行余量、三字体槽、横向插值、成本基准与已知边界）详见 [references/technical-details.md](./references/technical-details.md)。

## 环境与依赖

- Python 3.10+，`pip install -r requirements.txt`（`pillow` `numpy` `scipy` `python-pptx`）
- 渲染核验：LibreOffice（`soffice` / `libreoffice`，可用 `--soffice` 或 `SOFFICE_PATH` 指定）
- 字体探测：`DIAGRAM_FONT_BOLD` / `DIAGRAM_FONT_REG` → Windows 微软雅黑 → macOS（`STHeiti` / `PingFang SC`）→ Linux（`Noto Sans CJK SC` / `WenQuanYi Zen Hei` / `DejaVu Sans`）

## 六步流程

```bash
S="<skill-dir>/scripts"

# 1) 测量：HSV 定位卡片 / 彩色或深色横条 / 图标 / 页面文字
python "$S/measure.py" 原图.png --out spec.json

# 2) 去字：逐行横向插值生成干净背景 + 残字对比度自检
python "$S/erase_text.py" 原图.png --spec spec.json --out bg_clean.png --mask-out mask.png --strict

# 3) 填字 + 逐块标定：将 [L*] / [B] / [P*] 替换为真实文字并清空 review_queue 后运行
python "$S/calibrate.py" 原图.png --spec spec.json --strict

# 4) 生成 PPTX：底图 + 原生文本框 + 三字体槽 + 字号闸门
python "$S/build_pptx.py" --spec spec.json --bg bg_clean.png --out "图名.pptx" --strict

# 5) 可编辑性校验：读盘核验文本框、字号区间、字体统一与中文三槽
python "$S/check_editable.py" "图名.pptx"

# 6) 渲染核验：LibreOffice 渲染回图 + 像素差异叠加图 + 逐块偏差表
python "$S/verify.py" --pptx "图名.pptx" --src 原图.png --spec spec.json --diff-out diff_overlay.png --strict
```

> **必须人工 / 多模态介入**：第 1 步后，将 `spec.json` 中的 `[L*]` / `[B]` / `[P*]` 占位符替换为真实文字并逐项核对 `review_queue`（脚本不识字，不可跳过）。

## 三道自动闸门

| 闸门 | 脚本 | 拦什么 |
|---|---|---|
| ① **评审队列** | `measure.py` → `spec.review_queue` | 彩色/深色条白字、整条矩形、疑似徽章圆、占比异常框 |
| ② **残字自检** | `erase_text.py` → `check_residual()` | 擦除前后亮度 std 未降 >70% 且残余 std >12（`--strict` 返回退出码 1） |
| ③ **字号与三槽** | `calibrate.py` / `build_pptx.py` / `check_editable.py` | 覆盖率 >90%、`HIT-SEARCH-CAP`、`WIDTH-OFF` (>3%)、字号越 8–42 pt、缺 `a:ea`/`a:cs` |

## 验收标准

- `erase_text.py --strict`：`residual check: clean`（退出码 `0`）
- `calibrate.py --strict` / `build_pptx.py --strict`：无 `WIDTH-OFF`、`HIT-SEARCH-CAP`、跳过项或越界字号（退出码 `0`）
- `check_editable.py`：`PASS`（原生文本框、字体统一、中文三槽齐全）
- `verify.py --strict`：`|dx|, |dy| <= 3px` 且 `|dw| <= 3%`（中西文混排豁免上限 `6%`），目视确认 `bg_clean.png` 无残影

## MCP Server 接入（v1.1.0）

内置纯标准库 stdio MCP Server（`scripts/mcp_server.py`，兼容 NDJSON 与 LSP `Content-Length` 双帧）：

| 工具名 | 作用 |
|:---|:---|
| `diagram_doctor` | 只读体检：Python、依赖、跨平台字体与 LibreOffice 可用性 |
| `diagram_measure` | 测量截图（支持浅/深色画布与多色节点），返回 `spec_path` 与 `review_queue` |
| `diagram_export_topology` | 导出 `diagram-topology/v1` JSON 与 Mermaid `flowchart` |
| `diagram_build_and_verify` | 运行自愈闭环 Harness（去字/标定/构建/校验/对齐/拓扑） |
| `diagram_check_editable` | 离线校验 PPTX 原生可编辑性、字号范围与中文三槽 |

```json
{
  "mcpServers": {
    "diagram-to-pptx": {
      "command": "python",
      "args": ["<REPO_DIR>/scripts/mcp_server.py"]
    }
  }
}
```

## Harness 自愈与拓扑导出

- **自动诊断重试**（`scripts/harness.py`，`max_retries=3`）：自动修正残字、标定偏差与 LibreOffice 对齐误差。
  ```bash
  python scripts/harness.py diagram.png --spec spec.json --out out.pptx \
    --topology topology.json --mermaid diagram.mmd --diff diff.png --report report.json
  ```
- **结构化拓扑导出**（`scripts/export_topology.py`）：产出 `diagram-topology/v1`（节点、像素验证连线与标注，不编造未检测连线）。
  ```bash
  python scripts/export_topology.py diagram.png --spec spec.json \
    --out topology.json --mermaid-out diagram.mmd
  ```
