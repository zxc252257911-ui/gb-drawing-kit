---
name: gb-drawing-kit
description: "GB/T 机械工程图 3.0 套件：用于出工程图、画工程图、三视图、机械制图、STEP (.step/.stp) 跨平台无头 HLR 消隐出图、SolidWorks (.SLDPRT/.SLDASM) 自动出图、DXF/DWG 叠标与国标审图（PDF/DXF/拍照截图审图，必出红橙蓝框中文批注图）。凡涉及机械出图、STEP/SolidWorks 零件出工程图或工程图查错任务必须优先触发本技能，严禁改用桌面 GUI 操控（computer-operator）或手写 COM 探测。"
---

# 机械工程图 3.0 套件

## 任务路由与强制交付门禁（开局必读）

接到用户指令时，先按以下三类路由锁定**必交产物**，任何一条缺失均禁止收尾回复：

| 任务类型 | 典型用户表达 | 必交产物（缺一不可） | 严禁替代规则 |
| :--- | :--- | :--- | :--- |
| **纯审图** | 审查 / 查错 / 批改 / 核验 PDF、DXF、图片或截图 | ① `<原图名>_审图批注.png`（红=ERROR / 橙=WARN / 蓝=INFO，经图像查看复核无压字偏移）<br>② 按 `#1 ~ #N` 与批注图严格一一对应的结构化审查清单 | **严禁**只输出文字清单而不交付红橙蓝批注图 |
| **纯出图** | 画图 / 出图 / 改图 / 导出 PDF·PNG·DXF·DWG | 矢量 `.pdf` + `300DPI .png` + 分层真尺寸 `.dxf`（按需 `.dwg`），均通过 `--strict`（`ERROR=0`）并经视觉复核 | 内部自检用 `--annotate-dir "<临时目录>"`，不要与原图审图批注图混淆 |
| **先审后改（复合任务）** | “先审查我上传的图给出检查结果，再修改 `.dxf`” | **阶段一（针对未修改原图）**：完整交付 `<原图名>_审图批注.png` + 原图问题清单（`#1 ~ #N` 对应）<br>**阶段二（针对修复后新图）**：交付新版 `.dxf`/`.pdf`/`.png` 及 `--strict`（`ERROR=0`）复审结果 | **两阶段产物严格隔离、严禁互相替代！严禁以“已修好新图（ERROR=0）”或“已输出文字清单”为由跳过原图的红橙蓝错误批注图** |

---

## 适用场景与五条止损红线

1. **核心能力**：面向机械工程图绘制、手工抄图参考、标准交付件导出与国标/版面自动审图，可一步生成矢量 **PDF**、**300DPI PNG** 及严格分层的真尺寸 **DXF/DWG**，并针对 PDF/DXF/拍照截图生成高清红/橙/蓝框中文错误批注图。
2. **Python 环境与字体**：
   - 运行 Python 时设置 `PYTHONUTF8=1`，依赖 `ezdxf`、`matplotlib`、`pymupdf`、`PIL`、`numpy`、`fontTools`；Windows 下执行 `python -m pip install -e "<skill目录>"` 或 `python -m pip install -r "<skill目录>/requirements.txt"` 时已自动安装 `pywin32`（用于直读 `.SLDPRT`/`.SLDASM`）。**多 Python 环境下务必使用 `python -m pip`（而非裸 `pip`）**，确保依赖装进当前运行脚本的同一个 Python 解释器。
   - **路径调用规范**：工作目录往往不是技能根目录，命令中优先使用已安装的 CLI（`step-read-part`、`sw-read-part`、`gb-audit`、`dxf-summary`）或传入 `<skill目录>/scripts/...` 的完整绝对路径，不要直接假设当前目录存在 `scripts/`。
   - 跨平台优先自动探测仿宋字体（支持通过环境变量 `GB_DRAWING_FONT` 显式指定字体路径；Linux/macOS 可搭配开源 `FandolFang` 或 Noto CJK），矢量 PDF 内嵌 Type42 字体。
3. **五条止损红线**：
   - **禁止交互式 CAD/GUI 建图与逐条标注**：不要通过外部 CAD COM/MCP 接口逐条创建尺寸、公差、粗糙度或剖面；**严禁调用桌面 GUI 操控工具（如 `computer operator` / 模拟鼠标键盘点击）在 SolidWorks 等 CAD 界面中新建工程图、拖放视图或手动标注**。
   - **`.SLDPRT`/`.SLDASM` 走现成只读提取，禁止手写 COM 探测**：有 `solidworks-automation` MCP 的宿主环境走其只读工具；**无 MCP 的桌面客户端（如豆包等）直接执行 `sw-read-part`（或 `<skill目录>/scripts/sw_read_part.py`）一次性读取尺寸、特征、包围盒、圆柱/孔面与多视角预览图**，严禁自己临时手写 `pywin32`/`gencache`/PowerShell/C# COM 探测脚本，更不得因 COM 失败切去桌面 GUI 操作 SolidWorks。
   - **已有 `.dxf` 优先叠加渲染**：先提取几何摘要，再直接用 `GBDrawingSheet` 叠加标注并导出。
   - **审图脚本优先 + 视觉复核 ≤ 2 轮**：导出后优先执行 `scripts/gb_audit.py --strict`（或 `sheet.save(..., audit=True)`），再通过图像复核 PNG，避免无效微调循环。
   - **审图必出红橙蓝错误批注图**：凡任务含审图/查错/审查诉求，缺少 `<原图名>_审图批注.png` 视为任务未完成，禁止进入收尾回复；明确区分出图内部自检用的 `--annotate-dir "<临时目录>"` 与用户交付级的 `--overlay-out "<原图名>_审图批注.png"`。

---

## 模块架构与高频 API 速查

脚本位于 `scripts/` 目录，常用接口均已挂载至 `GBDrawingSheet`：

| 模块 | 职责 | 核心函数 / 门面方法 |
| :--- | :--- | :--- |
| `gb_drawing_kit.py` | 1:1 国标画布、同构 DXF/DWG 后端与标注 | `GBDrawingSheet(..., gb_strict_margin=True, view_scale=1.0)`, `set_view_scale`/`scaled_view`, `draw_border_and_title_block`, `draw_multi_zone_frames`, `draw_dxf_underlay`, `draw_hatch_loops`, `draw_thin_black_section`, `draw_symmetry_mark`, `add_linear_dim(..., envelope=...)`, `add_diameter_dim`, `add_vertical_diameter_dim(..., datum_side=..., envelope=...)`, `add_angular_dim`, `add_radius_dim`, `add_equal_pitch_dim`, `add_arc_length_dim`, `add_leader_note`, `add_hole_callout`, `add_center_hole_callout`, `add_spline_callout`, `add_taper_callout`, `add_slope_callout`, `add_roughness`（支持五位置 `a`/`b`/`c`/`d`/`e` 及 `all_around` 全周圆圈）, `add_general_roughness`, `add_gdt_frame`/`add_gdt_frames`（支持 `vertical`/`bottom_note`/`Ⓜ`/`Ⓛ`/`Ⓔ`/`Ⓡ`）, `add_datum_symbol`, `add_section_cut`, `add_view_label`, `add_detail_view_call`/`add_detail_view_label`, `lookup_iso_tol`, `export_dxf`, `export_dwg`, `save(..., audit=True)` |
| `gb_tables.py` | 齿轮/链轮/棘轮/系列表/明细栏/序号 | `build_gear_params`（支持 `bevel`/`spur`/`helical`/`worm`/`worm_wheel`/`sprocket`/`ratchet`）, `draw_gear_param_table`, `draw_generic_table`, `draw_hole_table`, `draw_parts_list`, `add_part_number`, `draw_part_numbers`, `add_group_part_numbers` |
| `gb_templates.py` | 轴类/传动件/标准件全模板 | `lookup_iso_tol`（`GB/T 1800.2-2020` 精确查表）, `lookup_keyway`, `lookup_spline`, `draw_stepped_shaft`, `draw_blind_threaded_hole_section`, `add_threaded_hole_callout`, `draw_keyway_section_view`, `draw_hub_keyway_view`, `draw_undercut_detail_view`, `draw_bolt_circle`, `draw_spur_gear_section`, `draw_bevel_gear_section`, `draw_worm_wheel_section`, `draw_spline_shaft_views`, `draw_spline_hub_views`, `draw_hex_bolt`, `draw_hex_nut`, `draw_flat_key`, `draw_rolling_bearing`, `draw_felt_seal`, `draw_slotted_screw`, `draw_socket_head_screw`, `draw_set_screw`, `draw_helical_spring`, `draw_spring_washer`, `draw_retaining_ring`, `draw_round_nut_and_washer`, `draw_woodruff_key` |
| `gb_audit.py` | 国标 + 字形 + 语义闭环审图（支持 PDF/DXF/图片统一 `--overlay-out` 与 `--issues-json` 合并、`--lang zh\|en\|both`、`--tiles-dir`、`--vlm`） | `audit_pdf`, `audit_dxf`, `audit_file`, `render_audit_overlay`, `render_dxf_audit_overlay`, `format_rule_label` |
| `gb_image_audit.py` | 照片/CAD 截图/扫描 PDF 切图预检、确定性核验与红橙蓝批注图渲染 | `audit_image`, `prepare_image_audit_tiles`, `audit_extracted_annotations`, `render_image_audit_overlay`, `run_vlm_image_audit` |
| `dxf_summary.py` | DXF 视图聚类与几何摘要 | `summarize_dxf` |
| `dxf_to_dwg.py` | 无头 DXF→DWG 转换桥接 | `discover_dwg_converters`, `convert_dxf_to_dwg` |
| `gb_spatial_cutting.py` | 空间正交平面斜切三维建模 | `ToolAnglesSpec`, `build_oblique_cutter_body`, `verify_tool_angles`, `export_polyhedron_step` |
| `step_read_part.py` | 跨平台无头只读解析 `.step`/`.stp` 特征、第一角精确 HLR 消隐分层 DXF 导出与 4 视图预览 | `check_step_environment`, `read_step_part`, `collect_step_summary`, `project_shape_hlr`, `export_step_hlr_dxf`, `export_step_previews` |
| `sw_read_part.py` | SolidWorks `.SLDPRT`/`.SLDASM` 跨客户端只读提取（支持 `--active` 直读当前窗口模型） | `read_solidworks_part`, `read_active_solidworks_part`, `collect_part_summary`, `export_preview_views`, `export_step_readonly` |
| `install_skill.py` | 跨客户端 Skill 一键安装、路径纠偏与依赖体检 | `discover_skill_targets`, `install_skill_to_target`, `check_python_environment` |

---

## 审图标准流程（PDF / DXF / 拍照与截图）

> 若属于“先审后改”复合任务，**必须在修改原图之前**走完本节，先冻结产出 `<原图名>_审图批注.png`。

### A. 矢量 PDF / DXF 审图
- 一键执行自动审图并输出红/橙/蓝框批注图：
  ```powershell
  python -X utf8 "<skill目录>/scripts/gb_audit.py" "<输入.pdf或.dxf>" --lang zh --overlay-out "<原图名>_审图批注.png"
  ```
- 若需叠加人工视觉精审补充项（如粗糙度方向、投影符号画反、语义错漏等），将补充条目（含 `bbox_norm`/`bbox_px`/`bbox_mm`、`code`、`severity`、`message`、`label_suffix`）写入临时 JSON，与自动检出项合画到同一张批注图上，并经图像查看复核框位无压字偏移：
  ```powershell
  python -X utf8 "<skill目录>/scripts/gb_audit.py" "<输入.pdf或.dxf>" --issues-json "<issues.json>" --overlay-out "<原图名>_审图批注.png" --lang zh
  ```

### B. 照片 / CAD 截图 / 扫描件 PDF 审图（拍照即审闭环）
1. 执行切片与离线画质预检（自动把竖排直径公差带顺时针旋正 90° 并放大 2 倍）：
   ```powershell
   python -X utf8 "<skill目录>/scripts/gb_audit.py" "<输入图片或扫描PDF>" --tiles-dir "<临时切片目录>" --lang zh
   ```
2. 逐张读取生成的 7 张高清局部切片，精确抄录尺寸、公差带代号及极限偏差、键槽宽/底高、材料牌号、基准与剖切字母、技术要求，并用视觉检查粗糙度 `Ra` 是否错标在横线上方、第一角投影符号是否画反；
3. 将抄录结果喂回确定性核验引擎（严禁靠大模型心算公差或键槽深度）：
   ```powershell
   python -X utf8 "<skill目录>/scripts/gb_audit.py" --check-texts "<文本1>" "<文本2>" --material "45钢" --sections A—A B—B --datums A B --check-keyway "d=25,b=8,h=21.5,tol=0.2" --lang zh
   ```
4. **必出红橙蓝框错误批注图**：将所有视觉检出项与确定性核验项的归一化坐标 `bbox_norm`（含 `code`、`severity`、`message`、`label_suffix`）写入临时 JSON，调用 `--issues-json` + `--overlay-out` 生成高亮错误批注图，经图像查看复核框位无误后一并交付给用户（用完清理临时切片与 JSON）：
   ```powershell
   python -X utf8 "<skill目录>/scripts/gb_audit.py" "<输入图片或扫描PDF>" --issues-json "<issues.json>" --overlay-out "<原图名>_审图批注.png" --lang zh
   ```

---

## 出图标准流程（五种输入模式）

1. **已有 `.step` / `.stp` 通用三维模型（跨平台推荐，免装商业 CAD）**：
   - 使用内置 OpenCASCADE (OCP) 无头解析脚本一次性提取包围盒、体积、同轴阶梯段、孔群、平键槽、倒角及第一角精确 HLR 消隐分层 `.dxf` 底图与 4 视图预览：
     ```powershell
     python -X utf8 "<skill目录>/scripts/step_read_part.py" "<输入.step>" --out "<摘要.json>" --preview-dir "<临时预览目录>" --dxf-out "<底图.dxf>"
     ```
     （建议在已安装 `[step]` 可选依赖的 Python 3.10~3.12 虚拟环境中通过 `step-read-part` 命令或该环境 Python 运行；需要隐藏轮廓虚线层时追加 `--with-hidden`。）
   - **底图叠加与防坑守则**：
     - ① 使用 `summary["hlr_dxf"]["views"]["front"]["bbox_mm"]` 的前两项作为 `GBDrawingSheet.draw_dxf_underlay(..., source_origin=...)` 的对齐原点，并用 `clip_box_mm` 作 `clip_box`，防止中心线出头引入平移偏差；
     - ② 外置竖直直径标注必须传入实体轮廓端面坐标 `x` 与 `ext_offset`，由引擎自动生成水平尺寸界线；
     - ③ 对螺旋齿/断续轮廓（如蜗杆/花键），必须逐段扫描 DXF 轮廓获取真实平顶区间再落点粗糙度与跳动箭头，防止落入齿槽浮空；
     - ④ **缺少 OCP 时优雅降级**：若 `step_read_part.py` 返回 `MISSING_OCP`，提示在 Python 3.10~3.12 虚拟环境中执行 `pip install -e ".[step]"`，或退回 `.DXF`/参数出图模式，严禁切去桌面 GUI。
2. **已有 `.SLDPRT` / `.SLDASM` 三维模型**：
   - 有 `solidworks-automation` MCP 时，按其只读接口读取尺寸、特征与几何摘要；
   - **无 MCP 的桌面客户端（如豆包等）直接运行内置只读脚本**一次性提取尺寸、特征树、包围盒、B-Rep 圆柱/孔面、多视角预览图并同步导出 `.step`：
     - **已知文件路径**：
       ```powershell
       python -X utf8 "<skill目录>/scripts/sw_read_part.py" "<输入.SLDPRT>" --json --preview-dir "<临时预览目录>" --export-step "<临时.step>" --out "<摘要.json>"
       ```
     - **用户未给路径、SolidWorks 已打开模型（例如仅说“出工程图”）**：直接读取当前活动文档：
       ```powershell
       python -X utf8 "<skill目录>/scripts/sw_read_part.py" --active --json --preview-dir "<临时预览目录>" --export-step "<临时.step>" --out "<摘要.json>"
       ```
   - **HLR 真实轮廓强约束（防退化为光轴简图）**：拿到 `<摘要.json>` 后必须检查 `feature_alerts`。凡 `requires_hlr_underlay=True`（或模型含螺旋齿/扫描/放样/平键槽/窄退刀槽/非对称腔体等非纯光阶梯特征），**严禁退化为纯参数矩形块或光轴模板**，必须使用导出的 `<临时.step>` 调用 `step_read_part.py`（在支持 OpenCASCADE/OCP 的 Python 3.10~3.12 环境中通过 `step-read-part` 或对应环境运行 `step_read_part.py`）生成第一角精确 HLR 消隐 `.dxf` 底图，再以 `GBDrawingSheet.draw_dxf_underlay(...)` 叠加国标标注；仅当本机彻底缺少 OCP 且用户确认降级时才可退回参数模板，并在交付说明中如实注明“已降级简化”。
   - **严禁**自己手写 COM 探测脚本，**严禁**调用桌面 GUI（`computer operator`）打开 SolidWorks 新建工程图或手动点击标注；拿到 JSON 与 STEP/HLR 底图后立即脱离 SolidWorks，使用 `GBDrawingSheet` 直接离线出矢量 `.pdf` + `300DPI .png` + 分层真尺寸 `.dxf` 并通过 `--strict` 审图与视觉复核。
   - **环境缺失与无 SW 优雅降级**：若 `sw_read_part.py` 返回 `MISSING_PYWIN32`，执行 `python -m pip install pywin32` 后重试；若返回 `UNSUPPORTED_OS`、`SW_NOT_INSTALLED_OR_UNAVAILABLE`、`SW_NOT_RUNNING` 或 `SW_NO_ACTIVE_DOCUMENT`，**立即停止重试、禁止切换 GUI 操作**，改向用户索取文件路径、`.step`/`.DXF` 底图、尺寸参数或三视图截图走对应模式出图。
3. **已有工程图或 `.dxf` 底图（推荐）**：
   - 若输入为三维工程图源文件（`.SLDDRW`），先通过可用的外部 CAD 导出工具一次性无损导出 `.dxf`，随即脱离外部 CAD。
   - 运行几何摘要提取关键视图包围盒与圆心/边界坐标：
     ```powershell
     python -X utf8 "<skill目录>/scripts/dxf_summary.py" "<输入.dxf>" --json
     ```
   - 用 `GBDrawingSheet.draw_dxf_underlay(...)` 载入底图（非 1:1 视图使用 `with sheet.scaled_view(scale):`），叠加国标标注后调用 `sheet.save(..., dxf_path=..., dwg_path=..., audit=True)`。
4. **纯参数 / 几何说明（无 3D 模型或 DXF）**：
   - 直接调用 `gb_templates` 与 `gb_tables` 中的参数化模板在真实毫米坐标下绘图并一步导出审图。
5. **明确要求交付 `.SLDDRW` 或 `.DWG` 源文件**：
   - `.SLDDRW` 仅在用户**明确点名**要求 `.SLDDRW` 源文件时才按对应宿主工具链规范生成主视图与常规尺寸并导出 PDF 复核碰撞，不陷入复杂接口试错；未明确要求源文件时一律走模式 1/2 离线出图。
   - `.DWG` 优先由 `GBDrawingSheet.save(..., dxf_path=..., dwg_path=...)` 导出同构分层国标 DXF 并经 `dxf_to_dwg` 无头转换。

---

## 国标硬约束与人体工学红线

出图前必须查阅并遵守 [`references/annotation_ergonomics.md`](references/annotation_ergonomics.md)，核心铁律如下：

1. **图幅与投影（GB/T 14689-2008 / GB/T 4457.4-2002）**：强制第一角投影（标题栏右下角“左小右大圆台 + 右侧同心圆”）；装订边 `25mm`，A3/A4 周边 `c=5mm`、A0~A2 为 `10mm`；按外形比例选用最紧凑图幅（主体及标注占有效作图区 `45%~70%`）。
2. **尺寸与公差（GB/T 4458.4 / 4458.5 / 1800.2-2020）**：同侧阶梯特征内小外大紧贴轮廓；轴段内部空间充足时优先居中标注直径不外甩拖尾；窄线性尺寸采用三态自适应外置箭头并延伸尺寸线承托（严禁悬空飘字）；禁止封闭尺寸链与欠约束；避开左上方 `30°` 禁区；禁用旧版数量连字符（`4-Φ7` → `4×Φ7`）与小数乘 `Φ`；ISO 公差带查表“前不含后含”须经 `lookup_iso_tol` 校核，零偏差个位对齐，仅紧跟 ISO 公差带代号的极限偏差加圆括号。
3. **基准与形位公差（GB/T 1182-2018 / GB/T 4249-2018）**：水平框格指引线**强制从左/右侧壁中点水平短横线引出**（严禁顶/底边引出或侧壁无横线斜拉）；平面/轴肩方向与跳动公差箭头**必须垂直指向被测表面或其延长线**（严禁平行表面）；轮廓要素箭头/基准三角形**错开尺寸线**，中心要素（轴线/中心面）**严格对齐直径或宽度尺寸线**（严禁直指点画线、严禁基准直连框格）；直线度/平面度/圆度/圆柱度**严禁带基准**；双轴承轴建公共基准 `A-B`，基准字母避让剖切字母；横向窄区用**自下而上竖排框格**；圆柱/圆内公差带**必加 `Φ`**（配理论正确尺寸方框），平面/圆度/圆柱度/对称/跳动**禁加 `Φ`**；包容要求 `Ⓔ` 标于尺寸后，实体/可逆修正符 `Ⓜ`/`Ⓛ`/`Ⓡ` 标于公差/基准后；公差带宽度方向不同须分标；严格满足 `形状 < 方向 < 位置` 与 `平行度 < 距离公差`。
4. **表面结构与材料工艺（GB/T 131-2006 / GB/T 1031-2009 / GB/T 231.1-2018）**：尖端必须从材料外指向并接触被标注表面，符号正立（底面/右面用带箭头指引线水平引出，左侧面可逆时针 90° 竖排）、保留 `Ra`/`Rz` 参数代号；**位置 `c`（工艺/涂层）在横线正上方，位置 `a`/`b`（表面结构要求，含 `U`/`L`/`max`/传输带）在横线正下方垂直排列**，位置 `d`（纹理）/位置 `e`（余量）分居符号底右/底左；`0.025~6.3 μm` 优先选 `Ra`、`Rsm`/`Rmr(c)` 禁单用；禁止标题栏上方空写 `▽ (√)`（铸件毛坯为主用 `◯√ (√)`，简化代号用 `▽y = ...`）；布氏硬度统一用 `HBW`；材料牌号、热处理硬度与技术要求（如倒角须写“**其**表面粗糙度”）须物理自洽。
5. **自动审图与自检**：
   ```powershell
   python -X utf8 "<skill目录>/scripts/gb_audit.py" "<输出.pdf>" --strict --lang zh --annotate-dir "<临时目录>"
   ```
   确认 `ERROR=0` 后再用图像查看复核 PNG；若用户需要手工抄图参考，可在回复中附带**手绘尺规抄图速查表**（汇总分段尺寸公差、键槽深度、退刀槽、形位公差、粗糙度及技术要求）。

### 交付前强制自检清单
1. **含审图 / 查错任务时**：核对 `<原图名>_审图批注.png` 已落盘且经图像查看确认框位清晰不压字，正文清单编号 `#1 ~ #N` 与批注图完全一致；
2. **含出图 / 改图任务时**：
   - 核对新版 `.pdf` / `.png` / `.dxf`（按需 `.dwg`）均已通过 `--strict`（`ERROR=0`）并经视觉复核；
   - 核对所有带字母的剖视图/移出断面（如 `A—A`、`C—C`）均已在主视图配齐对应剖切符号与箭头，且投影开口方向符合第一角投影；
   - 核对轴向/竖向尺寸链严格开链（严禁分段之和等于平行总长）；
   - 若为蜗杆/齿轮/花键等精密传动件，核对已体现真实 HLR 轮廓、参数表、轴承颈配合与公共基准、键槽定位及窄槽局部放大图；原模型未附带材质/公差而按国标惯例预置的项目，在交付说明中明确提示投产前按工况复核；
3. **收尾清理**：删除临时切片目录与临时 `issues.json`，再向用户交付完整产物路径。
