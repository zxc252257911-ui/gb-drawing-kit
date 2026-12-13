<div align="center">

# GB Drawing Kit (`gb-drawing-kit`)

**国标（GB/T）机械工程图参数化出图引擎与自动审图套件 · 支持纯 Python 与 AI Agent Skill**

[简体中文](README.md) · [English](README_EN.md) · [AI Skill 定义](SKILL.md) · [GB/T 规范库](references/annotation_ergonomics.md)

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![License](https://img.shields.io/badge/License-MIT-green)
![Audit Rules](https://img.shields.io/badge/GB%2FT%20Audit%20Rules-64-orange)
![Agent Skill](https://img.shields.io/badge/AI%20Agent%20Skill-Ready-purple)

</div>

`gb-drawing-kit` 是一套面向机械工程的 GB/T 工程图工具套件，同时提供**参数化 1:1 矢量出图与分层 DXF/DWG 生成**和**跨 CAD 平台自动审图（支持矢量 PDF/DXF 及图纸照片/截图/扫描件）**，并内置开箱即用的 **AI Agent Skill**，无需依赖商业 CAD 许可即可完成「出图—标注—核验」工程闭环。

---

## 效果预览

| 参数化国标出图（`ERROR = 0` 矢量成品） | 跨平台自动审图（红/橙/蓝框中文批注叠加） |
| :---: | :---: |
| ![蜗杆国标工程图示例](examples/assets/worm_drawing_preview.png) | ![蜗杆国标工程图红橙蓝审图批注示例](examples/assets/worm_audit_overlay_preview.png) |
| 纯 Python 一次输出 1:1 矢量 PDF、300DPI PNG 与严格分层的 AutoCAD R2010 DXF（含参数表、局部剖、键槽断面与 5:1 放大图） | 自动检出粗糙度字位颠倒、文字压线/重叠、单一放大图多引线、尺寸语法错误与基准优化建议（红=ERROR / 橙=WARN / 蓝=INFO） |

> 英文终端 / 海外协作场景可切换 `--lang en`（查看 [英文批注图](examples/assets/audit_negative_overlay_en.png)）或 `--lang both` 中英双语输出。

---

## 核心功能

### 1. 参数化国标工程图生成（出图引擎）
- **同构多格式导出**：调用 `GBDrawingSheet.save(...)` 一次同步生成无限缩放的 **1:1 矢量 PDF**（Type42 字体内嵌）、**300DPI PNG** 与严格分层（`OUTLINE` / `CENTER` / `DIM` / `HATCH` / `TEXT` / `FRAME`）的 **AutoCAD R2010 DXF**；通过 `dxf-to-dwg` 可无头调用本机 `ODAFileConverter` 或 AutoCAD `accoreconsole` 转换 `.dwg`（未安装时安全保留标准 DXF，不干扰既有 CAD 会话）。
- **多模式出图与 STEP 无头 HLR / 3D 全剖**：按四种独立输入模式严格解耦并支持正交可选输出——① Windows 安装有 SolidWorks 时，通过内置 `sw-read-part` 直读 `.SLDPRT`/`.SLDASM` 尺寸、B-Rep 与预览图后直接离线出图（**默认不依赖 OCP**；含复杂螺旋/自由曲面且已有 OCP 环境时可选 `--export-step` 接力 HLR）；② 持有 `.step`/`.stp` 时，通过 `step-read-part`（可选 `[step]` 依赖 `cadquery-ocp`）无头解析三维特征并导出第一角精确 HLR 消隐分层 DXF 与单平面全剖 `project_section_hlr` 截面环（`hatch_loops`）；③ 持有 `.dxf` 时，通过 `dxf-summary` + `draw_dxf_underlay(...)` 叠加国标标注；④ 纯参数调用内置模板（阶梯轴、盲螺孔局部剖、平键/轮毂键槽 `GB/T 1095-2003`、砂轮越程槽放大图、圆柱/圆锥齿轮/蜗轮/花键及标准紧固件/弹簧模板、齿轮/蜗杆/链轮/棘轮参数表、装配图明细栏与零件序号、`GB/T 1800.2-2020` 公差查表）；输出默认同步生成 `.pdf`/`.png`/`.dxf`，用户明确需要时可无头转换 `.dwg`。
- **出图内置审图闭环**：传入 `save(..., audit=True)` 可在导出图纸的同时自动运行国标自检并输出审图报告与批注图。
- **扩展几何建模**：[scripts/gb_spatial_cutting.py](scripts/gb_spatial_cutting.py) 仅依赖 `numpy`，按 `GB/T 12204-1990` 正交平面参考系执行车刀三维凸多面体半空间斜切，直接导出标准 **ISO 10303-21 STEP AP214**（`MANIFOLD_SOLID_BREP`）实体。

### 2. 跨平台国标工程图自动审查（`gb-audit`）
- **矢量工程图离线审查 + 位图混合核验**：无需商业 CAD，支持 SolidWorks / UG (Siemens NX) / Creo / CATIA / Inventor / AutoCAD / 中望 CAD / 浩辰 CAD / CAXA / FreeCAD 导出的 **PDF / DXF** 以及图纸照片/截图，总计内置 **64 项**审图规则（含矢量离线规则 + 位图画质/确定性查表/人工联合核验规则），覆盖 `GB/T 1800.2-2020` 极限偏差数值核对、40+ 条废止标准代号、`4-Φ10` → `4×Φ10`、光孔/螺纹公差混用、`HBW`、材料与工艺自洽、同轴线性封闭尺寸链 `CLOSED_DIM_CHAIN` 检测、GD&T 与剖视逻辑闭环（形状公差禁带基准、`Φ` 前缀、未定义基准引用、公差层级协调、基准/剖视字母重名冲突、双向剖切标号配对 `SECTION_UNPAIRED_LABEL`、剖面孤立悬空块检测 `SECTION_ISOLATED_HATCH_ISLAND`）与几何图面碰撞（文字压线/重叠/倒置、左上 `30°` 禁区、60° 粗糙度方向与 `Ra`、剖面线倾角、图框越界、仿宋字体内嵌与缺字检查）。
- **照片 / 截图 / 扫描件 PDF 双轨审图**：传入 `.png`/`.jpg`/`.webp` 或无矢量文字的扫描件 PDF 时自动切换高清切片模式（含 90° 旋正竖排公差带条带）与离线画质预检，支持 `--check-texts` / `--check-keyway` 确定性查表、`--issues-json` / `--overlay-out` 绘制红橙蓝框错图，以及可选 `--vlm`（OpenAI 兼容多模态接口）直审。
- **工程化输出**：支持 `--lang zh|en|both`、`--strict`（存在 `ERROR` 时返回非零退出码，用于 CI 卡口）、`--json` 结构化报告与 `--annotate-dir` 生成防重叠标注图。

### 3. AI Agent Skill 与 GB/T 工程规范库
- **即插即用的 Skill 定义**：仓库根目录包含 [SKILL.md](SKILL.md) 与 [references/annotation_ergonomics.md](references/annotation_ergonomics.md)，可直接挂载至 **Claude Code / Cursor / Codex / Antigravity** 等支持 Agent Skill 的工具，将现行 GB/T 布局铁律与公差/GD&T/粗糙度规则注入上下文，并配合 `dxf-summary` 避免大模型手算坐标产生幻觉。
- **不会写 Python 也能用（3 步）**：
  1. 克隆本仓库并安装依赖（`python -m pip install -e .` 或 `python -m pip install -r requirements.txt`）；
  2. 在支持 Skill 的 AI 编码助手中打开本目录（或将 [SKILL.md](SKILL.md) 加入对话上下文）；
  3. 用自然语言直接下达出图或审图指令，例如：
     - **出图**：「用 `gb-drawing-kit` 画一根三段阶梯轴工程图（A3 图幅，45钢，带 Φ25k6 轴颈与键槽），导出 PDF/PNG/分层 DXF 并自检到 `ERROR=0`。」
     - **审图**：「用 `gb-audit` 检查这张工程图（或这个 PDF/DXF），按现行国标输出中文红框错误批注图和修改清单。」

---

## 支持的软件与生态兼容矩阵

`gb-drawing-kit` 采用**“上游中性文件交换（STEP / DXF / PDF / 图片）+ 离线国标出图与 64 项审图引擎”**架构，不依赖特定商业 CAD 许可或桌面 GUI 操控，主流三维与二维 CAD 均可直接配合使用。

### 三维 CAD 软件兼容（3D MCAD）

| 软件 / 平台 | 集成层级 | 具体用法与出图 / 审图路径 | 适用系统 |
| :--- | :--- | :--- | :--- |
| **SolidWorks** | **原生只读直连 + 离线参数化** | 内置 `sw-read-part` 直读 `.SLDPRT` / `.SLDASM`（支持 `--active` 读取当前活动窗口）后直接用 `GBDrawingSheet` 离线出图，**不依赖 OCP**（仅含复杂螺旋/自由曲面且已有 OCP 时可选 `--export-step` 接力 HLR）；亦兼容 `solidworks-automation` MCP | Windows（原生直读）/ 全平台（STEP） |
| **UG / Siemens NX** | **中性文件无缝兼容** | 导出 `.step` / `.stp`（STEP214）→ `step-read-part` 无头 HLR 消隐/单平面全剖出图；制图模块导出 `PDF` / `DXF` → `gb-audit` 自动审图 | Windows / macOS / Linux |
| **PTC Creo (Pro/E)、CATIA、Autodesk Inventor、Fusion、Solid Edge** | **中性文件无缝兼容** | 导出 `.step` / `.stp`（AP203 / AP214 / AP242）无头出图，或导出 `DXF` 底图叠标 / `PDF` 审图 | Windows / macOS / Linux |
| **中望 3D (ZW3D)、CAXA 3D、浩辰 3D 等国产三维 CAD** | **中性文件无缝兼容** | 导出 `.step` / `.stp`、`.dxf` 或 `.pdf` 即可直接执行离线出图与 64 项国标审图 | Windows / macOS / Linux |
| **FreeCAD、Onshape、Rhino、Build123d、CadQuery** | **中性文件无缝兼容** | 导出 `.step` / `.stp` 或 `.dxf` 即可无头 HLR 出图与国标审图 | Windows / macOS / Linux |

### 二维 CAD、无头 DWG 转换与跨平台审图（2D CAD & Audit）

| 类别 | 支持软件 / 输入格式 | 能力说明 |
| :--- | :--- | :--- |
| **二维 CAD 编辑与底图复用** | AutoCAD、中望 CAD (ZWCAD)、浩辰 CAD (GstarCAD)、CAXA 电子图板、BricsCAD、DraftSight、LibreCAD、QCAD | 输出严格分层的 AutoCAD R2010 `.dxf`（及可选 `.dwg`）可直接打开二次编辑；各软件导出的 `.dxf` 也可经 `dxf-summary` + `draw_dxf_underlay` 叠加国标标注 |
| **无头 DWG 转换器（可选）** | ODA File Converter（跨平台免费）、AutoCAD Core Console (`accoreconsole`) | `dxf-to-dwg` 自动探测并静默转换原生 `.dwg`（未安装时安全保留标准 DXF，不干扰现有 CAD 会话） |
| **跨平台自动审图 (`gb-audit`)** | 任意 CAD 导出的矢量 `PDF` / `DXF`、扫描件 `PDF`、照片与 CAD 截图（`.png` / `.jpg` / `.jpeg` / `.webp` / `.bmp` / `.tif` / `.tiff`） | 零商业 CAD 依赖；支持 64 项国标规则、7 张高清切片预检（含竖排公差带 90° 旋正）、确定性查表与可选 OpenAI 兼容 `--vlm` 多模态直审 |

### AI Agent 客户端与运行平台

| 生态维度 | 支持对象 | 接入与运行说明 |
| :--- | :--- | :--- |
| **一键自动安装 Skill (`install_skill.py`)** | Antigravity、Claude Code、Codex、Cursor、豆包桌面端 (Doubao, Windows) | 支持 `python -X utf8 scripts/install_skill.py --target auto --install-deps` 自动探测安装与 `--check` 环境体检 |
| **通用 AI 编程助手 & 纯 Python 环境** | Windsurf、Trae、Cline、Roo Code 等支持读取 `SKILL.md` 的工具，或任意 Python 3.10+ 环境 | 直接引用根目录 [SKILL.md](SKILL.md)，或直接使用 `gb-audit` / `step-read-part` CLI 与 Python API |
| **操作系统** | Windows / macOS / Linux | 核心出图与审图全平台一致；STEP 无头 HLR 推荐 Python 3.10–3.12（`cadquery-ocp`）；SolidWorks 原生直读仅限 Windows |

> **能力边界提示**：本套件定位为跨平台离线 GB/T 工程图引擎与审图工具，不直接向商业 CAD 原生工程图树（如 `.SLDDRW` 或 UG/Creo 原生制图文档）写入内部标注，而是统一交付 1:1 矢量 PDF、300DPI PNG 与分层 DXF/DWG 并支持跨平台审图。欢迎有 UG (NX) / Creo 等原生只读桥接需求的开发者参考 [scripts/sw_read_part.py](scripts/sw_read_part.py) 提交 PR 共建。

---

## 快速开始

### 安装

```bash
git clone https://github.com/zxc252257911-ui/gb-drawing-kit.git
cd gb-drawing-kit
python -m pip install -e .
```

或仅安装运行依赖直接运行脚本：

```bash
python -m pip install -r requirements.txt
```

如需启用跨平台无头 STEP（`.step`/`.stp`）特征解析与 HLR 消隐出图，可在 Python 3.10~3.12 虚拟环境中额外安装 `[step]` 可选依赖（`cadquery-ocp`）：

```bash
python -m pip install -e ".[step]"
```

> 强烈建议使用 `python -m pip`（而非裸 `pip`），以确保依赖安装到你实际调用 `python` 的同一个解释器中（尤其在客户端内置沙箱 Python 与系统 Python 共存时）。Windows 下执行上述基础安装命令会自动安装 `pywin32`（macOS/Linux 自动跳过），安装有 SolidWorks 的电脑即可无需任何 MCP 或 OCP 直接通过 `sw-read-part --check-env`、`sw-read-part --active`（直读当前窗口零件）或 `scripts/sw_read_part.py <零件.SLDPRT>` 只读提取尺寸、特征与多视角预览图并离线出图（仅含复杂螺旋/自由曲面且已有 Python 3.10–3.12 OCP 环境时才可选配合 `--export-step` 与 `step-read-part`）；未安装 SolidWorks 或非 Windows 环境会自动降级至 STEP HLR 出图、DXF 叠标、参数化出图与跨平台审图。

### 方式一：生成国标工程图（Python API & 示例）

运行仓库自带的阶梯轴出图示例（同步输出矢量 PDF、300DPI PNG 与分层 DXF）：

```bash
python examples/stepped_shaft_demo.py --out-dir examples/assets
```

最小 Python 编程出图 + 自动自检示例：

```python
from gb_drawing_kit import GBDrawingSheet, lookup_iso_tol

sheet = GBDrawingSheet("A3")
tb = sheet.draw_border_and_title_block(title="传动轴", material="45钢", scale_text="1:1")

res = sheet.draw_stepped_shaft(
    origin=(55.0, 165.0),
    segments=[
        {"length": 40.0, "diameter": 25.0, "chamfer_l": 1.5},
        {"length": 75.0, "diameter": 38.0, "chamfer_l": 1.0},
        {"length": 40.0, "diameter": 25.0, "chamfer_r": 1.5},
    ],
)
seg0 = res["segments"][0]
k6_25 = lookup_iso_tol("k6", 25.0)
sheet.add_vertical_diameter_dim(
    x=seg0["x0"] - 12.0,
    y_bot=seg0["yc"] - seg0["r"],
    y_top=seg0["yc"] + seg0["r"],
    text="Φ25k6",
    tol_upper=k6_25["upper_str"],
    tol_lower=k6_25["lower_str"],
    tol_parens=True,
    datum_letter="A",
    envelope=True,
)
sheet.add_general_roughness("6.3", tb_bbox=tb)

report = sheet.save(
    pdf_path="out/shaft.pdf",
    png_path="out/shaft.png",
    dxf_path="out/shaft.dxf",
    audit=True,
    audit_png="out/shaft_audit.png",
    audit_lang="zh",
)
print(report["audit"]["summary"])
```

### 方式二：自动审查已有图纸（PDF / DXF / 照片 CLI）

```bash
# 1. 对任意矢量工程图 PDF / DXF 执行审图并生成中文红橙蓝批注图（默认 --lang zh）
gb-audit path/to/drawing.pdf --annotate-dir audit_out

# 2. 对图纸照片 / CAD 截图 / 扫描件 PDF 自动切图预检（含 90° 旋正切片）或启用 --vlm 直审
gb-audit path/to/photo.png --tiles-dir audit_tiles
gb-audit path/to/photo.jpg --vlm --lang zh   # 需配置 GB_AUDIT_VLM_API_KEY 或 OPENAI_API_KEY

# 3. 确定性核验从图片抄录的标注文本与平键键槽（GB/T 1800.2 + GB/T 1095）
gb-audit --check-texts "2-M6-7H ↓18" "Φ25g6(-0.007/-0.020)" --sections A—A B—B --datums A B --check-keyway "d=25,b=8,h=21.5,tol=0.2"

# 4. 切换英文批注或中英对照，配合 --strict 用于 CI 卡口
gb-audit path/to/drawing.pdf --lang en --strict --annotate-dir audit_out
gb-audit path/to/drawing.pdf --lang both --json

# 5. 运行仓库自带负例审图 Demo
python examples/audit_negative_demo.py --out-dir examples/assets --lang all
```

### 方式三：作为 AI Agent Skill 使用

推荐使用仓库内置的一键安装与体检脚本，自动把本 Skill 安装到本机已探测到的 AI 客户端真实目录（并检测多 Python 解释器或误装路径冲突）：

```bash
python -X utf8 scripts/install_skill.py --target auto --install-deps
python -X utf8 scripts/install_skill.py --check
```

#### 各 AI 客户端真实 Skill 目录对照表

| 客户端 | 真实 Skill 目录 | 常见避坑说明 |
| :--- | :--- | :--- |
| **豆包桌面端 (Windows)** | `%LOCALAPPDATA%\Doubao\User Data\Default\.doubao\agent_mode\workspace\.user_skills\gb-drawing-kit` | **切勿装到 `~/Doubao/skills/`**，否则豆包新建对话不会自动扫描加载；安装后请新开对话触发 |
| **Antigravity** | `~/.gemini/config/skills/gb-drawing-kit` | 支持工作区及全局技能自动发现 |
| **Claude Code** | `~/.claude/skills/gb-drawing-kit` | 也可通过 `--target claude` 一键复制 |
| **Codex** | `~/.codex/skills/gb-drawing-kit` | 可通过 `--target codex` 一键复制 |
| **Cursor** | `~/.cursor/skills/gb-drawing-kit` | 也可在项目上下文中直接引用 [SKILL.md](SKILL.md) |

---

## 跨平台字体与外部工具配置

| 变量名 | 用途 | 跨平台说明 |
| :--- | :--- | :--- |
| `GB_DRAWING_FONT` | 指定主出图字体文件路径 | Windows 默认自动探测 `simfang.ttf`；Linux 建议安装 `fonts-noto-cjk` 或开源 `FandolFang`，macOS 自动探测 `Songti.ttc` |
| `GB_STEP_PYTHON` | 指定已安装 `cadquery-ocp` 的 Python 路径 | 仅 `.step`/`.stp` 模式需要；当系统默认 Python 为 3.13/3.14 或未装 OCP 时，可指向 Python 3.10–3.12 虚拟环境中的 `python.exe` |
| `GB_AUDIT_OVERLAY_FONT` | 指定批注框文字字体 | 默认按系统自动回退（Windows `msyh.ttc` / macOS `PingFang.ttc` / Linux `DejaVuSans.ttf` 或 CJK 字体） |
| `ODA_CONVERTER_PATH` | 指定 `ODAFileConverter` 路径 | 用于 `dxf-to-dwg` 无头转换（可选） |
| `AUTOCAD_CORE_CONSOLE` | 指定 `accoreconsole.exe` 路径 | 用于 `dxf-to-dwg` 无头转换（可选） |
| `AUTOCAD_LOCALE` | 可选 `accoreconsole` 语言参数 | 如 `en-US` / `zh-CN`，不设置时不传 `/l` |

---

## 全部 64 项国标审图规则清单

<details>
<summary>点击展开查看 64 项内置规则码（支持 <code>--lang zh | en | both</code>）</summary>

| # | 规则码 (`code`) | 中文标签 (`zh`) | 英文标签 (`en`) |
| :---: | :--- | :--- | :--- |
| 1 | `DATUM_SECTION_LETTER_COLLISION` | 基准与剖视字母冲突 | Datum-Section Letter Clash |
| 2 | `DENSE_HIDDEN_LINES` | 虚线过密建议改剖视 | Dense Hidden Lines |
| 3 | `DIM_30DEG_FORBIDDEN_ZONE` | 落入30°标注禁区 | 30° Forbidden Zone |
| 4 | `DIM_RADIAL_NOT_HORIZONTAL` | 径向尺寸未水平引出 | Non-Horizontal Radial Dim |
| 5 | `DIM_SYNTAX_ERROR` | 尺寸语法错误 | Dimension Syntax Error |
| 6 | `DXF_DUPLICATE_LINE` | DXF重复图线 | DXF Duplicate Line |
| 7 | `DXF_MISSING_CENTERLINE_LAYER` | DXF缺中心线层 | DXF Missing Centerline Layer |
| 8 | `DXF_SINGLE_LAYER` | DXF未分层 | DXF Single Layer |
| 9 | `DXF_TEXT_INVERTED` | DXF文字倒置 | DXF Inverted Text |
| 10 | `DXF_TEXT_OVERLAP` | DXF文字重叠 | DXF Text Overlap |
| 11 | `DXF_ZERO_LENGTH` | DXF零长图元 | DXF Zero-Length Entity |
| 12 | `EMPTY_PDF` | 空PDF文件 | Empty PDF |
| 13 | `EXCESSIVE_DIM_OFFSET` | 标注距轮廓过远 | Excessive Dim Offset |
| 14 | `FONT_GLYPH_MISSING` | 字体缺字/方框 | Missing Font Glyph |
| 15 | `FONT_NON_GB` | 未内嵌仿宋字体 | Non-GB Font |
| 16 | `GARBLED_TEXT` | 疑似乱码字符 | Garbled Text |
| 17 | `GDT_FORM_WITH_DATUM` | 形状公差错带基准 | Form Tol With Datum |
| 18 | `GDT_HIERARCHY_CONFLICT` | 几何公差层级冲突 | GD&T Hierarchy Conflict |
| 19 | `GDT_INVALID_DIAMETER_PREFIX` | 几何公差误加Φ | Invalid Φ Prefix in GD&T |
| 20 | `GDT_MISSING_DATUM` | 几何公差缺基准 | GD&T Missing Datum |
| 21 | `GDT_MISSING_DIAMETER_PREFIX` | 几何公差漏加Φ | GD&T Missing Φ Prefix |
| 22 | `GDT_UNDEFINED_DATUM` | 引用未定义基准 | Undefined Datum Ref |
| 23 | `GENERAL_ROUGHNESS_EMPTY` | 集中粗糙度缺数值 | Empty General Roughness |
| 24 | `GEOM_OUT_OF_BORDER` | 几何越出图框 | Geometry Out of Border |
| 25 | `HARDNESS_SYMBOL_OUTDATED` | 硬度代号过时 | Outdated Hardness Symbol |
| 26 | `HATCH_ANGLE` | 剖面线倾角不规范 | Non-Standard Hatch Angle |
| 27 | `HEAT_TREAT_CONFLICT` | 热处理硬度矛盾 | Heat-Treatment Conflict |
| 28 | `HOLE_THREAD_TOL_CONFUSED` | 光孔螺纹公差混用 | Hole-Thread Tol Confused |
| 29 | `ISO_TOL_VALUE_MISMATCH` | 公差带数值不符 | ISO Tol Value Mismatch |
| 30 | `LEADER_LINE_CROSSING` | 指引线交叉 | Leader Line Crossing |
| 31 | `LINETYPE_RATIO` | 粗细线宽比不符 | Linewidth Ratio Error |
| 32 | `MATERIAL_PROCESS_CONFLICT` | 材料与工艺矛盾 | Material-Process Conflict |
| 33 | `MISSING_CENTERLINE` | 缺少中心线 | Missing Centerline |
| 34 | `NON_MONOCHROME_LINE` | 非单色图线 | Non-Monochrome Line |
| 35 | `OUTDATED_GB_STANDARD` | 过时国标或连字符 | Outdated GB Standard |
| 36 | `OUT_OF_BORDER` | 文字越出图框 | Text Out of Border |
| 37 | `PARTS_LIST_MISMATCH` | 序号与明细栏不符 | Parts List Mismatch |
| 38 | `ROUGHNESS_EXTRA_PARAM_ALONE` | 附加粗糙度参数单用 | Aux Roughness Alone |
| 39 | `ROUGHNESS_MISSING_RA` | 粗糙度漏写Ra | Missing Ra Parameter |
| 40 | `ROUGHNESS_NOTE_AMBIGUOUS` | 倒角粗糙度有歧义 | Ambiguous Roughness Note |
| 41 | `ROUGHNESS_OLD_STANDARD` | 旧版“其余”注法 | Outdated Roughness Note |
| 42 | `ROUGHNESS_SYMBOL_INVERTED` | 粗糙度符号倒置 | Inverted Roughness Symbol |
| 43 | `ROUGHNESS_TEXT_ABOVE_SHELF` | 粗糙度字位颠倒 | Roughness Text Misplaced |
| 44 | `SECTION_UNPAIRED_LABEL` | 剖切标号未配对 | Unpaired Section Label |
| 45 | `SHEET_UNDERUTILIZED` | 图幅占空比过低 | Sheet Underutilized |
| 46 | `TEXT_CROWDING` | 标注文字过密 | Text Crowding |
| 47 | `TEXT_INVERTED` | 文字方向倒置 | Inverted Text |
| 48 | `TEXT_LINE_COLLISION` | 文字压线 | Text-Line Collision |
| 49 | `TEXT_OVERLAP` | 文字重叠 | Text Overlap |
| 50 | `THREAD_DEPTH_CONFLICT` | 螺纹与底孔深度冲突 | Thread Depth Conflict |
| 51 | `THREAD_MISSING_TOL_ZONE` | 螺纹漏标公差带 | Thread Missing Tol Zone |
| 52 | `TOLERANCE_ORDER_ERROR` | 上下偏差顺序错误 | Tolerance Order Error |
| 53 | `IMAGE_LOW_RESOLUTION` | 图片分辨率偏低 | Low Image Resolution |
| 54 | `IMAGE_BLURRY_OR_LOW_CONTRAST` | 图片模糊或对比度低 | Blurry or Low Contrast |
| 55 | `IMAGE_COLOR_OR_PHOTO_CAST` | 含彩色或拍照底色 | Color Cast / Photo Background |
| 56 | `KEYWAY_SPEC_MISMATCH` | 键槽尺寸或公差不符 | Keyway Spec Mismatch |
| 57 | `RASTER_INPUT_NEEDS_VISUAL_AUDIT` | 位图转入混合审图 | Raster Hybrid Audit Mode |
| 58 | `PROJECTION_SYMBOL_ERROR` | 投影符号方向错误 | Wrong Projection Symbol |
| 59 | `FLOATING_DIM_TEXT` | 尺寸数字悬空脱离 | Floating Dimension Text |
| 60 | `GDT_ARROW_PARALLEL_TO_SURFACE` | 公差箭头平行于表面 | GD&T Arrow Parallel to Surface |
| 61 | `GDT_LEADER_INVALID_SIDE` | 公差框指引线出边错误 | Invalid GD&T Leader Exit Side |
| 62 | `ROUGHNESS_LINE_COLLISION` | 粗糙度符号压线碰撞 | Roughness Symbol Collision |
| 63 | `CLOSED_DIM_CHAIN` | 存在封闭尺寸链 | Closed Dimension Chain |
| 64 | `SECTION_ISOLATED_HATCH_ISLAND` | 剖面块悬空分离 | Isolated Section Hatch Island |

</details>

---

## 仓库结构与测试

```text
gb-drawing-kit/
├── SKILL.md                          # AI Agent Skill 入口
├── references/
│   └── annotation_ergonomics.md      # 现行 GB/T 工程图标注与人体工学规范库
├── scripts/                          # 核心 Python 包 (gb_drawing_kit) 与独立运行脚本
├── examples/                         # 可运行正例/负例 Demo 及展示图 assets/
├── tests/                            # unittest / pytest 回归测试集
├── pyproject.toml
├── requirements.txt
└── LICENSE
```

运行测试：

```bash
python -m unittest discover -s tests -v
```

---

## 标准合规与版权声明

- 本项目仅基于公开工程制图规则实现了纯几何、字体排版及算术/语法校核逻辑，**仓库内不包含任何 GB/T 国家标准原文 PDF、商业工程图集或第三方商业字体文件（如 `simfang.ttf`）**。
- 采用 [MIT License](LICENSE) 开源。
