<div align="center">

# GB Drawing Kit (`gb-drawing-kit`)

**Automated GB/T Mechanical Engineering Drawing Auditor (PDF/DXF Linter) + Pure-Python Vector PDF/DXF Generator & AI Agent Skill**

[English](README_EN.md) · [简体中文](README.md) · [AI Skill Spec](SKILL.md) · [GB/T Ergonomics Guide](references/annotation_ergonomics.md)

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![License](https://img.shields.io/badge/License-MIT-green)
![Audit Rules](https://img.shields.io/badge/GB%2FT%20Audit%20Rules-58-orange)
![Agent Skill](https://img.shields.io/badge/AI%20Agent%20Skill-Ready-purple)

</div>

Drop any engineering drawing **PDF or DXF** exported from **SolidWorks, AutoCAD, CAXA, ZWCAD, Creo, or FreeCAD** into `gb-audit` to detect **58 categories of Chinese GB/T standard violations and layout collisions**—complete with non-overlapping bilingual visual overlay PNGs. For **photos, CAD screenshots, and scanned PDFs**, `gb-audit` automatically runs image quality pre-checks, exports 7 zoomed tiles (including a 90°-rotated strip for vertical tolerances), verifies extracted specs deterministically, and draws visual red/orange/blue error boxes directly on the raster drawing via `--issues-json`/`--overlay-out` or optional `--vlm`. Also ships a pure-Python 1:1 parametric vector drawing & layered DXF/DWG engine.

---

## Visual Preview

| Automated Audit Overlay (`--lang en`) | Parametric Vector Output (`ERROR = 0`) |
| :---: | :---: |
| ![English Audit Overlay Example](examples/assets/audit_negative_overlay_en.png) | ![Stepped Shaft Drawing Example](examples/assets/stepped_shaft_demo.png) |
| Flags outdated GB/T years, `4-Φ10`, mismatched ISO limit deviations, missing `Ra`, `HB` vs `HBW`, and steel/casting note conflicts | Pure-Python single-call export to Type42 vector PDF, 300 DPI PNG, and layered AutoCAD R2010 DXF |

> Need Chinese or side-by-side labels? Pass `--lang zh` (see [Chinese overlay](examples/assets/audit_negative_overlay_zh.png)) or `--lang both`.

---

## Why `gb-drawing-kit`?

### 1. CAD-Agnostic GB/T Drawing Linter (`gb-audit`)
No proprietary CAD seat required—works on any exported **PDF or DXF**:
- **Current GB/T Standard Checks**: Validates `GB/T 1800.2-2020` ISO tolerance limit deviations, 40+ superseded standard years, legacy `4-Φ10` vs `4×Φ10`, plain-hole vs thread tolerance syntax, `HBW` hardness, and wrought-steel vs casting process conflicts.
- **Geometry & Layout Collision Checks**: Detects text overlap, text-line collisions, upside-down text, text in the upper-left `30°` forbidden zone, inverted 60° roughness V-symbols, missing `Ra`/`Rz`, hatch angles, border overflows, and missing font glyphs.
- **GD&T Consistency**: Rejects datums on form tolerances, enforces `Φ` prefixes where cylindrical zones apply, catches undefined datum letters, checks tolerance hierarchy, and flags datum/section letter collisions.
- **Bilingual CLI & CI Ready**: Supports `--lang zh|en|both`, `--strict` (non-zero exit on `ERROR`), `--json`, and `--annotate-dir`.
- **Dual-Track Raster & Scanned PDF Support**: Accepts `.png`/`.jpg`/`.webp` screenshots, camera photos, and image-only PDFs—generating 7 zoomed tiles (`--tiles-dir`), deterministic `--check-texts`/`--check-keyway` lookup verification, and optional OpenAI-compatible `--vlm` inspection with zero heavy OCR dependencies.

### 2. Drop-in AI Agent Skill + GB/T Annotation Ruleset
Includes [SKILL.md](SKILL.md) and [references/annotation_ergonomics.md](references/annotation_ergonomics.md) for **Claude Code, Cursor, Codex, and Antigravity**, paired with `dxf-summary` to extract view clusters and anchor coordinates from existing DXF files without flooding LLM context.

### 3. Pure-Python 1:1 Vector PDF & Layered DXF/DWG Engine
- **Single-Call Multi-Format Export**: `GBDrawingSheet.save(...)` exports infinitely scalable vector PDF, 300 DPI PNG, and layered AutoCAD R2010 DXF (`OUTLINE`, `CENTER`, `DIM`, `HATCH`, `TEXT`, `FRAME`).
- **Built-in Templates & Tables**: Stepped shafts, blind threaded holes, keyway sections (`GB/T 1095-2003`), undercut detail views, spur/helical/bevel/worm/sprocket/ratchet gear tables, assembly parts lists, and `GB/T 1800.2-2020` lookup.
- **Headless DWG Bridge**: `dxf-to-dwg` discovers `ODAFileConverter` or AutoCAD `accoreconsole` via `ODA_CONVERTER_PATH`, `AUTOCAD_CORE_CONSOLE`, `PATH`, and standard install dirs (optional `AUTOCAD_LOCALE`), falling back cleanly to standard DXF when absent.

### 4. Bonus: Pure-NumPy Oblique Cutting Tool STEP AP214 Generator
[scripts/gb_spatial_cutting.py](scripts/gb_spatial_cutting.py) builds exact convex-polyhedron B-Rep cutter geometry via `GB/T 12204-1990` orthogonal reference planes using only `numpy` and writes **ISO 10303-21 STEP AP214** (`MANIFOLD_SOLID_BREP`) files with zero heavy CAD kernel dependencies.

---

## Quick Start

### Installation

```bash
git clone https://github.com/zxc252257911-ui/gb-drawing-kit.git
cd gb-drawing-kit
pip install -e .
```

Or install runtime dependencies directly:

```bash
pip install -r requirements.txt
```

### Run the Linter in 10 Seconds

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

# Run bundled positive & negative demos
python examples/stepped_shaft_demo.py --out-dir examples/assets
python examples/audit_negative_demo.py --out-dir examples/assets --lang all
```

---

## Cross-Platform Fonts & Optional Converters

| Env Variable | Purpose | Notes |
| :--- | :--- | :--- |
| `GB_DRAWING_FONT` | Override primary drawing font path | Auto-detects `simfang.ttf` on Windows, `Songti.ttc` on macOS, and `FandolFang` / `Noto Serif CJK` / `fc-match` on Linux |
| `GB_AUDIT_OVERLAY_FONT` | Override annotation overlay label font | Falls back across Windows/macOS/Linux system fonts or Pillow default |
| `ODA_CONVERTER_PATH` | Path to `ODAFileConverter` | Optional for headless `.dwg` conversion |
| `AUTOCAD_CORE_CONSOLE` | Path to `accoreconsole` | Optional for headless `.dwg` conversion |
| `AUTOCAD_LOCALE` | Optional `/l` locale flag for AutoCAD | Omitted by default unless explicitly configured |

---

## Complete List of 58 Audit Rules

<details>
<summary>Expand all 58 rule codes (<code>--lang zh | en | both</code>)</summary>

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

</details>

---

## Testing & Compliance Notice

Run the regression suite:

```bash
python -m unittest discover -s tests -v
```

- **Standards Notice**: This project implements geometric, typographic, and arithmetic validation rules based on public engineering-drawing conventions. It **does not distribute any official GB/T standard PDFs, commercial drawing atlases, or proprietary font binaries**.
- Released under the [MIT License](LICENSE).
