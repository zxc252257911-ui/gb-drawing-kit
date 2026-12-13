---
name: gb-drawing-kit
description: "GB/T 机械工程图 3.0 套件：用于出工程图、画工程图、三视图、机械制图、STEP (.step/.stp) 跨平台无头 HLR 消隐与单平面全剖出图、SolidWorks (.SLDPRT/.SLDASM) 只读直读出图、DXF/DWG 叠标与国标审图（PDF/DXF/拍照截图审图，必出红橙蓝框中文批注图）。凡涉及机械出图、STEP/SolidWorks 零件出工程图或工程图查错任务必须优先触发本技能，严禁改用桌面 GUI 操控或手写 COM 探测。"
---

# 机械工程图 3.0 套件

## 任务路由与强制交付门禁（开局必读）

接到用户指令时，先按以下三类路由锁定**必交产物**，缺一不可：

| 任务类型 | 典型用户表达 | 必交产物（缺一不可） | 严禁替代规则 |
| :--- | :--- | :--- | :--- |
| **纯审图** | 审查 / 查错 / 批改 / 核验 PDF、DXF、图片或截图 | ① `<原图名>_审图批注.png`（红=ERROR / 橙=WARN / 蓝=INFO，经图像查看复核无压字偏移）<br>② 按 `#1 ~ #N` 与批注图严格一一对应的结构化审查清单 | **严禁**只输出文字清单而不交付红橙蓝批注图 |
| **纯出图** | 画图 / 出图 / 改图 / 导出 PDF·PNG·DXF·DWG | 矢量 `.pdf` + `300DPI .png` + 分层真尺寸 `.dxf`（按需 `.dwg`），均通过 `--strict`（`ERROR=0`）并经视觉复核 | 内部自检用 `--annotate-dir "<临时目录>"`，勿与原图审图批注图混淆 |
| **先审后改（复合任务）** | “先审查原图给出结果，再修改 `.dxf`” | **阶段一（未修改原图）**：`<原图名>_审图批注.png` + `#1 ~ #N` 问题清单<br>**阶段二（修复后新图）**：新版 `.dxf`/`.pdf`/`.png` 及 `--strict`（`ERROR=0`）复审结果 | **两阶段产物严格隔离、严禁互相替代！** |

---

## 环境规范与五条止损红线

- **环境与调用**：Python 运行时设 `PYTHONUTF8=1`；安装依赖统一用 `python -m pip`（而非裸 `pip`），确保装进当前运行脚本的同一个 Python 解释器；优先调用已安装的 CLI（`sw-read-part`、`step-read-part`、`gb-audit`、`dxf-summary`、`dxf-to-dwg`）或传入 `<skill目录>/scripts/...` 绝对路径。跨平台自动探测仿宋字体（可用 `GB_DRAWING_FONT` 指定），PDF 内嵌 Type42 字体。`cadquery-ocp` 仅 `.step`/`.stp` 模式需要（当前支持 Python 3.10–3.12，可通过 `GB_STEP_PYTHON` 指向已就绪环境；Python ≥3.13 或非 STEP 任务切勿在当前环境强装）。
- **五条止损红线**：
  1. **严禁桌面 GUI 建图与逐条 COM 标注**：禁止模拟鼠标键盘在 SolidWorks/CAD 界面新建工程图或手动标注，亦禁止通过外部 CAD COM/MCP 逐条创建标注。
  2. **`.SLDPRT`/`.SLDASM` 独立直读，禁止手写 COM 探测与强绑 STEP/OCP**：若宿主已配置只读 SolidWorks MCP 可优先读取；否则直接执行 `sw-read-part`（或 `scripts/sw_read_part.py`）提取尺寸、特征、包围盒、B-Rep 圆柱/孔面与多视角预览图，**默认不传 `--export-step`，拿到 JSON 与预览图后直接脱离 SolidWorks 用 `GBDrawingSheet` / `gb_templates` / `gb_tables` 离线出图**。若报 `MISSING_PYWIN32` 则 `python -m pip install pywin32` 重试；若报 `UNSUPPORTED_OS` / `SW_NOT_INSTALLED_OR_UNAVAILABLE` / `SW_NOT_RUNNING` / `SW_NO_ACTIVE_DOCUMENT`，立即停止重试，向用户索取 `.step`/`.dxf`/参数/截图走对应模式。
  3. **真实轮廓保真与剖视图连通铁律**：有 `.step`/`.stp` 且 OCP 就绪时通过 `step_read_part.py`（`project_shape_hlr` / 单平面全剖 `project_section_hlr`）生成真实 HLR 轮廓；无 OCP 时不得将螺旋/齿轮/花键/键槽强行退化为光轴矩形块——圆柱齿轮/锥齿轮/蜗轮/花键/键槽/窄槽优先使用 `gb_templates` 专用模板，**蜗杆等暂未提供专用廓形模板的螺旋件**应基于 `draw_stepped_shaft` 结合 `gb_tables` 参数表与多视角预览图精细绘制齿槽轮廓（或导为 `.dxf` 走模式 3）。**全剖/旋转剖切过偏心通孔或内腔时，必须在孔口两侧端面如实绘制后方实体的可见粗实线连接主体，严禁剖出孤立悬空剖面块**。
  4. **审图脚本卡口 + 视觉复核 ≤ 2 轮**：出图后先运行 `gb_audit.py --strict` 到 `ERROR=0`，再用图像查看复核 PNG，避免无效微调死循环。
  5. **审图必出红橙蓝错误批注图**：区分内部自检 `--annotate-dir "<临时目录>"` 与用户交付 `--overlay-out "<原图名>_审图批注.png"`，用完清理临时目录与临时 JSON。

---

## 模块架构与高频 API 速查

脚本位于 `scripts/` 目录，常用绘图与查表门面均已挂载至 `GBDrawingSheet`：

| 模块 | 职责 | 核心函数 / 门面方法 |
| :--- | :--- | :--- |
| `gb_drawing_kit.py` | 1:1 国标画布、同构 DXF/DWG 与标注 | `GBDrawingSheet(..., gb_strict_margin=True, view_scale=1.0)`, `set_view_scale`/`scaled_view`, `draw_border_and_title_block`, `draw_multi_zone_frames`, `draw_dxf_underlay`, `draw_hatch_loops`, `draw_thin_black_section`, `draw_symmetry_mark`, `add_linear_dim(..., envelope=...)`, `add_diameter_dim`, `add_vertical_diameter_dim(..., datum_side=..., envelope=...)`, `add_angular_dim`, `add_radius_dim`, `add_equal_pitch_dim`, `add_arc_length_dim`, `add_leader_note`, `add_hole_callout`, `add_center_hole_callout`, `add_spline_callout`, `add_taper_callout`, `add_slope_callout`, `add_roughness`（五位置 `a`/`b`/`c`/`d`/`e` 及 `all_around`）, `add_general_roughness`, `add_gdt_frame`/`add_gdt_frames`（`vertical`/`bottom_note`/`Ⓜ`/`Ⓛ`/`Ⓔ`/`Ⓡ`）, `add_datum_symbol`, `add_section_cut`, `add_view_arrow`, `add_view_label`, `add_detail_view_call`/`add_detail_view_label`, `add_tech_requirements`, `lookup_iso_tol`, `export_dxf`, `export_dwg`, `save(..., audit=True)` |
| `gb_tables.py` | 齿轮/链轮/棘轮表、明细栏与序号 | `build_gear_params`（支持 `bevel`/`spur`/`helical`/`worm`/`worm_wheel`/`sprocket`/`ratchet`）, `draw_gear_param_table`, `draw_generic_table`, `draw_hole_table`, `draw_parts_list`, `add_part_number`, `draw_part_numbers`, `add_group_part_numbers` |
| `gb_templates.py` | 轴类/传动件/标准件模板与查表 | `lookup_iso_tol`（`GB/T 1800.2-2020`）, `lookup_keyway`（`GB/T 1095-2003`）, `lookup_spline`（`GB/T 1144-2001`）, `lookup_bearing`, `draw_stepped_shaft`, `draw_blind_threaded_hole_section`, `add_threaded_hole_callout`, `draw_keyway_section_view`, `draw_hub_keyway_view`, `draw_undercut_detail_view`, `draw_bolt_circle`, `draw_spur_gear_section`, `draw_bevel_gear_section`, `draw_worm_wheel_section`, `draw_spline_shaft_views`, `draw_spline_hub_views`, `draw_hex_bolt`, `draw_hex_nut`, `draw_flat_key`, `draw_woodruff_key`, `draw_rolling_bearing`, `draw_felt_seal`, `draw_slotted_screw`, `draw_socket_head_screw`, `draw_set_screw`, `draw_helical_spring`, `draw_spring_washer`, `draw_retaining_ring`, `draw_round_nut_and_washer` |
| `gb_audit.py` | 64 项规则（矢量离线 + 位图/人工联合核验） | `audit_pdf`, `audit_dxf`, `audit_file`, `render_audit_overlay`, `render_dxf_audit_overlay`, `format_rule_label`（支持 `--overlay-out`, `--issues-json`, `--lang zh\|en\|both`, `--strict`） |
| `gb_image_audit.py` | 照片/截图/扫描 PDF 切图与批注渲染 | `audit_image`, `prepare_image_audit_tiles`, `audit_extracted_annotations`, `render_image_audit_overlay`, `run_vlm_image_audit` |
| `step_read_part.py` | `.step`/`.stp` 解析、HLR 与单平面全剖 | `check_step_environment`, `read_step_part`, `collect_step_summary`, `project_shape_hlr`, `project_section_hlr`, `export_step_hlr_dxf`, `export_step_previews` |
| `sw_read_part.py` | SolidWorks `.SLDPRT`/`.SLDASM` 只读提取 | `check_environment`, `read_solidworks_part`, `read_active_solidworks_part`, `collect_part_summary`, `export_preview_views`, `export_step_readonly` |
| `dxf_summary.py` / `dxf_to_dwg.py` | DXF 视图聚类摘要与无头 DXF→DWG | `summarize_dxf`, `discover_dwg_converters`, `convert_dxf_to_dwg` |
| `gb_spatial_cutting.py` / `install_skill.py` | 空间斜切 STEP 建模与跨客户端安装 | `ToolAnglesSpec`, `build_oblique_cutter_body`, `verify_tool_angles`, `export_polyhedron_step`, `discover_skill_targets`, `install_skill_to_target`, `check_python_environment` |

---

## 审图标准流程（PDF / DXF / 拍照与截图）

> 复合任务（「先审后改」）**必须在修改原图前**跑完本节，先冻结产出 `<原图名>_审图批注.png`。

1. **矢量 PDF / DXF 审图**（支持叠加人工精审 JSON）：
   ```powershell
   python -X utf8 "<skill目录>/scripts/gb_audit.py" "<输入.pdf或.dxf>" --lang zh --overlay-out "<原图名>_审图批注.png"
   # 若需叠加人工视觉补充项（含 bbox_norm/bbox_px/bbox_mm、code、severity、message、label_suffix）：
   python -X utf8 "<skill目录>/scripts/gb_audit.py" "<输入.pdf或.dxf>" --issues-json "<issues.json>" --overlay-out "<原图名>_审图批注.png" --lang zh
   ```
2. **照片 / CAD 截图 / 扫描件 PDF 审图（四步闭环）**：
   - ① 切片预检（自动将竖排公差带旋正 90° 并放大 2 倍）：
     `python -X utf8 "<skill目录>/scripts/gb_audit.py" "<输入图片或扫描PDF>" --tiles-dir "<临时切片目录>" --lang zh`
   - ② 逐张读取 7 张切片，抄录尺寸公差、键槽、材质、基准、剖切与技术要求，视觉核对粗糙度方向与第一角投影符号；
   - ③ 喂回确定性查表核验（禁止大模型心算）：
     `python -X utf8 "<skill目录>/scripts/gb_audit.py" --check-texts "<文本1>" "<文本2>" --material "45钢" --sections A—A --datums B C --check-keyway "d=25,b=8,h=21.5,tol=0.2" --lang zh`
   - ④ 将视觉与确定性问题合并写入临时 JSON，执行 `--issues-json` + `--overlay-out` 生成红橙蓝批注图并视觉复核无压字偏移（用完清理临时目录与 JSON）。

---

## 出图标准流程（4 种独立输入模式 + 正交可选输出）

按输入格式严格分流，互不绑定：

| 输入格式 | 对应模式 | 唯一主入口 | 是否需要 STEP/OCP |
| :--- | :--- | :--- | :--- |
| `.SLDPRT` / `.SLDASM`（或 SW 活动窗口） | **模式 1：SolidWorks 原生直读** | `sw_read_part.py`（或只读 SW MCP）→ `GBDrawingSheet` + `gb_templates`/`gb_tables` | **不需要**（默认不导出 STEP） |
| `.step` / `.stp`（UG/NX、Creo、CATIA 等导出） | **模式 2：STEP 无头 HLR** | `step_read_part.py` → `draw_dxf_underlay` / `project_section_hlr` | **需要**（可选 `[step]`，`cadquery-ocp`） |
| `.dxf`（或外部导出的工程图 DXF） | **模式 3：DXF 底图叠标** | `dxf_summary.py` → `draw_dxf_underlay` | **不需要** |
| 纯文字参数 / 尺寸表 / 截图抄图 | **模式 4：纯参数模板出图** | `gb_templates` + `gb_tables` + `GBDrawingSheet` | **不需要** |

1. **模式 1：`.SLDPRT` / `.SLDASM` 三维模型（独立直读，默认不依赖 OCP）**：
   - 通过 `sw_read_part.py`（或只读 SW MCP）一次性提取尺寸、特征树、B-Rep 圆柱/孔面与多视角预览图（**默认不传 `--export-step`**）：
     - 已知路径：`python -X utf8 "<skill目录>/scripts/sw_read_part.py" "<输入.SLDPRT>" --json --preview-dir "<临时预览目录>" --out "<摘要.json>"`
     - SW 已打开模型（未给路径）：`python -X utf8 "<skill目录>/scripts/sw_read_part.py" --active --json --preview-dir "<临时预览目录>" --out "<摘要.json>"`
   - 拿到 JSON 与预览图后立即脱离 SolidWorks，直接使用 `GBDrawingSheet` + `gb_templates`/`gb_tables` 离线绘制矢量 `.pdf` + `300DPI .png` + 分层 `.dxf`；
   - **可选增强路径**：仅当 `feature_alerts.optional_hlr_recommended == True`（如蜗杆螺旋齿、复杂放样自由曲面）**且**本机已有就绪 OCP 环境（或用户确认从 SW 导出 `.dxf`）时，才可选追加 `--export-step "<临时.step>"` 走模式 2 提取底图；无 OCP 时直接基于已提取尺寸、预览图、阶梯轴及参数表/模板绘制，或引导用户在兼容环境（Python 3.10–3.12）安装 `[step]`。
2. **模式 2：`.step` / `.stp` 三维模型**：
   - 先运行 `python -X utf8 "<skill目录>/scripts/step_read_part.py" --check-env --json`：
     - 若 `can_read_step=True`，直接运行提取；
     - 若 `can_read_step=False` 但 `discovered_ocp_python` 非空，改用该解释器运行；
     - 若仍无 OCP 且 `python_supports_ocp=True`（Python 3.10–3.12），可提示安装可选依赖 `python -m pip install -e ".[step]"`（或在已有虚拟环境配置 `GB_STEP_PYTHON`）；若 `python_supports_ocp=False`（如 ≥3.13），**切勿在当前环境强装**，提示切换到 Python 3.10–3.12 虚拟环境或改给 `.dxf`/参数走模式 3/4。
   - 提取几何摘要、4 视图预览与第一角 HLR 分层 `.dxf`（需虚线层时追加 `--with-hidden`）：
     `"<python>" -X utf8 "<skill目录>/scripts/step_read_part.py" "<输入.step>" --out "<摘要.json>" --preview-dir "<临时预览目录>" --dxf-out "<底图.dxf>"`
   - **叠图与剖视守则**：① 用 `summary["hlr_dxf"]["views"]["front"]["bbox_mm"]` 前两项作 `draw_dxf_underlay(..., source_origin=...)` 原点、`clip_box_mm` 作 `clip_box`；② 外置竖直直径标传轮廓端面 `x` 与 `ext_offset`；③ 单平面全剖视图优先调用 `project_section_hlr` 直接从 3D 实体剖切并提取 `OUTLINE` + `hatch_loops`（多向阶梯剖/半剖结合 `draw_dxf_underlay` 与人工孔口连线闭合）；④ 对螺旋齿/花键等断续轮廓，逐段扫描 DXF 轮廓取真实平顶区间落点。
3. **模式 3：已有 `.dxf` 底图（或外部 CAD 导出的工程图 DXF）**：
   - 先运行 `dxf_summary.py "<输入.dxf>" --json` 获取视图包围盒、圆心与关键边界坐标，再用 `GBDrawingSheet.draw_dxf_underlay(...)`（非 1:1 用 `with sheet.scaled_view(scale):`）叠标导出。
4. **模式 4：纯参数 / 几何说明 / 截图抄图**：
   - 直接调用 `gb_templates`、`gb_tables` 与 `GBDrawingSheet` 在真实毫米坐标绘制。
5. **正交输出格式选择**：
   - 默认通过 `GBDrawingSheet.save(pdf_path=..., png_path=..., dxf_path=..., audit=True)` 同步交付矢量 `.pdf` + `300DPI .png` + 分层 `.dxf`；
   - 仅当用户明确点名需要 `.dwg` 时，追加 `dwg_path=...`（或调用 `dxf-to-dwg` 无头调用本机 `ODAFileConverter` / `accoreconsole` 转换，未安装时安全保留标准 `.dxf`）。本套件不直接写入商业 CAD 原生工程图文件（如 `.SLDDRW`）。

---

## 国标核心规范索引与交付前强制自检

出图前必须完整遵守 [`references/annotation_ergonomics.md`](references/annotation_ergonomics.md)，关键铁律速览：
1. **图幅与第一角投影（`GB/T 14689-2008`）**：标题栏右下角必绘“左小右大圆台 + 右侧同心圆”，装订边 `25mm`，主体占作图区 `45%~70%`；所有带字母剖视图/断面须与原图剖切符号双向配对，且全剖孔口/内腔须画实线连通（严禁悬空孤立剖面岛）。
2. **尺寸与公差（`GB/T 4458.4` / `1800.2-2020`）**：开链标注（严禁封闭尺寸链）、同侧内小外大、轴段充足时优先居中标直径、窄尺寸采用外延引出（禁脱线悬空）、避开左上方 `30°` 禁区、用 `4×Φ7` 禁 `4-Φ7`、所有 ISO 公差带须经 `lookup_iso_tol` 查表核验、仅紧跟 ISO 代号后的极限偏差加圆括号。
3. **基准与 GD&T（`GB/T 1182-2018`）**：水平框格强制从左/右端面中点水平短横线引出（禁顶底穿出），竖排框格自下而上从底/顶中点引出；轮廓要素错开尺寸线，中心要素严格对齐直径/宽度尺寸线（禁指点画线、禁基准直连框格）；纯形状公差禁带基准；基准字母避让剖切字母；严格遵守 `形状 < 方向 < 位置` 与正确的 `Φ` 前缀及 `Ⓔ`/`Ⓜ`/`Ⓛ`/`Ⓡ`。
4. **表面结构与材料（`GB/T 131-2006` / `231.1-2018`）**：尖端从材料外指向表面（底面/右侧面水平指引正立引出）；位置 `c` 在横线上方、`a`/`b` 在横线下方；简化注法标 `▽Ra 12.5 (√)` 或 `◯√ (√)`，禁用“其余”与旧版 `HB`（统一 `HBW`）；材料、热处理与未注倒角句式（“**其**表面粗糙度”）须自洽。
5. **自动自检命令**：
   `python -X utf8 "<skill目录>/scripts/gb_audit.py" "<输出.pdf>" --strict --lang zh --annotate-dir "<临时目录>"`（若用户需要手工抄图参考，可在回复中附带尺规抄图尺寸公差速查表）。

### 交付前强制自检清单
1. **含审图 / 查错任务时**：核对 `<原图名>_审图批注.png` 已落盘且经图像查看确认框位清晰不压字，正文清单编号 `#1 ~ #N` 与批注图严格一一对应；
2. **含出图 / 改图任务时**：
   - 核对新版 `.pdf` / `.png` / `.dxf`（按需 `.dwg`）均已通过 `--strict`（`ERROR=0`）并经视觉复核；
   - 核对所有带字母剖视图/移出断面（如 `A—A`、`C—C`）均已在主视图配齐剖切符号与箭头，轴向尺寸链严格开链，剖面无悬空分离块；
   - 若原模型未附带材质/公差而按国标惯例预置，在交付说明中明确注明“按国标惯例预置，投产前按实际工况复核”；
3. **收尾清理**：删除临时切片目录、临时预览目录与临时 `issues.json`，再向用户交付完整产物路径。
