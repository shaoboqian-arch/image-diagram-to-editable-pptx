# image-diagram-to-editable-pptx

[![CI](https://github.com/shaoboqian-arch/image-diagram-to-editable-pptx/actions/workflows/ci.yml/badge.svg)](https://github.com/shaoboqian-arch/image-diagram-to-editable-pptx/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](requirements.txt)

将流程图 / 架构图 / 信息图的**截图**重建为「**文字可编辑、图形像素级保真**」的原生 PowerPoint（`.pptx`）。  
既是一套可直接运行的 **跨平台多色通用 Python 管线**，也是一个即插即用的 **Agent Skill**（兼容 Antigravity / Claude Code / Codex 等）。

![两层结构全链路实测对比](examples/demo_showcase.png)

---

## 核心思路：两层结构 + 三道质量闸门

用 PPT 形状重画流程图，圆角、连线、箭头、图标、渐变、阴影必然走样。本工具用**两层结构**替代：

```text
┌──────────────────────────────────────────┐
│  上层：原生 PowerPoint 文本框             │  ← 真文字，可双击改字、改色、改字体
├──────────────────────────────────────────┤
│  下层：去字后的干净背景 PNG               │  ← 图标 / 连线 / 渐变与原图像素一致
└──────────────────────────────────────────┘
```

### 相比旧版的通用增强（v1.0.0）

- **HSV 多色通用检测**：彻底移除“只认蓝白主题”的硬编码，原生支持蓝 / 橙 / 绿 / 红 / 紫 / 青及深灰中性横幅，同时保护任意颜色图标并防止深海军蓝正文被误吞为图标。
- **跨平台自动探测**：自动适配 Windows（微软雅黑）、macOS（STHeiti / PingFang SC）、Linux（Noto Sans CJK SC / WenQuanYi），并自动查找 LibreOffice `soffice`；支持环境变量与 CLI 覆盖。
- **完整修复边界缺陷**：
  - `measure.py`：动态 `W, H` 审核阈值（不再写死 1672×941）、自动排除彩色连接箭头、合并中文标点后同行长句、页眉/页脚自动生成 `[P*]` 占位项、`source_image` 仅记录文件名不泄露本机路径。
  - `calibrate.py`：基于 `font.getbbox()` 动态画布（超长横幅绝不截断）、亮色极性按色值亮度自动判定、触及搜索上限显式报 `HIT-SEARCH-CAP`。
  - `build_pptx.py`：修复右对齐文本框扩框方向（向左扩以锚定右边缘）、防止重复写入 `a:ea` / `a:cs` 节点。
  - `check_editable.py`：新增 **CJK 三字体槽校验**，防止中文 run 缺失 `a:ea` / `a:cs` 导致回退宋体。
  - `verify.py`：`--width` 默认自动取原图实际宽度、`TemporaryDirectory()` 自动清理临时文件、完善中西文混排自动间距识别与 `--strict` 退出码。

### 三道自动闸门

| 闸门 | 所在脚本 | 拦什么 |
|---|---|---|
| ① **评审队列** | `measure.py` → `spec.review_queue` | 彩色/深色条上的亮字、覆盖整条的异常矩形、疑似徽章圆、超大框 |
| ② **残字自检** | `erase_text.py` → `check_residual()` | 擦除后亮度对比度未下降 >70% 即报残字（`--strict` 返回退出码 1） |
| ③ **字号与三槽** | `calibrate.py` / `build_pptx.py` / `check_editable.py` | 色块覆盖率 >90%、搜索封顶、墨宽偏差 >3%、字号越界（8–42 pt）、中文缺失 `a:ea`/`a:cs` 槽 |

---

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

第 6 步渲染核验需要 **LibreOffice**（前 5 步纯 Python 即可运行）：
- **Windows**：安装 LibreOffice（默认探测 `C:\Program Files\LibreOffice\program\soffice.exe`）
- **macOS**：`brew install --cask libreoffice`
- **Ubuntu / Debian**：`sudo apt-get install -y libreoffice-impress fonts-noto-cjk`

### 2. 六步命令行流程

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

---

## 作为 Agent Skill 安装

从 [Releases](https://github.com/shaoboqian-arch/image-diagram-to-editable-pptx/releases) 下载 `image-diagram-to-editable-pptx-v1.0.0.zip`，或直接 clone 本仓库到你的技能目录：

```bash
# 示例（按你使用的 Agent 工具调整目录）：
# Antigravity / 通用 .agents:  ~/.agents/skills/image-diagram-to-editable-pptx
# Claude Code:                 ~/.claude/skills/image-diagram-to-editable-pptx
# Codex:                       ~/.codex/skills/image-diagram-to-editable-pptx
# 其他兼容 Agent:              <your-agent-skills-dir>/image-diagram-to-editable-pptx
git clone https://github.com/shaoboqian-arch/image-diagram-to-editable-pptx.git
```

安装后直接向 Agent 提问：
> 「把这张架构图截图做成文字可编辑的 PPTX，图形尽量不要走样」

---

## 实测效果与演示文件

仓库 `examples/` 内附完全合成的演示图与真实跑通产物（零真实业务/私有数据）：

| 文件 | 说明 |
|---|---|
| `examples/generate_demo.py` | 合成蓝白（1600×900）与橙/绿/紫多主题（1440×810）测试图 |
| `examples/demo_blue_source.png` | 合成蓝白架构图原图 |
| `examples/demo_blue_clean_bg.png` | 去字后干净底图（`residual check: clean`） |
| `examples/demo_blue_editable.pptx` | 最终可编辑 PPTX（13 个原生文本框 / 189 字，`PASS`） |
| `examples/demo_blue_diff.png` | LibreOffice 渲染回图差异叠加图 |
| `examples/demo_showcase.png` | 2×2 全链路对比展示图 |

两张合成图在 `--strict` 模式下实测结果：
- `demo_blue`（1600×900 蓝白）：13/13 块全部命中，残字自检 `clean`，`check_editable` `PASS`，`verify --strict` **`blocks to review: 0`**（`page ink IoU = 0.8959`）
- `demo_multitheme`（1440×810 橙/绿/紫/炭灰）：11/11 块全部命中，残字自检 `clean`，`check_editable` `PASS`，`verify --strict` **`blocks to review: 0`**（`page ink IoU = 0.8970`）

---

## 运行自动化测试

```bash
python -m unittest discover -s tests -v
```

测试套件包含：
- `tests/test_pipeline_unit.py`：HSV 多色/深色正文区分、动态 `W, H` 审核、页面文字入块、橙色图标保护、残字检出、色块覆盖率拦截、动态长文本画布、右对齐扩框、CJK 三槽与越界字号校验。
- `tests/test_e2e_libreoffice.py`：蓝白（1600×900）与多主题（1440×810）完整 6 步端到端测试（若环境已装 LibreOffice，则自动运行 `verify.py --strict`）。

---

## 目录结构

```text
image-diagram-to-editable-pptx/
├── SKILL.md                       # Agent Skill 主文档（含完整踩坑与验收口径）
├── README.md                      # 项目说明（本文件）
├── LICENSE                        # MIT License
├── requirements.txt               # Python 依赖
├── scripts/
│   ├── _common.py                 # 通用 HSV 指标 + 跨平台字体/LibreOffice 探测
│   ├── measure.py                 # ① 测量与评审队列
│   ├── erase_text.py              # ② 横向插值去字与残字自检
│   ├── calibrate.py               # ③ 逐块像素标定
│   ├── build_pptx.py              # ④ 生成 PPTX 与字号闸门
│   ├── check_editable.py          # ⑤ 原生可编辑性与 CJK 三槽校验
│   └── verify.py                  # ⑥ LibreOffice 渲染核验与差异叠加图
├── examples/                      # 合成演示生成器与实测产物
├── tests/                         # 单元测试 + 端到端测试
└── .github/workflows/ci.yml       # Ubuntu + Windows 双平台 CI 与卫生门禁
```

---

## 已知边界

- **照片/复杂纹理背景**：不适用（缺乏可插值还原的纯色/平滑渐变底）。
- **两层结构上限**：底图图形不可直接拖拽改色；如需“能挪卡片/改结构”，请参考 `SKILL.md` 中的「结构层模式」。
- **字体替换**：若原图使用本机未安装的窄体字，可在 PPT 内通过「开始 → 替换字体」一键替换，坐标与字号无需重算。
- **中西文自动间距**：PowerPoint / WPS / LibreOffice 会在中西文之间自动插入约 1/8 em 空隙，`verify.py` 已在 ≤6% 范围内自动豁免。

## License

[MIT](LICENSE) © 2026 shaoboqian-arch
