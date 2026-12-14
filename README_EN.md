<div align="center">

# GB Drawing Kit (`gb-drawing-kit`)

**Pure-Python GB/T Mechanical Engineering Drawing Generator & Automated PDF/DXF/Photo Auditor + AI Agent Skill**

[English](README_EN.md) · [简体中文](README.md) · [AI Skill Spec](SKILL.md) · [GB/T Ergonomics Guide](references/annotation_ergonomics.md)

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![License](https://img.shields.io/badge/License-MIT-green)
![Audit Rules](https://img.shields.io/badge/GB%2FT%20Audit%20Rules-64-orange)
![Agent Skill](https://img.shields.io/badge/AI%20Agent%20Skill-Ready-purple)

</div>

`gb-drawing-kit` is a pure-Python GB/T mechanical engineering drawing toolkit combining parametric vector drafting, cross-platform automated auditing, and a built-in AI Agent Skill.

---

## Visual Preview

| Parametric Vector Output (`ERROR = 0`) | Automated Audit Overlay (Red / Orange / Blue) |
| :---: | :---: |
| ![Worm Shaft GB/T Drawing Example](examples/assets/worm_drawing_preview.png) | ![Worm Shaft Annotated Audit Overlay](examples/assets/worm_audit_overlay_preview.png) |
| Single-call export to 1:1 vector PDF, 300 DPI PNG, and layered AutoCAD R2010 DXF (parameter table, broken-out section, keyway section & 5:1 detail) | Detects inverted roughness labels, text-line collisions, redundant detail leaders, dimension syntax errors, and datum suggestions (Red=ERROR / Orange=WARN / Blue=INFO) |

> Supports `--lang en` ([English overlay demo](examples/assets/audit_negative_overlay_en.png)) and `--lang both` bilingual labels.

---

## Features

### 1. Parametric GB/T Drawing Generator
- **Multi-Format Export**: `GBDrawingSheet.save(...)` exports 1:1 vector PDF (embedded Type42 fonts), 300 DPI PNG, and layered AutoCAD R2010 DXF (`OUTLINE`, `CENTER`, `DIM`, `HATCH`, `TEXT`, `FRAME`) in one call; `dxf-to-dwg` converts `.dwg` via local `ODAFileConverter` or AutoCAD `accoreconsole`.
- **Four Input Modes**:
  - **Parametric Templates**: Stepped shafts, blind threaded holes, keyways (`GB/T 1095-2003`), undercut details, gear/worm-wheel/spline/fastener/spring templates, parameter tables, parts lists, and `GB/T 1800.2-2020` tolerance lookups.
  - **DXF Underlay**: `dxf-summary` + `draw_dxf_underlay(...)` overlays GB/T annotations onto existing DXF drawings.
  - **Headless STEP Drafting**: `step-read-part` (optional `[step]` extra `cadquery-ocp`) extracts `.step`/`.stp` features and generates first-angle HLR projections and single-plane full sections (`project_section_hlr`).
  - **SolidWorks Read-Only Bridge (Windows)**: `sw-read-part` reads `.SLDPRT`/`.SLDASM` dimensions, features, and preview images (including `--active` for the active window) for offline drafting.
- **Self-Audit Loop**: `save(..., audit=True)` runs the GB/T rule suite on the generated drawing and outputs an audit report and overlay image.
- **Geometry Extension**: [scripts/gb_spatial_cutting.py](scripts/gb_spatial_cutting.py) uses `numpy` to compute convex-polyhedron cutter geometry via `GB/T 12204-1990` orthogonal reference planes and exports ISO 10303-21 STEP AP214 solids.

### 2. Cross-Platform Drawing Auditor (`gb-audit`)
- **64 GB/T Rules**: Covers `GB/T 1800.2-2020` limit deviation arithmetic, 40+ superseded standard years, hole/thread syntax, material/process consistency, closed dimension chains, GD&T and sectioning pairing/isolated hatch islands, plus text collisions/inversion, `30°` forbidden zones, roughness orientation, hatch angles, border overflows, and font embedding.
- **Vector + Raster Dual-Track Input**: Audits vector PDF/DXF files directly, or processes photos, screenshots, and scanned PDFs into 7 zoomed tiles (including a 90°-rotated strip for vertical tolerances), runs deterministic `--check-texts`/`--check-keyway` checks, renders `--issues-json`/`--overlay-out` boxes, and supports optional OpenAI-compatible `--vlm` review.
- **Engineering Outputs**: Supports `--lang zh|en|both`, `--strict` (non-zero exit on `ERROR`), `--json`, and `--annotate-dir`.

### 3. AI Agent Skill
- Includes [SKILL.md](SKILL.md) and [references/annotation_ergonomics.md](references/annotation_ergonomics.md) to give AI coding assistants GB/T layout rules and `dxf-summary` coordinate context for natural-language drafting and auditing.

---

## Software & Platform Compatibility

| Category | Supported Software / Formats | Workflow & Notes | OS |
| :--- | :--- | :--- | :--- |
| **SolidWorks** | `.SLDPRT` / `.SLDASM` (including active window) | `sw-read-part` extracts dimensions, features, and previews for offline drafting (optional `--export-step` HLR); compatible with `solidworks-automation` MCP | Windows (direct) / All (STEP) |
| **Mainstream 3D CAD** | UG (Siemens NX), Creo (Pro/E), CATIA, Inventor, Fusion, Solid Edge, ZW3D, CAXA 3D, GstarCAD 3D, FreeCAD, Onshape, Rhino, Build123d, CadQuery | Export `.step`/`.stp` for `step-read-part` headless HLR/section drafting, or export `.dxf`/`.pdf` for overlay and audit | Windows / macOS / Linux |
| **2D CAD & DWG** | AutoCAD, ZWCAD, GstarCAD, CAXA Drafting, BricsCAD, DraftSight, LibreCAD, QCAD | Outputs layered AutoCAD R2010 `.dxf` for downstream editing; `dxf-to-dwg` optionally converts `.dwg` via `ODAFileConverter` or `accoreconsole` | Windows / macOS / Linux |
| **Automated Audit (`gb-audit`)** | Vector `PDF` / `DXF` from any CAD, scanned `PDF`, images (`.png`, `.jpg`, `.jpeg`, `.webp`, `.bmp`, `.tif`, `.tiff`) | 64 rules, zoomed tile pre-checks, deterministic spec tables, and optional `--vlm` | Windows / macOS / Linux |

---

## Quick Start

### Installation

```bash
git clone https://github.com/zxc252257911-ui/gb-drawing-kit.git
cd gb-drawing-kit
python -m pip install -e .
```

Or install runtime dependencies directly:

```bash
python -m pip install -r requirements.txt
```

To enable headless STEP (`.step`/`.stp`) feature extraction and HLR projection, install the optional `[step]` extra (`cadquery-ocp`) in a Python 3.10–3.12 environment:

```bash
python -m pip install -e ".[step]"
```

> On Windows, base installation automatically installs `pywin32` to support `sw-read-part` for SolidWorks files.

### Option 1: Generate GB/T Drawings (Python API & Demo)

Run the stepped-shaft demo (outputs vector PDF, 300 DPI PNG, and layered DXF):

```bash
python examples/stepped_shaft_demo.py --out-dir examples/assets
```

Minimal Python API example with self-audit:

```python
from gb_drawing_kit import GBDrawingSheet, lookup_iso_tol

sheet = GBDrawingSheet("A3")
tb = sheet.draw_border_and_title_block(title="Drive Shaft", material="45", scale_text="1:1")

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
    audit_lang="en",
)
print(report["audit"]["summary"])
```

### Option 2: Audit Existing Drawings (CLI)

```bash
# Audit vector PDF/DXF and generate annotated overlay PNG
gb-audit path/to/drawing.pdf --lang en --annotate-dir audit_out

# Photo / screenshot / scanned PDF: generate zoomed tiles or run --vlm (requires GB_AUDIT_VLM_API_KEY or OPENAI_API_KEY)
gb-audit path/to/photo.png --tiles-dir audit_tiles --lang en
gb-audit path/to/photo.jpg --vlm --lang en

# Deterministically verify extracted tolerances & keyways (GB/T 1800.2 + GB/T 1095)
gb-audit --check-texts "2-M6-7H ↓18" "Φ25g6(-0.007/-0.020)" --sections A—A B—B --datums A B --check-keyway "d=25,b=8,h=21.5,tol=0.2" --lang en

# Bilingual output, strict CI gate, and JSON report
gb-audit path/to/drawing.pdf --lang both --strict --json

# Run negative audit demo
python examples/audit_negative_demo.py --out-dir examples/assets --lang all
```

### Option 3: Use as an AI Agent Skill

Run the built-in installer and health checker to install the skill into detected AI clients:

```bash
python -X utf8 scripts/install_skill.py --target auto --install-deps
python -X utf8 scripts/install_skill.py --check
```

| AI Client | Actual Skill Directory | Notes |
| :--- | :--- | :--- |
| **Doubao Desktop (Windows)** | `%LOCALAPPDATA%\Doubao\User Data\Default\.doubao\agent_mode\workspace\.user_skills\gb-drawing-kit` | Must be under `.user_skills/` (not `~/Doubao/skills/`); takes effect in new chats |
| **Antigravity** | `~/.gemini/config/skills/gb-drawing-kit` | Global auto-discovery directory |
| **Claude Code** | `~/.claude/skills/gb-drawing-kit` | Install via `--target claude` |
| **Codex** | `~/.codex/skills/gb-drawing-kit` | Install via `--target codex` |
| **Cursor** | `~/.cursor/skills/gb-drawing-kit` | Install via `--target cursor` or reference [SKILL.md](SKILL.md) |

For Windsurf, Trae, Cline, or Roo Code, reference [SKILL.md](SKILL.md) directly. Example prompts:
- **Generate**: *"Use `gb-drawing-kit` to draw an A3 stepped shaft engineering drawing (45 steel, Φ25k6 journal and keyway), export PDF/PNG/layered DXF, and self-audit until `ERROR=0`."*
- **Audit**: *"Use `gb-audit` to check this engineering drawing (photo or PDF/DXF) against current GB/T standards and output an annotated error overlay image with a fix list."*

---

## Environment Variables

| Variable | Purpose | Notes |
| :--- | :--- | :--- |
| `GB_DRAWING_FONT` | Primary drawing font path | Auto-detects `simfang.ttf` (Windows), `Songti.ttc` (macOS), and `FandolFang` / `Noto Serif CJK` (Linux) |
| `GB_STEP_PYTHON` | Python executable with `cadquery-ocp` | Used for `.step`/`.stp` headless HLR (Python 3.10–3.12 environment) |
| `GB_AUDIT_OVERLAY_FONT` | Annotation overlay font path | Falls back to system fonts (`msyh.ttc` / `PingFang.ttc` / `DejaVuSans.ttf`, etc.) |
| `ODA_CONVERTER_PATH` | `ODAFileConverter` path | Optional for `dxf-to-dwg` |
| `AUTOCAD_CORE_CONSOLE` | `accoreconsole` path | Optional for `dxf-to-dwg` |
| `AUTOCAD_LOCALE` | `accoreconsole` `/l` locale flag | Omitted unless explicitly set |

---

## Complete List of 64 Audit Rules

<details>
<summary>Expand all 64 rule codes (<code>--lang zh | en | both</code>)</summary>

| # | Code | English (`en`) | Chinese (`zh`) |
| :---: | :--- | :--- | :--- |
| 1 | `DATUM_SECTION_LETTER_COLLISION` | Datum-Section Letter Clash | 基准与剖视字母冲突 |
| 2 | `DENSE_HIDDEN_LINES` | Dense Hidden Lines | 虚线过密建议改剖视 |
| 3 | `DIM_30DEG_FORBIDDEN_ZONE` | 30° Forbidden Zone | 落入30°标注禁区 |
| 4 | `DIM_RADIAL_NOT_HORIZONTAL` | Non-Horizontal Radial Dim | 径向尺寸未水平引出 |
| 5 | `DIM_SYNTAX_ERROR` | Dimension Syntax Error | 尺寸语法错误 |
| 6 | `DXF_DUPLICATE_LINE` | DXF Duplicate Line | DXF重复图线 |
| 7 | `DXF_MISSING_CENTERLINE_LAYER` | DXF Missing Centerline Layer | DXF缺中心线层 |
| 8 | `DXF_SINGLE_LAYER` | DXF Single Layer | DXF未分层 |
| 9 | `DXF_TEXT_INVERTED` | DXF Inverted Text | DXF文字倒置 |
| 10 | `DXF_TEXT_OVERLAP` | DXF Text Overlap | DXF文字重叠 |
| 11 | `DXF_ZERO_LENGTH` | DXF Zero-Length Entity | DXF零长图元 |
| 12 | `EMPTY_PDF` | Empty PDF | 空PDF文件 |
| 13 | `EXCESSIVE_DIM_OFFSET` | Excessive Dim Offset | 标注距轮廓过远 |
| 14 | `FONT_GLYPH_MISSING` | Missing Font Glyph | 字体缺字/方框 |
| 15 | `FONT_NON_GB` | Non-GB Font | 未内嵌仿宋字体 |
| 16 | `GARBLED_TEXT` | Garbled Text | 疑似乱码字符 |
| 17 | `GDT_FORM_WITH_DATUM` | Form Tol With Datum | 形状公差错带基准 |
| 18 | `GDT_HIERARCHY_CONFLICT` | GD&T Hierarchy Conflict | 几何公差层级冲突 |
| 19 | `GDT_INVALID_DIAMETER_PREFIX` | Invalid Φ Prefix in GD&T | 几何公差误加Φ |
| 20 | `GDT_MISSING_DATUM` | GD&T Missing Datum | 几何公差缺基准 |
| 21 | `GDT_MISSING_DIAMETER_PREFIX` | GD&T Missing Φ Prefix | 几何公差漏加Φ |
| 22 | `GDT_UNDEFINED_DATUM` | Undefined Datum Ref | 引用未定义基准 |
| 23 | `GENERAL_ROUGHNESS_EMPTY` | Empty General Roughness | 集中粗糙度缺数值 |
| 24 | `GEOM_OUT_OF_BORDER` | Geometry Out of Border | 几何越出图框 |
| 25 | `HARDNESS_SYMBOL_OUTDATED` | Outdated Hardness Symbol | 硬度代号过时 |
| 26 | `HATCH_ANGLE` | Non-Standard Hatch Angle | 剖面线倾角不规范 |
| 27 | `HEAT_TREAT_CONFLICT` | Heat-Treatment Conflict | 热处理硬度矛盾 |
| 28 | `HOLE_THREAD_TOL_CONFUSED` | Hole-Thread Tol Confused | 光孔螺纹公差混用 |
| 29 | `ISO_TOL_VALUE_MISMATCH` | ISO Tol Value Mismatch | 公差带数值不符 |
| 30 | `LEADER_LINE_CROSSING` | Leader Line Crossing | 指引线交叉 |
| 31 | `LINETYPE_RATIO` | Linewidth Ratio Error | 粗细线宽比不符 |
| 32 | `MATERIAL_PROCESS_CONFLICT` | Material-Process Conflict | 材料与工艺矛盾 |
| 33 | `MISSING_CENTERLINE` | Missing Centerline | 缺少中心线 |
| 34 | `NON_MONOCHROME_LINE` | Non-Monochrome Line | 非单色图线 |
| 35 | `OUTDATED_GB_STANDARD` | Outdated GB Standard | 过时国标或连字符 |
| 36 | `OUT_OF_BORDER` | Text Out of Border | 文字越出图框 |
| 37 | `PARTS_LIST_MISMATCH` | Parts List Mismatch | 序号与明细栏不符 |
| 38 | `ROUGHNESS_EXTRA_PARAM_ALONE` | Aux Roughness Alone | 附加粗糙度参数单用 |
| 39 | `ROUGHNESS_MISSING_RA` | Missing Ra Parameter | 粗糙度漏写Ra |
| 40 | `ROUGHNESS_NOTE_AMBIGUOUS` | Ambiguous Roughness Note | 倒角粗糙度有歧义 |
| 41 | `ROUGHNESS_OLD_STANDARD` | Outdated Roughness Note | 旧版“其余”注法 |
| 42 | `ROUGHNESS_SYMBOL_INVERTED` | Inverted Roughness Symbol | 粗糙度符号倒置 |
| 43 | `ROUGHNESS_TEXT_ABOVE_SHELF` | Roughness Text Misplaced | 粗糙度字位颠倒 |
| 44 | `SECTION_UNPAIRED_LABEL` | Unpaired Section Label | 剖切标号未配对 |
| 45 | `SHEET_UNDERUTILIZED` | Sheet Underutilized | 图幅占空比过低 |
| 46 | `TEXT_CROWDING` | Text Crowding | 标注文字过密 |
| 47 | `TEXT_INVERTED` | Inverted Text | 文字方向倒置 |
| 48 | `TEXT_LINE_COLLISION` | Text-Line Collision | 文字压线 |
| 49 | `TEXT_OVERLAP` | Text Overlap | 文字重叠 |
| 50 | `THREAD_DEPTH_CONFLICT` | Thread Depth Conflict | 螺纹与底孔深度冲突 |
| 51 | `THREAD_MISSING_TOL_ZONE` | Thread Missing Tol Zone | 螺纹漏标公差带 |
| 52 | `TOLERANCE_ORDER_ERROR` | Tolerance Order Error | 上下偏差顺序错误 |
| 53 | `IMAGE_LOW_RESOLUTION` | Low Image Resolution | 图片分辨率偏低 |
| 54 | `IMAGE_BLURRY_OR_LOW_CONTRAST` | Blurry or Low Contrast | 图片模糊或对比度低 |
| 55 | `IMAGE_COLOR_OR_PHOTO_CAST` | Color Cast / Photo Background | 含彩色或拍照底色 |
| 56 | `KEYWAY_SPEC_MISMATCH` | Keyway Spec Mismatch | 键槽尺寸或公差不符 |
| 57 | `RASTER_INPUT_NEEDS_VISUAL_AUDIT` | Raster Hybrid Audit Mode | 位图转入混合审图 |
| 58 | `PROJECTION_SYMBOL_ERROR` | Wrong Projection Symbol | 投影符号方向错误 |
| 59 | `FLOATING_DIM_TEXT` | Floating Dimension Text | 尺寸数字悬空脱离 |
| 60 | `GDT_ARROW_PARALLEL_TO_SURFACE` | GD&T Arrow Parallel to Surface | 公差箭头平行于表面 |
| 61 | `GDT_LEADER_INVALID_SIDE` | Invalid GD&T Leader Exit Side | 公差框指引线出边错误 |
| 62 | `ROUGHNESS_LINE_COLLISION` | Roughness Symbol Collision | 粗糙度符号压线碰撞 |
| 63 | `CLOSED_DIM_CHAIN` | Closed Dimension Chain | 存在封闭尺寸链 |
| 64 | `SECTION_ISOLATED_HATCH_ISLAND` | Isolated Section Hatch Island | 剖面块悬空分离 |

</details>

---

## Repository Structure & Tests

```text
gb-drawing-kit/
├── SKILL.md                          # AI Agent Skill entry point
├── references/
│   └── annotation_ergonomics.md      # GB/T annotation & layout guidelines
├── scripts/                          # Core Python package (gb_drawing_kit) & CLI scripts
├── examples/                         # Runnable demos and preview assets/
├── tests/                            # Regression test suite
├── pyproject.toml
├── requirements.txt
└── LICENSE
```

Run tests:

```bash
python -m unittest discover -s tests -v
```

---

## License & Notice

Released under the [MIT License](LICENSE). This repository contains code and documentation only, with no third-party proprietary fonts or official standard documents included.
