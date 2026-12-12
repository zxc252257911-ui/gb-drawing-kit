<div align="center">

# GB Drawing Kit (`gb-drawing-kit`)

**国标（GB/T）机械工程图自动审图 Linter + 纯 Python 1:1 矢量出图 / 分层 DXF 引擎 + AI Agent Skill**

[简体中文](README.md) · [English](README_EN.md) · [AI Skill 定义](SKILL.md) · [GB/T 规范库](references/annotation_ergonomics.md)

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![License](https://img.shields.io/badge/License-MIT-green)
![Audit Rules](https://img.shields.io/badge/GB%2FT%20Audit%20Rules-58-orange)
![Agent Skill](https://img.shields.io/badge/AI%20Agent%20Skill-Ready-purple)

</div>

把 **SolidWorks / AutoCAD / CAXA / 中望 CAD / Creo / FreeCAD** 导出的工程图 **PDF 或 DXF** 丢进去，一行命令自动查出 **58 类现行国标错误与图面碰撞**，输出带防重叠中/英红橙蓝框的整改批注图；遇到**手机拍的纸质图纸、CAD 截图或扫描件 PDF**，也能自动切出高清放大切片（含 90° 旋正的竖排公差带）并联动 AI 视觉 + Python 确定性查表，直接输出**红橙蓝框错误标注图**，实现「拍照即审」。同时自带纯 Python 1:1 国标矢量出图与同构分层 DXF/DWG 引擎，以及开箱即用的 **Agent Skill**。

---

## 视觉效果对比

| 负例自动审图（红/橙框中文批注叠加） | 正例参数化出图（`ERROR = 0` 矢量成品） |
| :---: | :---: |
| ![中文红框审图批注示例](examples/assets/audit_negative_overlay_zh.png) | ![阶梯轴国标工程图示例](examples/assets/stepped_shaft_demo.png) |
| 一行命令检出过时国标、`4-Φ10`、公差带算错、`Ra` 漏写、硬度符号过时与材料工艺矛盾 | 纯 Python 一次输出矢量 PDF、300DPI PNG 与严格分层的 AutoCAD R2010 DXF |

> 英文终端 / 海外协作场景可切换 `--lang en`（查看 [英文批注图](examples/assets/audit_negative_overlay_en.png)）或 `--lang both` 中英双语输出。

---

## 核心卖点（从 10 秒上手到深度定制）

### 1. 跨 CAD 平台「国标工程图自动审图 Linter」（`gb-audit`）
无需安装商业 CAD、无需改画图习惯，只要能导出 **PDF 或 DXF** 即可全离线批量体检（适用于企业标准化审查、机械课设/毕设自查与 CI 卡口）：
- **现行国标校验**：覆盖 `GB/T 1800.2-2020` 公差带极限偏差数值核对、40+ 条已废止旧标准代号、`4-Φ10` → `4×Φ10`、光孔/螺纹公差带混用、布氏硬度 `HBW`、材料牌号与铸件/热处理工艺自洽性；
- **几何与图面碰撞**：文字压线/重叠/倒置、落入左上方 `30°` 标注禁区、60° 表面粗糙度符号几何方向与 `Ra` 校验、剖面线倾角、图框越界、仿宋字体内嵌与缺字 `.notdef` 检查；
- **GD&T 逻辑闭环**：纯形状公差禁止带基准、同轴度 `Φ` 前缀检查、未定义基准引用、公差层级协调与基准/剖视字母重名冲突；
- **双语批注图与 CI 输出**：支持 `--lang zh|en|both`、`--strict`（存在 `ERROR` 返回非零退出码）、`--json` 结构化报告与 `--annotate-dir` 生成带防重叠红/橙/蓝标框的 PNG。
- **双轨图片 / 拍照 / 扫描件闭环**：传入 `.png`/`.jpg`/`.webp` 或无矢量文字的扫描件 PDF 时不再报错退出，自动转为高清切片模式（含 90° 旋正竖排公差条带）+ 离线画质预检 + `--check-texts`/`--check-keyway` 确定性查表 + `--issues-json` / `--overlay-out` 红橙蓝框错图绘制，也支持 `--vlm`（任意 OpenAI 兼容多模态接口，零新增重依赖）命令行一键审照片并出批注图。

### 2. 即插即用的 AI Agent Skill + 现行 GB/T 规范库
仓库根目录自带 [SKILL.md](SKILL.md) 与 [references/annotation_ergonomics.md](references/annotation_ergonomics.md)，可直接挂载至 **Claude Code / Cursor / Codex / Antigravity** 等支持 Agent Skill 的编码助手：
- 将现行国标布局铁律与公差/GD&T/粗糙度规则直接注入 Agent 上下文；
- 配合 `scripts/dxf_summary.py` 提取已有 DXF 的视图聚类与关键几何坐标，避免大模型手算坐标产生幻觉。

### 3. 纯 Python 1:1 矢量出图 + 同构分层 DXF / DWG 引擎
- **同构三件套输出**：调用 `GBDrawingSheet.save(...)` 一次同步生成无限缩放 **矢量 PDF**（Type42 内嵌字体）、**300DPI PNG** 与严格分层（`OUTLINE` / `CENTER` / `DIM` / `HATCH` / `TEXT` / `FRAME`）的 **AutoCAD R2010 DXF**；
- **内置常用国标查表与参数化模板**：阶梯轴、盲螺孔局部剖、平键/轮毂键槽（`GB/T 1095-2003`）、砂轮越程槽放大图、直齿/斜齿/锥齿轮/蜗轮蜗杆/链轮/棘轮参数表、装配图明细栏与零件序号、`GB/T 1800.2-2020` 公差查表；
- **无头 DWG 转换桥接**：`dxf_to_dwg.py` 自动探测本机 `ODAFileConverter` 或 AutoCAD `accoreconsole`（支持 `ODA_CONVERTER_PATH` / `AUTOCAD_CORE_CONSOLE` / `AUTOCAD_LOCALE`），未安装时安全保留标准 DXF，不干扰既有 CAD 会话。

### 4. Bonus：纯 NumPy 车刀空间斜切 STEP AP214 解析建模
[scripts/gb_spatial_cutting.py](scripts/gb_spatial_cutting.py) 不依赖 FreeCAD / OpenCASCADE 等重型 CAD 内核，仅用 `numpy` 按 `GB/T 12204-1990` 正交平面参考系（主/副偏角、正交前角/后角、刃倾角）执行三维凸多面体半空间斜切，并直接导出标准 **ISO 10303-21 STEP AP214**（`MANIFOLD_SOLID_BREP`）实体。

---

## 快速开始

### 安装

```bash
git clone https://github.com/zxc252257911-ui/gb-drawing-kit.git
cd gb-drawing-kit
pip install -e .
```

> 或直接克隆后安装依赖运行脚本：
> ```bash
> pip install -r requirements.txt
> ```

### 10 秒体验双轨国标审图 CLI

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

# 5. 运行仓库自带正/负例 Demo
python examples/stepped_shaft_demo.py --out-dir examples/assets
python examples/audit_negative_demo.py --out-dir examples/assets --lang all
```

### Python 编程出图 + 自动审图最小示例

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

---

## 跨平台字体与外部工具配置

| 变量名 | 用途 | 跨平台说明 |
| :--- | :--- | :--- |
| `GB_DRAWING_FONT` | 指定主出图字体文件路径 | Windows 默认自动探测 `simfang.ttf`；Linux 建议安装 `fonts-noto-cjk` 或开源 `FandolFang`，macOS 自动探测 `Songti.ttc` |
| `GB_AUDIT_OVERLAY_FONT` | 指定批注框文字字体 | 默认按系统自动回退（Windows `msyh.ttc` / macOS `PingFang.ttc` / Linux `DejaVuSans.ttf` 或 CJK 字体） |
| `ODA_CONVERTER_PATH` | 指定 `ODAFileConverter` 路径 | 用于 `dxf-to-dwg` 无头转换（可选） |
| `AUTOCAD_CORE_CONSOLE` | 指定 `accoreconsole.exe` 路径 | 用于 `dxf-to-dwg` 无头转换（可选） |
| `AUTOCAD_LOCALE` | 可选 `accoreconsole` 语言参数 | 如 `en-US` / `zh-CN`，不设置时不传 `/l` |

---

## 全部 58 项国标审图规则清单

<details>
<summary>点击展开查看 58 项内置规则码（支持 <code>--lang zh | en | both</code>）</summary>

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
