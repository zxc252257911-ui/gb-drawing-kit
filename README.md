<div align="center">

# GB Drawing Kit (`gb-drawing-kit`)

**国标（GB/T）机械工程图参数化出图引擎与自动审图套件 · 支持纯 Python 与 AI Agent Skill**

[简体中文](README.md) · [English](README_EN.md) · [AI Skill 定义](SKILL.md) · [GB/T 规范库](references/annotation_ergonomics.md)

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![License](https://img.shields.io/badge/License-MIT-green)
![Audit Rules](https://img.shields.io/badge/GB%2FT%20Audit%20Rules-64-orange)
![Agent Skill](https://img.shields.io/badge/AI%20Agent%20Skill-Ready-purple)

</div>

`gb-drawing-kit` 是一套纯 Python GB/T 机械工程图套件，集参数化矢量出图、跨平台自动审图与 AI Agent Skill 于一体。

---

## 效果预览

| 参数化国标出图（`ERROR = 0` 矢量成品） | 跨平台自动审图（红/橙/蓝框中文批注叠加） |
| :---: | :---: |
| ![蜗杆国标工程图示例](examples/assets/worm_drawing_preview.png) | ![蜗杆国标工程图红橙蓝审图批注示例](examples/assets/worm_audit_overlay_preview.png) |
| 同步输出 1:1 矢量 PDF、300DPI PNG 与分层 AutoCAD R2010 DXF（含参数表、局部剖、键槽断面与 5:1 放大图） | 自动检出粗糙度字位颠倒、文字压线/重叠、单一放大图多引线、尺寸语法错误与基准建议（红=ERROR / 橙=WARN / 蓝=INFO） |

> 支持 `--lang en`（[英文批注图](examples/assets/audit_negative_overlay_en.png)）与 `--lang both` 中英双语输出。

---

## 核心功能

### 1. 参数化国标工程图生成
- **多格式同步导出**：`GBDrawingSheet.save(...)` 一次生成 1:1 矢量 PDF（内嵌 Type42 字体）、300DPI PNG 与严格分层（`OUTLINE` / `CENTER` / `DIM` / `HATCH` / `TEXT` / `FRAME`）的 AutoCAD R2010 DXF；`dxf-to-dwg` 可调用本机 `ODAFileConverter` 或 AutoCAD `accoreconsole` 转换 `.dwg`。
- **四种输入方式**：
  - **纯参数模板**：内置阶梯轴、盲螺孔局部剖、平键/轮毂键槽（`GB/T 1095-2003`）、砂轮越程槽放大图、齿轮/蜗轮/花键/标准件/弹簧模板、参数表、明细栏与 `GB/T 1800.2-2020` 公差查表。
  - **DXF 底图叠标**：通过 `dxf-summary` 与 `draw_dxf_underlay(...)` 在现有 DXF 上叠加国标标注。
  - **STEP 无头出图**：通过 `step-read-part`（需可选 `[step]` 依赖 `cadquery-ocp`）解析 `.step`/`.stp` 特征，生成第一角 HLR 消隐投影与单平面全剖（`project_section_hlr`）。
  - **SolidWorks 只读直读（Windows）**：通过 `sw-read-part` 直读 `.SLDPRT`/`.SLDASM`（支持 `--active` 读取当前打开文档）尺寸、特征与预览图，供离线出图。
- **出图自检**：传入 `save(..., audit=True)` 可在生成图纸的同时输出审图报告与批注图。
- **几何建模扩展**：[scripts/gb_spatial_cutting.py](scripts/gb_spatial_cutting.py) 基于 `numpy` 按 `GB/T 12204-1990` 正交平面执行三维半空间斜切，导出 ISO 10303-21 STEP AP214 实体。

### 2. 跨平台自动审图（`gb-audit`）
- **64 项国标规则**：覆盖 `GB/T 1800.2-2020` 公差数值核对、40+ 条废止标准代号、孔/螺纹标注语法、材料工艺自洽、封闭尺寸链、GD&T 与剖视配对/孤立剖面块检查，以及文字压线/重叠/倒置、`30°` 禁区、粗糙度方向、剖面线倾角、图框越界与仿宋字体内嵌检查。
- **矢量 + 位图双轨输入**：支持矢量 PDF/DXF 离线直审，也支持图纸照片/截图/扫描件 PDF 自动生成 7 张高清切片（含竖排公差带 90° 旋正）、`--check-texts`/`--check-keyway` 查表核验、`--issues-json`/`--overlay-out` 绘制批注框，以及可选 `--vlm`（OpenAI 兼容接口）视觉审图。
- **工程输出**：支持 `--lang zh|en|both`、`--strict`（存在 `ERROR` 返回非零退出码）、`--json` 与 `--annotate-dir`。

### 3. AI Agent Skill
- 内置 [SKILL.md](SKILL.md) 与 [references/annotation_ergonomics.md](references/annotation_ergonomics.md)，为 AI 编程助手提供 GB/T 布局规范与 `dxf-summary` 坐标参考，用自然语言即可驱动出图与审图。

---

## 软件与平台兼容

| 类别 | 支持软件 / 输入格式 | 工作流与说明 | 适用系统 |
| :--- | :--- | :--- | :--- |
| **SolidWorks** | `.SLDPRT` / `.SLDASM`（含当前打开窗口） | `sw-read-part` 只读提取尺寸、特征与预览图并离线出图（可选 `--export-step` 接力 HLR）；兼容 `solidworks-automation` MCP | Windows（直读）/ 全平台（STEP） |
| **主流 3D CAD** | UG (Siemens NX)、Creo (Pro/E)、CATIA、Inventor、Fusion、Solid Edge、中望 3D、CAXA 3D、浩辰 3D、FreeCAD、Onshape、Rhino、Build123d、CadQuery | 导出 `.step`/`.stp` 经 `step-read-part` 无头 HLR / 全剖出图，或导出 `.dxf`/`.pdf` 叠标与审图 | Windows / macOS / Linux |
| **2D CAD 与 DWG** | AutoCAD、中望 CAD、浩辰 CAD、CAXA 电子图板、BricsCAD、DraftSight、LibreCAD、QCAD | 输出分层 AutoCAD R2010 `.dxf` 供二次编辑；`dxf-to-dwg` 可选调用 `ODAFileConverter` 或 `accoreconsole` 转换 `.dwg` | Windows / macOS / Linux |
| **自动审图 (`gb-audit`)** | 任意 CAD 导出的矢量 `PDF` / `DXF`、扫描件 `PDF`、图片（`.png` / `.jpg` / `.jpeg` / `.webp` / `.bmp` / `.tif` / `.tiff`） | 64 项规则检查、高清切片预检、确定性查表与可选 `--vlm` | Windows / macOS / Linux |

---

## 快速开始

### 安装

```bash
git clone https://github.com/zxc252257911-ui/gb-drawing-kit.git
cd gb-drawing-kit
python -m pip install -e .
```

或直接安装运行依赖：

```bash
python -m pip install -r requirements.txt
```

如需启用无头 STEP（`.step`/`.stp`）特征解析与 HLR 出图，可在 Python 3.10–3.12 环境中安装 `[step]` 可选依赖（`cadquery-ocp`）：

```bash
python -m pip install -e ".[step]"
```

> Windows 下安装基础依赖时会自动安装 `pywin32`，用于支持 `sw-read-part` 直读 SolidWorks 零件。

### 方式一：生成国标工程图（Python API & 示例）

运行阶梯轴示例（输出矢量 PDF、300DPI PNG 与分层 DXF）：

```bash
python examples/stepped_shaft_demo.py --out-dir examples/assets
```

最小编程出图与自检示例：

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

### 方式二：自动审查已有图纸（CLI）

```bash
# 审查矢量 PDF / DXF 并生成中文批注图
gb-audit path/to/drawing.pdf --annotate-dir audit_out

# 照片 / 截图 / 扫描件 PDF：生成切片或启用 --vlm 直审（需 GB_AUDIT_VLM_API_KEY 或 OPENAI_API_KEY）
gb-audit path/to/photo.png --tiles-dir audit_tiles
gb-audit path/to/photo.jpg --vlm --lang zh

# 核验标注文本与平键键槽（GB/T 1800.2 + GB/T 1095）
gb-audit --check-texts "2-M6-7H ↓18" "Φ25g6(-0.007/-0.020)" --sections A—A B—B --datums A B --check-keyway "d=25,b=8,h=21.5,tol=0.2"

# 英文 / 双语输出、CI 严格模式与 JSON 报告
gb-audit path/to/drawing.pdf --lang en --strict --annotate-dir audit_out
gb-audit path/to/drawing.pdf --lang both --json

# 运行负例审图 Demo
python examples/audit_negative_demo.py --out-dir examples/assets --lang all
```

### 方式三：作为 AI Agent Skill 使用

运行内置安装与环境检查脚本，将 Skill 安装至已探测到的客户端目录：

```bash
python -X utf8 scripts/install_skill.py --target auto --install-deps
python -X utf8 scripts/install_skill.py --check
```

| 客户端 | 真实 Skill 目录 | 说明 |
| :--- | :--- | :--- |
| **豆包桌面端 (Windows)** | `%LOCALAPPDATA%\Doubao\User Data\Default\.doubao\agent_mode\workspace\.user_skills\gb-drawing-kit` | 需装入 `.user_skills\`（非 `~/Doubao/skills/`），安装后新开对话生效 |
| **Antigravity** | `~/.gemini/config/skills/gb-drawing-kit` | 支持工作区与全局自动发现 |
| **Claude Code** | `~/.claude/skills/gb-drawing-kit` | 支持 `--target claude` 安装 |
| **Codex** | `~/.codex/skills/gb-drawing-kit` | 支持 `--target codex` 安装 |
| **Cursor** | `~/.cursor/skills/gb-drawing-kit` | 支持 `--target cursor` 安装，或在上下文引用 [SKILL.md](SKILL.md) |

Windsurf、Trae、Cline、Roo Code 等工具可直接引用根目录 [SKILL.md](SKILL.md)。配置完成后可用自然语言直接调用：
- **出图**：「用 `gb-drawing-kit` 画一根三段阶梯轴工程图（A3 图幅，45钢，带 Φ25k6 轴颈与键槽），导出 PDF/PNG/分层 DXF 并自检到 `ERROR=0`。」
- **审图**：「用 `gb-audit` 检查这张工程图（或 PDF/DXF），按现行国标输出中文红框批注图和修改清单。」

---

## 环境变量配置

| 变量名 | 用途 | 说明 |
| :--- | :--- | :--- |
| `GB_DRAWING_FONT` | 主出图字体文件路径 | 默认自动探测 Windows `simfang.ttf` / macOS `Songti.ttc` / Linux `FandolFang`、`fonts-noto-cjk` |
| `GB_STEP_PYTHON` | 指向含 `cadquery-ocp` 的 Python 路径 | 用于 `.step`/`.stp` 无头 HLR（指定 Python 3.10–3.12 环境） |
| `GB_AUDIT_OVERLAY_FONT` | 批注框文字字体路径 | 默认自动回退至系统字体（`msyh.ttc` / `PingFang.ttc` / `DejaVuSans.ttf` 等） |
| `ODA_CONVERTER_PATH` | `ODAFileConverter` 路径 | 用于 `dxf-to-dwg` 转换 |
| `AUTOCAD_CORE_CONSOLE` | `accoreconsole.exe` 路径 | 用于 `dxf-to-dwg` 转换 |
| `AUTOCAD_LOCALE` | `accoreconsole` 语言参数 | 如 `en-US` / `zh-CN`，未设置时不传 `/l` |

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
│   └── annotation_ergonomics.md      # GB/T 工程图标注与排版规范库
├── scripts/                          # 核心 Python 包 (gb_drawing_kit) 与 CLI 脚本
├── examples/                         # 正例/负例 Demo 及展示图 assets/
├── tests/                            # 回归测试集
├── pyproject.toml
├── requirements.txt
└── LICENSE
```

运行测试：

```bash
python -m unittest discover -s tests -v
```

---

## 开源协议与说明

采用 [MIT License](LICENSE) 开源；本仓库仅包含代码与规范文档，不含任何第三方商业字体（如 `simfang.ttf`）或标准原文文件。
