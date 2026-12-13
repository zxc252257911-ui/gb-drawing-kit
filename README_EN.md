<div align="center">

# GB Drawing Kit (`gb-drawing-kit`)

**Pure-Python GB/T Mechanical Engineering Drawing Generator & Automated PDF/DXF/Photo Auditor + AI Agent Skill**

[English](README_EN.md) · [简体中文](README.md) · [AI Skill Spec](SKILL.md) · [GB/T Ergonomics Guide](references/annotation_ergonomics.md)

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![License](https://img.shields.io/badge/License-MIT-green)
![Audit Rules](https://img.shields.io/badge/GB%2FT%20Audit%20Rules-64-orange)
![Agent Skill](https://img.shields.io/badge/AI%20Agent%20Skill-Ready-purple)

</div>

`gb-drawing-kit` is a mechanical engineering drawing toolkit for Chinese GB/T standards. It provides both a **parametric 1:1 vector PDF / layered DXF / DWG drawing engine** and a **CAD-agnostic automated auditor** (for vector PDF/DXF exports as well as photos, CAD screenshots, and scanned PDFs), packaged with a drop-in **AI Agent Skill** with zero commercial CAD license dependencies.

---

## Visual Preview

| Parametric Vector Output (`ERROR = 0`) | Automated Audit Overlay (Red / Orange / Blue) |
| :---: | :---: |
| ![Worm Shaft GB/T Drawing Example](examples/assets/worm_drawing_preview.png) | ![Worm Shaft Annotated Audit Overlay](examples/assets/worm_audit_overlay_preview.png) |
| Pure-Python single-call export to Type42 vector PDF, 300 DPI PNG, and layered AutoCAD R2010 DXF (parameter table, broken-out section, keyway section & 5:1 detail) | Detects inverted roughness labels, text-line collisions, redundant detail leaders, dimension syntax errors, and datum refinements (Red=ERROR / Orange=WARN / Blue=INFO) |

> Need English or side-by-side labels? Pass `--lang en` (see [English overlay demo](examples/assets/audit_negative_overlay_en.png)) or `--lang both`.

---

## Features

### 1. Parametric GB/T Drawing Engine
- **Single-Call Multi-Format Export**: `GBDrawingSheet.save(...)` exports infinitely scalable **1:1 vector PDF** (with embedded Type42 fonts), **300 DPI PNG**, and strictly layered **AutoCAD R2010 DXF** (`OUTLINE`, `CENTER`, `DIM`, `HATCH`, `TEXT`, `FRAME`). `dxf-to-dwg` discovers local `ODAFileConverter` or AutoCAD `accoreconsole` for headless `.dwg` conversion and falls back cleanly to standard DXF when absent.
- **Four Decoupled Input Modes & Orthogonal Outputs**: Routes strictly by input format: (1) On Windows with SolidWorks, `sw-read-part` extracts `.SLDPRT`/`.SLDASM` dimensions, B-Rep faces, and preview images for direct offline drafting (**zero OCP dependency by default**; optional `--export-step` HLR handoff when Python 3.10–3.12 OCP is available); (2) For `.step`/`.stp` inputs, `step-read-part` (optional `[step]` extra `cadquery-ocp`) extracts 3D B-Rep features, first-angle HLR DXF underlays (`project_shape_hlr`), and single-plane full-section HLR with `hatch_loops` (`project_section_hlr`); (3) For `.dxf` underlays, `dxf-summary` + `draw_dxf_underlay(...)` adds GB/T annotations; (4) Pure-parameter drafting uses built-in templates (stepped shafts, blind threaded holes, keyways per `GB/T 1095-2003`, undercut details, spur/bevel/worm-wheel/spline/fastener/spring templates, gear/worm/sprocket/ratchet tables, parts lists, and `GB/T 1800.2-2020` tolerances). Outputs default to vector `.pdf` + 300 DPI `.png` + layered `.dxf`, with optional headless `.dwg` conversion (`dxf-to-dwg`).
- **Built-In Self-Audit Loop**: Passing `save(..., audit=True)` automatically runs the GB/T rule suite on the generated sheet and exports a diagnostic report and visual overlay.
- **Bonus Geometry Kernel**: [scripts/gb_spatial_cutting.py](scripts/gb_spatial_cutting.py) uses only `numpy` to compute exact convex-polyhedron B-Rep cutter geometry via `GB/T 12204-1990` orthogonal reference planes and exports **ISO 10303-21 STEP AP214** (`MANIFOLD_SOLID_BREP`) files.

### 2. CAD-Agnostic GB/T Drawing Auditor (`gb-audit`)
- **Vector PDF / DXF + Hybrid Raster Auditing**: Works offline on exports from **SolidWorks, UG (Siemens NX), Creo, CATIA, Inventor, AutoCAD, ZWCAD, GstarCAD, CAXA, or FreeCAD** across **64** total rules (offline vector checks + raster quality, deterministic table checks, and visual/VLM overlay rules): `GB/T 1800.2-2020` limit deviation arithmetic, 40+ superseded standard years, `4-Φ10` vs `4×Φ10`, plain-hole vs thread tolerances, `HBW` hardness, wrought-steel vs casting conflicts, collinear closed dimension chains (`CLOSED_DIM_CHAIN`), GD&T & sectioning consistency (no datums on form tolerances, `Φ` prefix rules, undefined datum refs, hierarchy, datum/section letter clashes, bidirectional section-label pairing `SECTION_UNPAIRED_LABEL`, isolated hatched island detection `SECTION_ISOLATED_HATCH_ISLAND`), and layout collisions (text overlap, text-line collision, upside-down text, `30°` forbidden zone, 60° roughness V-symbols, hatch angles, border overflows, and missing font glyphs).
- **Dual-Track Photo, Screenshot & Scanned PDF Support**: Accepts `.png`/`.jpg`/`.webp` photos, screenshots, and image-only PDFs—running image quality pre-checks, generating 7 zoomed audit tiles (`--tiles-dir`, including a 90°-rotated strip for vertical tolerances), verifying specs deterministically via `--check-texts`/`--check-keyway`, rendering non-overlapping red/orange/blue boxes via `--issues-json`/`--overlay-out`, or running optional OpenAI-compatible `--vlm` inspection.
- **CI & Bilingual Ready**: Supports `--lang zh|en|both`, `--strict` (non-zero exit on `ERROR`), `--json`, and `--annotate-dir`.

### 3. AI Agent Skill & GB/T Ergonomics Ruleset
- **Drop-In Skill Definition**: Includes [SKILL.md](SKILL.md) and [references/annotation_ergonomics.md](references/annotation_ergonomics.md) for **Claude Code, Cursor, Codex, and Antigravity**, injecting GB/T layout and annotation constraints into agent context while pairing with `dxf-summary` to prevent coordinate hallucination.
- **No-Code Usage in 3 Steps**:
  1. Clone this repository and install dependencies (`python -m pip install -e .` or `python -m pip install -r requirements.txt`);
  2. Open this directory in any Skill-enabled AI coding assistant (or reference [SKILL.md](SKILL.md) in chat);
  3. Drive drawing generation or auditing in plain language, for example:
     - **Generate**: *"Use `gb-drawing-kit` to draw an A3 stepped shaft engineering drawing (45 steel, Φ25k6 journal and keyway), export PDF/PNG/layered DXF, and self-audit until `ERROR=0`."*
     - **Audit**: *"Use `gb-audit` to check this engineering drawing (photo or PDF/DXF) against current GB/T standards and output an annotated error overlay image with a fix list."*

---

## Supported Software & Ecosystem Compatibility

`gb-drawing-kit` is built on an **upstream neutral-exchange (STEP / DXF / PDF / image) + offline GB/T drafting & 64-rule auditing** architecture. It requires zero commercial CAD licenses or desktop GUI automation and interoperates cleanly with mainstream 3D and 2D CAD suites.

### 3D CAD Compatibility (3D MCAD)

| Software / Platform | Integration Level | Drafting & Auditing Workflow | Supported OS |
| :--- | :--- | :--- | :--- |
| **SolidWorks** | **Native Read-Only Bridge + Offline Drafting** | Built-in `sw-read-part` reads `.SLDPRT` / `.SLDASM` directly (including `--active` for the open window) and drafts offline via `GBDrawingSheet` **without OCP** (optional `--export-step` HLR only for complex helical/freeform parts when OCP is present); also compatible with `solidworks-automation` MCP | Windows (native) / Cross-platform (STEP) |
| **UG / Siemens NX** | **Seamless Neutral Exchange** | Export `.step` / `.stp` (STEP214) → `step-read-part` headless HLR & single-plane full sectioning; export `PDF` / `DXF` from NX Drafting → `gb-audit` | Windows / macOS / Linux |
| **PTC Creo (Pro/E), CATIA, Autodesk Inventor, Fusion, Solid Edge** | **Seamless Neutral Exchange** | Export `.step` / `.stp` (AP203 / AP214 / AP242) for headless drafting, or export `DXF` underlays / `PDF` drawings for overlay and audit | Windows / macOS / Linux |
| **ZWCAD 3D (ZW3D), CAXA 3D, GstarCAD 3D** | **Seamless Neutral Exchange** | Export `.step` / `.stp`, `.dxf`, or `.pdf` for offline GB/T drafting and 64-rule auditing | Windows / macOS / Linux |
| **FreeCAD, Onshape, Rhino, Build123d, CadQuery** | **Seamless Neutral Exchange** | Export `.step` / `.stp` or `.dxf` for headless HLR drafting and GB/T auditing | Windows / macOS / Linux |

### 2D CAD, Headless DWG Converters & Cross-Platform Auditing

| Category | Supported Software / Inputs | Capabilities |
| :--- | :--- | :--- |
| **2D CAD Authoring & DXF Underlay** | AutoCAD, ZWCAD, GstarCAD, CAXA Drafting, BricsCAD, DraftSight, LibreCAD, QCAD | Output strictly layered AutoCAD R2010 `.dxf` (and optional `.dwg`) ready for downstream editing; incoming `.dxf` files can also be annotated via `dxf-summary` + `draw_dxf_underlay` |
| **Headless DWG Converters (Optional)** | ODA File Converter (free, cross-platform), AutoCAD Core Console (`accoreconsole`) | `dxf-to-dwg` auto-discovers converters for silent `.dwg` export and falls back cleanly to standard DXF when absent |
| **Cross-Platform Auditing (`gb-audit`)** | Vector `PDF` / `DXF` from any CAD, scanned `PDF`, photos & CAD screenshots (`.png`, `.jpg`, `.jpeg`, `.webp`, `.bmp`, `.tif`, `.tiff`) | Zero commercial CAD dependencies; 64 GB/T rules, 7 zoomed inspection tiles (with 90°-rotated vertical tolerance strip), deterministic spec tables, and optional OpenAI-compatible `--vlm` |

### AI Agent Clients & Runtime Platforms

| Dimension | Supported Targets | Notes |
| :--- | :--- | :--- |
| **One-Click Skill Installer (`install_skill.py`)** | Antigravity, Claude Code, Codex, Cursor, Doubao Desktop (Windows) | Run `python -X utf8 scripts/install_skill.py --target auto --install-deps` and `--check` |
| **Other AI Coding Assistants & Pure Python** | Windsurf, Trae, Cline, Roo Code, or any Python 3.10+ environment | Reference [SKILL.md](SKILL.md) directly, or invoke the CLI tools (`gb-audit`, `step-read-part`) and Python API |
| **Operating Systems** | Windows / macOS / Linux | Identical core drafting and audit behavior cross-platform; Python 3.10–3.12 recommended for `[step]` (`cadquery-ocp`); native SolidWorks read-only bridge is Windows-only |

> **Scope Boundary**: `gb-drawing-kit` does not mutate commercial CAD native drawing trees (such as `.SLDDRW` or native NX/Creo drawing sheets). Instead, it delivers clean 1:1 vector PDFs, 300 DPI PNGs, and layered DXF/DWG files alongside CAD-agnostic auditing. Contributions adding native read-only bridges for UG (NX) or Creo (modeled after [scripts/sw_read_part.py](scripts/sw_read_part.py)) are welcome via PR.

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

To enable cross-platform headless STEP (`.step`/`.stp`) feature extraction and first-angle HLR DXF underlay export, install the optional `[step]` extra (`cadquery-ocp`) inside a Python 3.10–3.12 virtual environment:

```bash
python -m pip install -e ".[step]"
```

> Always prefer `python -m pip` over bare `pip` so packages are installed into the exact Python interpreter used by your agent runtime. On Windows, the base install command automatically installs `pywin32` (skipped on macOS/Linux), enabling zero-MCP and zero-OCP `.SLDPRT`/`.SLDASM` extraction via `sw-read-part --check-env`, `sw-read-part --active`, or `scripts/sw_read_part.py <part.SLDPRT>` for direct offline drafting (optional `--export-step` + `step-read-part` only when complex helical/freeform features exist and a Python 3.10–3.12 OCP environment is already ready). Without SolidWorks, workflows fall back cleanly to STEP HLR drafting, DXF overlay, parametric drafting, and drawing auditing.

### Option 1: Generate GB/T Engineering Drawings (Python API & Demo)

Run the bundled stepped-shaft demo (exports vector PDF, 300 DPI PNG, and layered DXF):

```bash
python examples/stepped_shaft_demo.py --out-dir examples/assets
```

Minimal Python API example with automated self-audit:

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

### Option 2: Audit Existing Drawings (PDF / DXF / Photo CLI)

```bash
# Audit vector PDF/DXF with English labels and generate visual overlay PNG
gb-audit path/to/drawing.pdf --lang en --annotate-dir audit_out

# Photo / CAD screenshot / scanned PDF: generate 7 zoomed audit tiles or run --vlm
gb-audit path/to/photo.png --tiles-dir audit_tiles --lang en
gb-audit path/to/photo.jpg --vlm --lang en

# Deterministically verify extracted tolerances & keyways from a photo
gb-audit --check-texts "2-M6-7H ↓18" "Φ25g6(-0.007/-0.020)" --sections A—A B—B --datums A B --check-keyway "d=25,b=8,h=21.5,tol=0.2" --lang en

# Strict CI gate + JSON output
gb-audit path/to/drawing.pdf --lang en --strict --json

# Run bundled negative audit demo
python examples/audit_negative_demo.py --out-dir examples/assets --lang all
```

### Option 3: Use as an AI Agent Skill

Run the bundled cross-client installer and health checker to copy the skill into the exact directory your AI client scans (and verify Python dependencies):

```bash
python -X utf8 scripts/install_skill.py --target auto --install-deps
python -X utf8 scripts/install_skill.py --check
```

| AI Client | Actual Skill Directory | Notes |
| :--- | :--- | :--- |
| **Doubao Desktop (Windows)** | `%LOCALAPPDATA%\Doubao\User Data\Default\.doubao\agent_mode\workspace\.user_skills\gb-drawing-kit` | **Do not** place under `~/Doubao/skills/`; new chats only auto-discover `.user_skills/` |
| **Antigravity** | `~/.gemini/config/skills/gb-drawing-kit` | Global skills directory |
| **Claude Code** | `~/.claude/skills/gb-drawing-kit` | Install via `--target claude` |
| **Codex** | `~/.codex/skills/gb-drawing-kit` | Install via `--target codex` |
| **Cursor** | `~/.cursor/skills/gb-drawing-kit` | Install via `--target cursor` or reference [SKILL.md](SKILL.md) |

---

## Cross-Platform Fonts & Optional Converters

| Env Variable | Purpose | Notes |
| :--- | :--- | :--- |
| `GB_DRAWING_FONT` | Override primary drawing font path | Auto-detects `simfang.ttf` on Windows, `Songti.ttc` on macOS, and `FandolFang` / `Noto Serif CJK` / `fc-match` on Linux |
| `GB_STEP_PYTHON` | Point to a Python 3.10–3.12 executable with `cadquery-ocp` | Only needed for `.step`/`.stp` mode when the default Python is 3.13/3.14 or lacks OCP |
| `GB_AUDIT_OVERLAY_FONT` | Override annotation overlay label font | Falls back across Windows/macOS/Linux system fonts or Pillow default |
| `ODA_CONVERTER_PATH` | Path to `ODAFileConverter` | Optional for headless `.dwg` conversion |
| `AUTOCAD_CORE_CONSOLE` | Path to `accoreconsole` | Optional for headless `.dwg` conversion |
| `AUTOCAD_LOCALE` | Optional `/l` locale flag for AutoCAD | Omitted by default unless explicitly configured |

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

## Testing & Compliance Notice

Run the regression suite:

```bash
python -m unittest discover -s tests -v
```

- **Standards Notice**: This project implements geometric, typographic, and arithmetic validation rules based on public engineering-drawing conventions. It **does not distribute any official GB/T standard PDFs, commercial drawing atlases, or proprietary font binaries**.
- Released under the [MIT License](LICENSE).
