<div align="center">

# 流程图截图转可编辑 PPTX（image-diagram-to-editable-pptx）

**将流程图 / 架构图 / 信息图截图重建为「文字可编辑、图形像素级保真」的原生 PPTX**

两层结构 · HSV 多色通用 · 三道自动闸门 · 跨平台探测 · Agent Skill

![Version](https://img.shields.io/badge/version-V1.1.0-19c8b9.svg)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-brightgreen.svg)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)
![License](https://img.shields.io/badge/license-MIT-blue.svg)
[![CI](https://github.com/shaoboqian-arch/image-diagram-to-editable-pptx/actions/workflows/ci.yml/badge.svg)](https://github.com/shaoboqian-arch/image-diagram-to-editable-pptx/actions/workflows/ci.yml)

[下载安装](#下载安装) · [操作说明](#操作说明) · [SKILL.md](SKILL.md)

</div>

---

## 项目简介

`image-diagram-to-editable-pptx` 把流程图、架构图和信息图截图重建为「**文字可编辑、图形像素级保真**」的原生 PowerPoint（`.pptx`）。用 PPT 形状重画流程图时，圆角、连线、箭头、图标、渐变和阴影很容易走样；本工具改用「干净去字底图 + 上层原生文本框」的两层结构，做到图形原样保留、文字双击即改。

它既是一套可直接运行的 **跨平台多色通用 Python 管线**，也是一个即插即用的 **Agent Skill**（兼容 Antigravity / Claude Code / Codex 等）。全部处理在本机离线完成，不上传业务原图，也不在产物中写入本机绝对路径。

![两层结构全链路实测对比](examples/demo_showcase.png)

## 主要功能

### 🧩 两层结构重建（文字可编辑 + 图形保真）

```text
┌──────────────────────────────────────────┐
│  上层：原生 PowerPoint 文本框             │  ← 真文字，可双击改字、改色、改字体
├──────────────────────────────────────────┤
│  下层：去字后的干净背景 PNG               │  ← 图标 / 连线 / 渐变与原图像素一致
└──────────────────────────────────────────┘
```

- 下层保留原图全部图标、连线、箭头、渐变与阴影，上层写入原生可编辑文本框与 CJK 三字体槽（`a:latin` / `a:ea` / `a:cs`）
- 修复右对齐文本框扩框方向（向左扩以锚定右边缘），避免重复写入 `a:ea` / `a:cs` 节点

### 🎨 HSV 多色通用检测与跨平台探测

- **HSV 多色通用检测**：原生支持蓝 / 橙 / 绿 / 红 / 紫 / 青及深灰中性横幅，保护任意颜色图标并防止深海军蓝正文被误吞为图标
- **跨平台自动探测**：自动适配 Windows（微软雅黑）、macOS（STHeiti / PingFang SC）、Linux（Noto Sans CJK SC / WenQuanYi），并自动查找 LibreOffice `soffice`；支持环境变量与 CLI 覆盖
- **动态边界与隐私脱敏**：`measure.py` 使用动态 `W, H` 阈值、排除彩色连接箭头、合并中文标点后同行长句，且 `source_image` 仅记录文件名不泄露本机路径

### 🛡️ 三道自动质量闸门

| 闸门 | 所在脚本 | 拦什么 |
|:---:|:---|:---|
| ① **评审队列** | `measure.py` → `spec.review_queue` | 彩色/深色条上的亮字、覆盖整条的异常矩形、疑似徽章圆、超大框 |
| ② **残字自检** | `erase_text.py` → `check_residual()` | 擦除后亮度对比度未下降 >70% 即报残字（`--strict` 返回退出码 1） |
| ③ **字号与三槽** | `calibrate.py` / `build_pptx.py` / `check_editable.py` | 色块覆盖率 >90%、搜索封顶、墨宽偏差 >3%、字号越界（8–42 pt）、中文缺失 `a:ea`/`a:cs` 槽 |

- `calibrate.py` 基于 `font.getbbox()` 动态画布（超长横幅不截断），亮色极性按色值亮度自动判定，触及搜索上限显式报 `HIT-SEARCH-CAP`
- `verify.py` 默认取原图实际宽度、`TemporaryDirectory()` 自动清理临时文件，支持中西文混排自动间距识别与 `--strict` 退出码

### 🤖 标准 MCP Server、Harness 自愈与拓扑导出（`v1.1.0`）

- **标准 stdio MCP Server**（`scripts/mcp_server.py`）：纯标准库 JSON-RPC 2.0（兼容 NDJSON / `Content-Length` 双帧），暴露 `diagram_doctor`、`diagram_measure`、`diagram_export_topology`、`diagram_build_and_verify`、`diagram_check_editable` 5 个工具，让主流 Agent 即插即用
- **Agent Harness 自愈闭环**（`scripts/harness.py`）：串联去字、标定、构建、可编辑性与 LibreOffice 渲染核验，针对残字、字号越界与渲染偏移自动执行有界（`max_retries=3`）诊断重试
- **结构化拓扑中间层**（`scripts/export_topology.py`）：同步产出 `diagram-topology/v1` 节点/连线 JSON 与 Mermaid `flowchart`，不编造未检测到的连线
- **深色背景与多风格布局感知**：自动探测画布亮暗极性，原生兼容深色主题、密集九宫格、中英混排与六色高饱和节点（`light_in_block` 自动内缩圆角防止白底角点误检）
- 仓库内置完整 `SKILL.md`（含 MCP 配置、踩坑清单与验收口径），可直接作为 Agent Skill 挂载到主流编码 Agent

## 技术栈

| 层级 | 技术选型 |
|:---:|:---|
| 核心语言与管线 | Python 3.10+（6 步确定性 CLI 流水线） |
| 图像与 PPT 生成 | Pillow · NumPy · python-pptx（详见 `requirements.txt`） |
| 渲染核验 | LibreOffice Impress（无头回图）+ 系统 CJK 字体探测 |
| 测试与门禁 | `unittest` 单元/端到端测试 + GitHub Actions 双平台 CI（Ubuntu + Windows） |

## 下载安装

当前版本是 **V1.1.0**。前往 [Releases](https://github.com/shaoboqian-arch/image-diagram-to-editable-pptx/releases) 下载，或直接通过 Git 克隆使用：

| 分发形式 | 说明 |
|:---|:---|
| `image-diagram-to-editable-pptx-v1.1.0.zip` | 预打包 Skill 压缩包，解压至 Agent 技能目录即用 |
| Git 克隆源码 | `git clone https://github.com/shaoboqian-arch/image-diagram-to-editable-pptx.git` |

**系统要求**：Windows / macOS / Linux + Python 3.10+。第 6 步渲染核验需要安装 **LibreOffice**（前 5 步纯 Python 即可运行）：
- **Windows**：安装 LibreOffice（默认探测 `C:\Program Files\LibreOffice\program\soffice.exe`）
- **macOS**：`brew install --cask libreoffice`
- **Ubuntu / Debian**：`sudo apt-get install -y libreoffice-impress fonts-noto-cjk`

## 操作说明

### 基本使用

1. 安装 Python 依赖：`pip install -r requirements.txt`
2. 依次运行测量（`measure.py`）与去字自检（`erase_text.py`）生成 `spec.json` 与干净底图 `bg_clean.png`
3. 在 `spec.json` 中将占位符替换为真实文字并清空 `review_queue`
4. 依次运行标定（`calibrate.py`）、构建（`build_pptx.py`）、可编辑性校验（`check_editable.py`）与渲染核验（`verify.py`）

### 命令行（六步流水线）

```bash
S="scripts"

# 1) 测量：定位卡片 / 任意色横条 / 图标 / 页面文字，生成 spec.json
python "$S/measure.py" diagram.png --out spec.json

# 2) 去字：逐行横向插值擦除文字 + 残字自检
python "$S/erase_text.py" diagram.png --spec spec.json --out bg_clean.png --mask-out mask.png --strict

# 3) 填字并标定字号：先在 spec.json 中将 [L*]/[B]/[P*] 改为真实文字并清空 review_queue
python "$S/calibrate.py" diagram.png --spec spec.json --strict

# 4) 生成 PPTX：底图 + 原生文本框 + 三字体槽 + 字号闸门
python "$S/build_pptx.py" --spec spec.json --bg bg_clean.png --out diagram.pptx --strict

# 5) 可编辑性校验：验证原生文本框、字体统一、字号范围、中文三槽
python "$S/check_editable.py" diagram.pptx

# 6) 渲染核验：LibreOffice 无头渲染回图 + 差异叠加图 + 逐块偏差表
python "$S/verify.py" --pptx diagram.pptx --src diagram.png --spec spec.json --diff-out diff.png --strict
```

> **关于第 3 步填字**：脚本专注确定性几何测量、去字与标定，不内置 OCR。请人工或借助多模态 AI（Agent 读取原图）将 `spec.json` 中的占位符替换为真实文本。

### 作为 Agent Skill 使用

```bash
# 示例（按你使用的 Agent 工具调整目录）：
# Antigravity / 通用 .agents:  ~/.agents/skills/image-diagram-to-editable-pptx
# Claude Code:                 ~/.claude/skills/image-diagram-to-editable-pptx
# Codex:                       ~/.codex/skills/image-diagram-to-editable-pptx
# 其他兼容 Agent:              <your-agent-skills-dir>/image-diagram-to-editable-pptx
git clone https://github.com/shaoboqian-arch/image-diagram-to-editable-pptx.git
```

### 实测效果与演示文件

仓库 `examples/` 内附完全合成的演示图与真实跑通产物（零真实业务/私有数据）：

| 文件 | 说明 |
|:---|:---|
| `examples/generate_demo.py` | 合成蓝白（1600×900）与橙/绿/紫多主题（1440×810）测试图 |
| `examples/demo_blue_source.png` | 合成蓝白架构图原图 |
| `examples/demo_blue_clean_bg.png` | 去字后干净底图（`residual check: clean`） |
| `examples/demo_blue_editable.pptx` | 最终可编辑 PPTX（13 个原生文本框 / 189 字，`PASS`） |
| `examples/demo_blue_diff.png` | LibreOffice 渲染回图差异叠加图 |
| `examples/demo_showcase.png` | 2×2 全链路对比展示图 |

### 多风格黄金评测集实测（`v1.1.0`）

运行 `python examples/golden_benchmark.py`（全部 6 套程序合成图，0 真实业务数据 / 0 本机路径），实测汇总 **6 / 6 通过**：

| 场景 | 主题 | 标签召回 | 残字 / 可编辑 / 对齐 | Page Ink IoU | 拓扑（节点 / 连线） | 自愈 |
|:---|:---:|:---:|:---:|---:|:---:|:---:|
| `dark_arch` | 深色 | 11/11 (100%) | Clean / PASS / 0 bad | 0.9184 | 6 / 2 | 2 轮自愈 |
| `dense_workflow` | 浅色 | 19/19 (100%) | Clean / PASS / 0 bad | 0.4314 | 9 / 12 | 1 轮直过 |
| `cjk_latin_mix` | 浅色 | 9/9 (100%) | Clean / PASS / 0 bad | 0.8493 | 2 / 0 | 2 轮自愈 |
| `multicolor` | 浅色 | 8/8 (100%) | Clean / PASS / 0 bad | 0.9683 | 7 / 7 | 1 轮直过 |
| `demo_blue` | 浅色 | 13/13 (100%) | Clean / PASS / 0 bad | 0.8965 | 7 / 2 | 1 轮直过 |
| `demo_multitheme` | 浅色 | 11/11 (100%) | Clean / PASS / 0 bad | 0.8976 | 7 / 0 | 1 轮直过 |

## 使用边界

- **照片/复杂纹理背景**：不适用（缺乏可插值还原的纯色/平滑渐变底）。
- **两层结构上限**：底图图形不可直接拖拽改色；如需“能挪卡片/改结构”，请参考 `SKILL.md` 中的「结构层模式」。
- **字体替换**：若原图使用本机未安装的窄体字，可在 PPT 内通过「开始 → 替换字体」一键替换，坐标与字号无需重算。
- **中西文自动间距**：PowerPoint / WPS / LibreOffice 会在中西文之间自动插入约 1/8 em 空隙，`verify.py` 已在 ≤6% 范围内自动豁免。
- **隐私与离线边界**：全部步骤本地执行，不上传图片；`source_image` 仅记录文件名，公开仓严禁提交真实业务原图或含本机用户名的路径。

## 开发指南

### 环境准备

- Python 3.10+
- `pip install -r requirements.txt`
- 可选：LibreOffice Impress + 中文字体（用于完整端到端渲染核验）

### 本地构建与验证

```bash
git clone https://github.com/shaoboqian-arch/image-diagram-to-editable-pptx.git
cd image-diagram-to-editable-pptx
python -m unittest discover -s tests -v
```

测试套件包含 `tests/test_pipeline_unit.py`（HSV 多色、动态阈值、图标保护、残字检出、右对齐扩框与 CJK 三槽等）和 `tests/test_e2e_libreoffice.py`（双主题完整 6 步端到端测试）。GitHub Actions CI 在 Ubuntu 与 Windows 双平台自动运行隐私与编码卫生门禁、`py_compile` 及全量测试。

## 项目结构

```text
image-diagram-to-editable-pptx/
├── SKILL.md                       # Agent Skill 主文档（含完整踩坑与验收口径）
├── README.md                      # 项目说明（本文件）
├── LICENSE                        # MIT License
├── requirements.txt               # Python 依赖
├── scripts/
│   ├── _common.py                 # 通用 HSV 指标 + 画布极性 + 跨平台探测
│   ├── measure.py                 # ① 测量与评审队列（支持深色/密集/多色）
│   ├── erase_text.py              # ② 横向插值去字与残字自检
│   ├── calibrate.py               # ③ 逐块像素标定
│   ├── build_pptx.py              # ④ 生成 PPTX 与字号闸门
│   ├── check_editable.py          # ⑤ 原生可编辑性与 CJK 三槽校验
│   ├── verify.py                  # ⑥ LibreOffice 渲染核验与差异叠加图
│   ├── export_topology.py         # 结构化拓扑中间层导出（JSON + Mermaid）
│   ├── harness.py                 # 自愈诊断重试闭环 Harness
│   └── mcp_server.py              # 标准 stdio JSON-RPC 2.0 MCP Server
├── examples/                      # 合成演示生成器、多风格黄金评测集与实测产物
├── tests/                         # 单元 + E2E + 自愈 + MCP 集成测试
└── .github/workflows/ci.yml       # Ubuntu + Windows 双平台 CI 与卫生门禁
```

## 许可证

本项目采用 [MIT 许可证](LICENSE) 开源。
