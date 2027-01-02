---
name: image-diagram-to-editable-pptx
description: 把流程图、架构图、信息图的截图重建成「文字可编辑、图形像素级保真」的原生 PowerPoint（.pptx）。当用户说「把这张图做成 PPT」「图里的字要能改」「照着这张图还原成可编辑的」时使用。核心是「HSV 多色通用测量 + 去字干净底图 + 原生文本框」两层结构，而非用 PPT 图形重画。
---

# 图片 → 可编辑 PPTX（文字可改，图形不丢）

## 铁律

1. **不要用 PPT 图形重画。** 流程图的圆角、连线、箭头、图标、渐变、阴影，重画一遍必然走样。正确做法是**两层结构**：
   - **底层** = 原图去掉文字后的干净背景 PNG（铺满整页）
   - **上层** = **原生 PowerPoint 文本框**（真文字，可双击、可改字、可改色）
   用户改字只动上层；图形永远与原图像素级一致。
2. **文字必须是原生文本框，不是图片。** 交付前必须通过 `check_editable.py`：验证 `has_text_frame`、字号在合理区间（默认 8–42 pt），且所有含中文字符的文本 run 同时写入 `a:latin` / `a:ea` / `a:cs` 三个字体槽。
3. **字体无法 100% 复刻时，使用本机最接近的字体并主动告知用户。** 字号按真实文本逐块标定，目标误差控制在 3% 内。

## 环境与依赖

- Python 3.10+
- 依赖：`pip install -r requirements.txt`（`pillow` `numpy` `scipy` `python-pptx`）
- 渲染核验：LibreOffice（`soffice` / `libreoffice`，用于第 6 步无头渲染回图；可通过 `--soffice` 或环境变量 `SOFFICE_PATH` 指定）
- 字体自动探测顺序：`DIAGRAM_FONT_BOLD` / `DIAGRAM_FONT_REG` 环境变量 → Windows 微软雅黑（`msyhbd.ttc` / `msyh.ttc`）→ macOS（`STHeiti` / `PingFang SC`）→ Linux（`Noto Sans CJK SC` / `WenQuanYi Zen Hei` / `DejaVu Sans`）

## 六步流程

```bash
S="<skill-dir>/scripts"

# 1) 测量：HSV 通用定位白卡 / 任意彩色或深色横条 / 图标 / 页面文字，输出 spec.json 与评审队列
python "$S/measure.py" 原图.png --out spec.json

# 2) 去字：逐行横向插值生成干净背景 + 残字对比度自检
python "$S/erase_text.py" 原图.png --spec spec.json --out bg_clean.png --mask-out mask.png --strict

# 3) 填字 + 逐块标定字号：看着原图把 [L*] / [B] / [P*] 替换为真实文字并清空 review_queue，然后运行
python "$S/calibrate.py" 原图.png --spec spec.json --strict

# 4) 生成 PPTX：干净底图 + 原生可编辑文本框 + 三字体槽 + 字号合理性闸门
python "$S/build_pptx.py" --spec spec.json --bg bg_clean.png --out "图名.pptx" --strict

# 5) 可编辑性校验：读盘核验文本框数量、字号范围、字体统一与 CJK 三槽
python "$S/check_editable.py" "图名.pptx"

# 6) 渲染核验：LibreOffice 渲染回图 + 像素差异叠加图 + 逐块偏差表（宽度自动适配原图）
python "$S/verify.py" --pptx "图名.pptx" --src 原图.png --spec spec.json --diff-out diff_overlay.png --strict
```

> **必须人工 / 多模态介入的环节**：第 1 步之后，把 `spec.json` 中每个 `[L*]`（卡片文字）、`[B]`（彩色/深色条文字）、`[P*]`（页眉/页脚页面文字）占位符换成真实文字，并逐个核对 `review_queue`。脚本不识字，这一步不能跳过。

## 三道自动闸门（脚本必然报警，不许带病交付）

| 闸门 | 所在脚本 | 拦什么 |
|---|---|---|
| ① **评审队列** | `measure.py` → `spec.review_queue` | 彩色/深色条上的白字（易混入白色编号圈/装饰图标）、矩形覆盖整条、疑似徽章圆、占页面过大的异常框（按实际 `W, H` 动态计算） |
| ② **残字自检** | `erase_text.py` → `check_residual()` | 擦除前后亮度标准差对比：未下降 >70% 且残余标准差 >12 即报残字（`--strict` 直接返回退出码 1） |
| ③ **字号与三槽** | `calibrate.py` + `build_pptx.py` + `check_editable.py` | 色块覆盖率 >90% 直接跳过、触及搜索上限报 `HIT-SEARCH-CAP`、墨宽偏差 >3% 报 `WIDTH-OFF`、字号超出 8–42 pt 或中文 run 缺失 `a:ea`/`a:cs` 直接 `FAIL` |

## 通用多色 HSV 检测（不再写死蓝色）

旧版脚本用 `B - R` 和 `find_blue_blocks()` 写死蓝白配色；当前版本在 `_common.py` 中统一提供向量化 HSV 指标（`lum`、`sat`、`chroma`）：

- **任意主题色横条**：同时检测高饱和色块（蓝 / 橙 / 绿 / 红 / 紫 / 青）与深中性横幅（炭灰 / 纯黑），并自动排除包裹白色卡片的大容器背景。
- **任意颜色图标保护与防误吞**：`split_card()` 与 `erase_text.py` 均使用 `min_chroma=70.0, min_sat=0.32` 区分彩色图标与低饱和深海军蓝/深紫正文，避免把深色标题误吞进图标框；同时改为排除与图标包围盒相交的伪文本块，兼容图标在卡片左侧、上方或右侧。
- **页面独立文字过滤**：`dark_outside()` 自动排除高饱和连接箭头与图形线条，并将同一行标点间距（如 `，`、`：`、`。`）后的文字碎片合并为完整行，自动生成 `[P*]` 占位项写入 `text_blocks`。

## 关键参数与实现细节

### 1. 像素 ↔ EMU ↔ pt 换算

```python
slide_w_in = 13.3333                      # 标准 16:9 宽度（英寸）
PXE        = slide_w_in * 914400 / W      # 每原图像素对应的 EMU
PT_PER_PX  = slide_w_in * 72.0 / W        # 每原图像素对应的 pt
# 字号 pt = 标定出的像素字号 × PT_PER_PX
```

### 2. 逐块标定，不要按类统一

同一类文字在原图里的实际字宽密度常相差 10%~15%。`calibrate.py` 使用真实文本在动态画布（`font.getbbox()` 预估，避免超长横幅被截断）上逐号渲染，按 `|Δw| + 2|Δh|` 最小原则逐块标定。

### 3. 文本框防换行余量（兼容 PowerPoint / WPS / LibreOffice）

```python
if align == 'center':
    bx, bw = x - 200, w + 400    # 居中：左右对称扩，中心不动
elif align == 'right':
    bx, bw = x - 220, w + 220    # 右对齐：向左扩，右边缘不动
else:
    bx, bw = x, w + 220          # 左对齐：向右扩，左边缘不动
tf.word_wrap = False
tf.auto_size = MSO_AUTO_SIZE.NONE
tf.margin_left = tf.margin_right = 0
```

### 4. 中文字体必须写全三槽

仅设置 `run.font.name` 时，PowerPoint / LibreOffice 会将中文回退为宋体。`build_pptx.py` 会同时写入 `a:latin`、`a:ea` 与 `a:cs`，`check_editable.py` 也会读盘复检。

### 5. 去字为什么用「显式矩形 + 横向插值」

缩放截图的文字边缘带很宽的抗锯齿羽化，实测 `cv2.inpaint`、整行中位数、绝对/相对亮度阈值均易留下灰雾或误伤渐变背景。实测矩形配合**逐行横向线性插值**，每行保留自身渐变色，天然无条纹；若边缘有残影，可通过 `--dilate 2` 适当外扩掩膜或加宽对应 `text_rects`。

## 验收标准

- `erase_text.py --strict`：`residual check: clean`（退出码 `0`）
- `calibrate.py --strict`：无 `WIDTH-OFF`、`HIT-SEARCH-CAP` 或色块跳过告警（退出码 `0`）
- `build_pptx.py --strict`：无跳过项、无越界字号（退出码 `0`）
- `check_editable.py`：`PASS`（原生文本框、字体统一、字号在合理区间、中文三槽齐全）
- `verify.py --strict`：`|dx|, |dy| <= 3px` 且 `|dw| <= 3%`（中西文混排允许渲染器自动加约 1/8 em 间距，豁免上限 `6%`）；同时目视确认 `bg_clean.png` 无残影

> **渲染器已知差异**：
> 1. PowerPoint / WPS / LibreOffice 会自动在中西文之间插入约 1/8 em 空隙（无论是否带空格），**不要通过增删空格去“修正”**。
> 2. 间隔号 ` · ` 与句末全角句号 `。` 的字形留白在不同渲染器下存在数像素度量差，居中长文本若提示 `dx` 偏 4~6px 且 `dw` 正常，属正常现象。

## 成本基准与已知边界

- **速度对比**（实战 1672×941 信息图）：纯手工逆向测量约 49 分钟；走本技能约 3.8 分钟（脚本执行约 20 秒 + 人工/多模态填字与目视校验约 3.5 分钟），**提速约 12.7 倍**。
- **不适用场景**：照片/复杂纹理背景（无纯色或平滑渐变底可插值）。
- **两层结构上限**：图形部分为位图，不支持挪动卡片或改形状颜色。若用户明确要求形状级编辑，可按「结构层模式」将卡片/连线升级为原生形状、图标按饱和色裁剪成独立小图、渐变条单独去字叠加文字（成本约 3~4 倍）。

## MCP Server 即插即用接入（v1.1.0）

仓库内置纯标准库 JSON-RPC 2.0 **stdio MCP Server**（`scripts/mcp_server.py`，同时兼容 NDJSON 与 `Content-Length` 帧协议）：

| 工具名 | 作用 |
|:---|:---|
| `diagram_doctor` | 只读体检：Python、4 项依赖、跨平台字体与 LibreOffice 可用性 |
| `diagram_measure` | 测量流程图截图（支持浅色/深色画布与多色节点），返回 `spec_path` 与 `review_queue` |
| `diagram_export_topology` | 导出 `diagram-topology/v1` 节点/连线 JSON 与 Mermaid `flowchart` |
| `diagram_build_and_verify` | 运行自愈闭环 Harness（去字/标定/PPTX 构建/校验/对齐/拓扑导出） |
| `diagram_check_editable` | 离线校验 PPTX 原生可编辑性、字号范围与中文三字体槽 |

**Antigravity / 通用 MCP 配置示例**：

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

## 自愈闭环 Harness 与结构化拓扑中间层

- **Harness 自动诊断重试**（`scripts/harness.py`）：
  ```bash
  python scripts/harness.py diagram.png --spec spec.json --out out.pptx \
    --topology topology.json --mermaid diagram.mmd --diff diff.png --report report.json
  ```
  自动针对残字（扩框 + `dilate=1`）、标定异常（缩框至字墨 / 提升 `max_px` / 局部调字号）与 LibreOffice 对齐偏差（`dx`/`dy` 与字宽比例阻尼修正）执行最多 `max_retries=3` 轮自愈重试。
- **结构化拓扑导出**（`scripts/export_topology.py`）：
  ```bash
  python scripts/export_topology.py diagram.png --spec spec.json \
    --out topology.json --mermaid-out diagram.mmd
  ```
  输出 `diagram-topology/v1`（节点 `cards`/`nodes`/`banners`、像素验证连线 `edges` 与 `annotations`），不编造未检测到的连线。
