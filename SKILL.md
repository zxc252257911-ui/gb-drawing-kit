---
name: gb-drawing-kit
description: "GB/T 机械工程图 3.0 套件：用于出工程图、画工程图、三视图、机械制图、STEP (.step/.stp) 跨平台无头 HLR 消隐与真实 3D 剖视出图、SolidWorks (.SLDPRT/.SLDASM) 自动出图、DXF/DWG 叠标与国标审图（PDF/DXF/拍照截图审图，必出红橙蓝框中文批注图）。凡涉及机械出图、STEP/SolidWorks 零件出工程图或工程图查错任务必须优先触发本技能，严禁改用桌面 GUI 操控（computer-operator）或手写 COM 探测。"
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

## 核心能力、环境与五条止损红线

- **环境与调用**：Python 运行时设 `PYTHONUTF8=1`；多 Python 环境务必用 `python -m pip`（而非裸 `pip`）；优先调用已安装的 CLI（`step-read-part`、`sw-read-part`、`gb-audit`、`dxf-summary`）或传 `<skill目录>/scripts/...` 绝对路径；跨平台自动探测仿宋字体（可通过 `GB_DRAWING_FONT` 指定），PDF 内嵌 Type42 字体。
- **五条止损红线**：
  1. **严禁桌面 GUI 建图与逐条 COM 标注**：禁止调用 `computer operator` 模拟鼠标键盘在 SolidWorks/CAD 界面新建工程图或手动标注，亦禁止通过外部 CAD COM/MCP 逐条创建标注。
  2. **`.SLDPRT`/`.SLDASM` 走现成只读提取，禁止手写 COM 探测**：有 `solidworks-automation` MCP 时走其只读接口；无 MCP 时直接执行 `sw-read-part`（或 `scripts/sw_read_part.py`）一次性提取参数与预览图并按需 `--export-step`。若报 `MISSING_PYWIN32` 则 `python -m pip install pywin32` 重试；若报 `UNSUPPORTED_OS` / `SW_NOT_INSTALLED_OR_UNAVAILABLE` / `SW_NOT_RUNNING` / `SW_NO_ACTIVE_DOCUMENT`，立即停止重试，向用户索取 `.step`/`.dxf`/参数/截图走对应模式。
  3. **真实轮廓与剖视图连通铁律**：有 `.step` 或 `feature_alerts` 提示 `requires_hlr_underlay=True`（螺旋齿/键槽/窄槽/非对称腔体）时，严禁退化为光轴矩形块，必须通过 `step-read-part`（或 `project_shape_hlr` / `project_section_hlr`）导出 HLR 轮廓；**全剖/旋转剖切过偏心通孔或内腔时，必须在孔口两侧端面如实绘制后方实体的可见粗实线连接主体，严禁剖出孤立悬空剖面块**。
  4. **审图脚本卡口 + 视觉复核 ≤ 2 轮**：出图后先运行 `gb_audit.py --strict` 到 `ERROR=0`，再用图像查看复核 PNG，避免无效微调死循环。
  5. **审图必出红橙蓝错误批注图**：区分内部自检 `--annotate-dir "<临时目录>"` 与用户交付 `--overlay-out "<原图名>_审图批注.png"`，用完清理临时文件。

---

## 模块架构与核心 API 速查

脚本位于 `scripts/` 目录，常用门面已挂载至 `GBDrawingSheet`：

| 模块 | 职责 | 核心函数 / 门面方法 |
| :--- | :--- | :--- |
| `gb_drawing_kit.py` | 1:1 国标画布、同构 DXF/DWG 与标注 | `GBDrawingSheet(..., gb_strict_margin=True, view_scale=1.0)`, `scaled_view`, `draw_border_and_title_block`, `draw_dxf_underlay`, `draw_hatch_loops`, `add_linear_dim`, `add_diameter_dim`, `add_vertical_diameter_dim`, `add_angular_dim`, `add_hole_callout`, `add_roughness`, `add_general_roughness`, `add_gdt_frame`/`add_gdt_frames`, `add_datum_symbol`, `add_section_cut`, `add_view_label`, `add_detail_view_call`/`add_detail_view_label`, `save(..., audit=True)` |
| `gb_tables.py` | 齿轮/链轮/棘轮表、明细栏与序号 | `build_gear_params`, `draw_gear_param_table`, `draw_generic_table`, `draw_hole_table`, `draw_parts_list`, `add_part_number`, `draw_part_numbers` |
| `gb_templates.py` | 轴/传动件/标准件模板与查表 | `lookup_iso_tol`, `lookup_keyway`, `lookup_spline`, `draw_stepped_shaft`, `draw_blind_threaded_hole_section`, `add_threaded_hole_callout`, `draw_keyway_section_view`, `draw_hub_keyway_view`, `draw_undercut_detail_view`, `draw_bolt_circle`, `draw_spur_gear_section`, `draw_bevel_gear_section`, `draw_worm_wheel_section`, `draw_spline_shaft_views`, `draw_spline_hub_views`, 标准紧固件与弹簧模板 |
| `gb_audit.py` | 64 项国标 + 字形 + 语义闭环审图 | `audit_pdf`, `audit_dxf`, `audit_file`, `render_audit_overlay`, `render_dxf_audit_overlay`, `format_rule_label` |
| `gb_image_audit.py` | 照片/截图/扫描 PDF 切图与批注渲染 | `audit_image`, `prepare_image_audit_tiles`, `audit_extracted_annotations`, `render_image_audit_overlay`, `run_vlm_image_audit` |
| `step_read_part.py` | `.step`/`.stp` 特征解析、HLR 与真实 3D 剖视 | `check_step_environment`, `read_step_part`, `collect_step_summary`, `project_shape_hlr`, `project_section_hlr`, `export_step_hlr_dxf`, `export_step_previews` |
| `sw_read_part.py` | SolidWorks `.SLDPRT`/`.SLDASM` 只读提取 | `read_solidworks_part`, `read_active_solidworks_part`, `collect_part_summary`, `export_preview_views`, `export_step_readonly` |
| `dxf_summary.py` / `dxf_to_dwg.py` | DXF 摘要与无头 DXF→DWG 转换 | `summarize_dxf`, `discover_dwg_converters`, `convert_dxf_to_dwg` |
| `gb_spatial_cutting.py` / `install_skill.py` | 空间斜切 STEP 建模与 Skill 一键部署 | `build_oblique_cutter_body`, `export_polyhedron_step`, `install_skill_to_target`, `check_python_environment` |

---

## 审图标准流程（PDF / DXF / 拍照与截图）

> 复合任务（「先审后改」）**必须在修改原图前**跑完本节，先冻结产出 `<原图名>_审图批注.png`。

1. **矢量 PDF / DXF 审图**（支持叠加人工精审 JSON）：
   ```powershell
   python -X utf8 "<skill目录>/scripts/gb_audit.py" "<输入.pdf或.dxf>" --lang zh --overlay-out "<原图名>_审图批注.png"
   # 若需叠加人工视觉补充项（含 bbox_norm/bbox_px/bbox_mm、code、severity、message）：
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

## 出图标准流程（五种输入模式）

1. **`.step` / `.stp` 三维模型（跨平台推荐）**：
   - 提取几何摘要、4 视图预览与第一角 HLR 分层 `.dxf`（需要虚线层时追加 `--with-hidden`）：
     `python -X utf8 "<skill目录>/scripts/step_read_part.py" "<输入.step>" --out "<摘要.json>" --preview-dir "<临时预览目录>" --dxf-out "<底图.dxf>"`
   - **叠图与剖视守则**：① 用 `summary["hlr_dxf"]["views"]["front"]["bbox_mm"]` 前两项作 `draw_dxf_underlay(..., source_origin=...)` 原点、`clip_box_mm` 作 `clip_box`；② 外置竖直直径标传轮廓端面 `x` 与 `ext_offset`；③ 全剖/半剖视图优先调用 `project_section_hlr` 直接从 3D 实体剖切并提取 `OUTLINE` + `hatch_loops`；④ 对螺旋齿/花键等断续轮廓，逐段扫描 DXF 轮廓取真实平顶区间落点；⑤ 缺 OCP（`MISSING_OCP`）时提示在 Python 3.10~3.12 虚拟环境执行 `pip install -e ".[step]"` 或退回 DXF/参数模式。
2. **`.SLDPRT` / `.SLDASM` 三维模型**：
   - 通过 `solidworks-automation` MCP 或 `sw_read_part.py`（已知路径或 `--active` 读当前活动窗口）提取 JSON、预览图并 `--export-step "<临时.step>"`；
   - 拿到导出 `.step` 后立即脱离 SolidWorks，按模式 1 调用 `step_read_part.py` 提取真实 HLR/剖视底图并离线出图。
3. **已有 `.dxf` 底图（或外部导出的工程图 DXF）**：
   - 先运行 `dxf_summary.py "<输入.dxf>" --json` 获取视图包围盒与圆心，再用 `GBDrawingSheet.draw_dxf_underlay(...)`（非 1:1 用 `with sheet.scaled_view(scale):`）叠标导出。
4. **纯参数 / 几何说明**：直接调用 `gb_templates` 与 `gb_tables` 在真实毫米坐标绘制。
5. **明确要求 `.SLDDRW` 或 `.DWG` 源文件**：仅在用户明确点名时才生成 `.SLDDRW` 或经 `dxf_to_dwg` 无头转换 `.DWG`。

---

## 国标核心规范索引与交付前自检

出图前必须完整遵守 [`references/annotation_ergonomics.md`](references/annotation_ergonomics.md)，关键铁律速览：
1. **图幅与第一角投影（`GB/T 14689-2008`）**：标题栏右下角必绘“左小右大圆台 + 右侧同心圆”，主体占作图区 `45%~70%`；所有带字母剖视图/断面须与原图剖切符号双向配对且全剖孔口/内腔须画实线连通。
2. **尺寸与公差（`GB/T 4458.4` / `1800.2-2020`）**：开链标注（严禁封闭尺寸链）、内小外大、避开左上方 `30°` 禁区、用 `4×Φ7` 禁 `4-Φ7`、所有 ISO 公差带须经 `lookup_iso_tol` 查表核验、仅紧跟 ISO 代号后的极限偏差加圆括号。
3. **基准与 GD&T（`GB/T 1182-2018`）**：水平框格强制从左/右端面中点水平短横线引出；轮廓要素错开尺寸线，中心要素严格对齐直径/宽度尺寸线（禁指点画线、禁基准直连框格）；纯形状公差禁带基准；基准字母避让剖切字母；严格遵守 `形状 < 方向 < 位置`。
4. **表面结构与材料（`GB/T 131-2006` / `231.1-2018`）**：尖端从材料外指向表面（底面/右侧面水平指引正立引出）；位置 `c` 在横线上方、`a`/`b` 在横线下方；简化注法标 `▽Ra 12.5 (√)` 或 `◯√ (√)`，禁用“其余”与旧版 `HB`（统一 `HBW`）；材料、热处理与未注倒角句式（“**其**表面粗糙度”）须自洽。
5. **自动自检命令**：
   `python -X utf8 "<skill目录>/scripts/gb_audit.py" "<输出.pdf>" --strict --lang zh --annotate-dir "<临时目录>"`（确认 `ERROR=0` 后再用图像查看复核 PNG，并随手清理临时目录/JSON）。
