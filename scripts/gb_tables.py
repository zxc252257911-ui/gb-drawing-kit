# -*- coding: utf-8 -*-
"""
GB/T 机械工程图 3.0 表格与序号引擎（齿轮参数表 / 装配图明细栏 / 零件序号指引线）。

提供高频国标制图表格与指引线的参数化一键绘制：
1. build_gear_params / draw_gear_param_table：直齿圆锥齿轮、直齿/斜齿圆柱齿轮参数表；
2. draw_parts_list：GB/T 10609.2 装配图明细栏（紧贴标题栏顶边自下而上排布，自适应列宽与字号）；
3. add_part_number / draw_part_numbers / add_group_part_numbers：GB/T 4458.2 零件序号与防交叉指引线。
"""

from __future__ import annotations

import math
from typing import Iterable, Mapping, Sequence

from matplotlib.patches import Circle, Rectangle

if __package__:
    from ._gb_common import mm_lw as _mm_lw
else:
    from _gb_common import mm_lw as _mm_lw


def _draw_table_box(
    sheet,
    x0: float,
    y_bot: float,
    total_w: float,
    total_h: float,
    *,
    lw_mm: float = 0.55,
    dxf_layer: str = "TEXT",
) -> None:
    """绘制白底黑框表格外边框并同步记录到指定 DXF 图层。"""
    sheet.ax.add_patch(
        Rectangle(
            (x0, y_bot),
            total_w,
            total_h,
            fill=True,
            facecolor="white",
            edgecolor="black",
            linewidth=_mm_lw(lw_mm),
            zorder=5,
        )
    )
    if hasattr(sheet, "_emit_dxf"):
        sheet._emit_dxf(
            "lwpolyline",
            points=[(x0, y_bot), (x0 + total_w, y_bot), (x0 + total_w, y_bot + total_h), (x0, y_bot + total_h)],
            closed=True,
            layer=dxf_layer,
        )


def _draw_part_leader_tip(
    sheet,
    target_pt: tuple[float, float],
    next_pt: tuple[float, float],
    end_style: str = "dot",
) -> None:
    """绘制装配图零件序号指引线首段及末端圆点或箭头。"""
    sheet.draw_line(target_pt, next_pt, kind="thin", lw_mm=0.22, zorder=8)
    if end_style == "arrow":
        sheet._draw_arrow(target_pt, (target_pt[0] - next_pt[0], target_pt[1] - next_pt[1]), length=2.8, half_w=0.50)
    else:
        sheet.ax.add_patch(Circle(target_pt, 0.52, facecolor="black", edgecolor="black", zorder=9))


def _format_dms(angle_rad: float) -> str:
    """将弧度转换为国标常用的度分秒字符串，如 23°57′45″。"""
    deg_total = math.degrees(angle_rad)
    d = int(deg_total)
    rem_m = (deg_total - d) * 60.0
    m = int(rem_m)
    s = round((rem_m - m) * 60.0)
    if s >= 60:
        s -= 60
        m += 1
    if m >= 60:
        m -= 60
        d += 1
    return f"{d}°{m:02d}′{s:02d}″"


def _format_dm(angle_rad: float) -> str:
    """将弧度转换为度分字符串（如 3°49′），用于蜗杆导程角/蜗轮螺旋角。"""
    deg_total = math.degrees(angle_rad)
    d = int(deg_total)
    m = round((deg_total - d) * 60.0)
    if m >= 60:
        m -= 60
        d += 1
    return f"{d}°{m:02d}′" if m < 10 else f"{d}°{m}′"


def _fit_cell_font_pt(sheet, text: str, col_w: float, base_pt: float, min_pt: float = 5.4) -> float:
    """按单元格宽度自适应字号，防止文本越出格线。"""
    if not text:
        return base_pt
    max_w = col_w * 0.90
    est = sheet._est_text_width_mm(text, base_pt)
    if est <= max_w or est <= 1e-6:
        return base_pt
    scaled = base_pt * (max_w / est)
    return max(min_pt, round(scaled, 2))


def build_gear_params(gear_type: str = "bevel", compact: bool = False, **params) -> list[tuple[str, ...]]:
    """
    生成标准齿轮/链轮/棘轮参数表行列表 [(参数名, 数值或代号), ...] 或 [(项目名, 代号, 数值), ...]。

    支持 gear_type：
    - "bevel"：直齿圆锥齿轮（默认 18 项完整字段；compact=True 输出 4 行简表）；
    - "spur"：直齿圆柱齿轮；
    - "helical"：斜齿圆柱齿轮；
    - "worm" / "worm_wheel"：圆柱蜗杆 / 蜗轮；
    - "sprocket"：滚子/套筒链轮（GB/T 1243-2024，3 列含量柱测量距 MR 奇偶齿精确计算）；
    - "ratchet"：棘轮（3 列）；
    - "custom"：直接从 params["rows"] 读取。
    支持通过 overrides: dict[str, str] 精准覆盖任意行。
    """
    gtype = (gear_type or "bevel").lower().strip()
    overrides: dict[str, str] = dict(params.get("overrides") or {})

    if gtype == "custom":
        rows = [tuple(str(c) for c in r) for r in (params.get("rows") or [])]
        return [((*r[:-1], overrides.get(r[0], r[-1])) if len(r) >= 3 else (r[0], overrides.get(r[0], r[1]))) for r in rows]

    if gtype == "bevel":
        m = float(params.get("m", 3.0))
        z = int(params.get("z", 20))
        z_mate = int(params.get("z_mate", 45))
        alpha_deg = float(params.get("alpha_deg", 20.0))
        ha_star = float(params.get("ha_star", 1.0))
        c_star = float(params.get("c_star", 0.2))
        shaft_angle_deg = float(params.get("shaft_angle_deg", 90.0))
        acc_str = str(params.get("accuracy", "7 GB/T 11365-2019"))

        if compact:
            rows = [
                ("模    数", f"{m:g}"),
                ("齿    数", f"{z}"),
                ("压 力 角", f"{alpha_deg:g}°"),
                ("精度等级", acc_str),
            ]
            return [(k, overrides.get(k, v)) for k, v in rows]

        d = m * z
        sigma = math.radians(shaft_angle_deg)
        if abs(shaft_angle_deg - 90.0) < 1e-6:
            delta = math.atan2(z, z_mate)
        else:
            delta = math.atan2(math.sin(sigma), (z_mate / z) + math.cos(sigma))

        R = d / (2.0 * math.sin(delta))
        ha = ha_star * m
        hf = (ha_star + c_star) * m
        h_total = ha + hf
        theta_a = math.atan(ha / R)
        theta_f = math.atan(hf / R)
        delta_a = delta + theta_a
        delta_f = delta - theta_f
        # 按大端当量齿数 z_v = z / cos(delta) 精确计算大端分度圆弦齿厚与弦齿高
        zv = z / max(1e-6, math.cos(delta))
        s_bar = float(params.get("chordal_thickness", m * zv * math.sin(math.pi / (2.0 * zv))))
        ha_bar = float(params.get("chordal_addendum", ha + 0.5 * m * zv * (1.0 - math.cos(math.pi / (2.0 * zv)))))

        rows = [
            ("齿    制", str(params.get("tooth_system", "直齿收缩齿"))),
            ("大端端面模数", f"{m:g}"),
            ("齿    数", f"{z}"),
            ("齿 形 角", f"{alpha_deg:g}°"),
            ("分度圆直径", f"{d:g}"),
            ("分 锥 角", str(params.get("delta_text", _format_dms(delta)))),
            ("顶 锥 角", str(params.get("delta_a_text", _format_dms(delta_a)))),
            ("根 锥 角", str(params.get("delta_f_text", _format_dms(delta_f)))),
            ("锥    距", str(params.get("cone_distance", f"{R:.2f}"))),
            ("全 齿 高", str(params.get("whole_depth", f"{h_total:.2f}"))),
            ("齿 交 角", f"{shaft_angle_deg:g}°"),
            ("精度等级", acc_str),
            ("齿距累积公差", str(params.get("fp_tol", "0.090"))),
            ("齿距极限偏差", str(params.get("fpt_tol", "±0.045"))),
            ("接触斑点沿齿长接触率", str(params.get("contact_len", "≥50%"))),
            ("沿齿高接触率", str(params.get("contact_height", "≥45%"))),
            ("大端分度圆弦齿厚", str(params.get("chord_s_text", f"{s_bar:.2f}"))),
            ("大端分度圆弦齿高", str(params.get("chord_h_text", f"{ha_bar:.2f}"))),
        ]
    elif gtype == "spur":
        m = float(params.get("m", 3.0))
        z = int(params.get("z", 24))
        x = float(params.get("x", 0.0))
        alpha_deg = float(params.get("alpha_deg", 20.0))
        ha_star = float(params.get("ha_star", 1.0))
        c_star = float(params.get("c_star", 0.25))
        z_mate = params.get("z_mate")
        acc_str = str(params.get("accuracy", "7 GB/T 10095.1-2022"))
        if compact:
            rows = [
                ("模    数", f"{m:g}"),
                ("齿    数", f"{z}"),
                ("压 力 角", f"{alpha_deg:g}°"),
                ("精度等级", acc_str),
            ]
            return [(k, overrides.get(k, v)) for k, v in rows]

        d = m * z
        k = max(2, int(round(z * alpha_deg / 180.0 + 0.5)))
        alpha_rad = math.radians(alpha_deg)
        inv_alpha = math.tan(alpha_rad) - alpha_rad
        wn = m * math.cos(alpha_rad) * (math.pi * (k - 0.5) + z * inv_alpha) + 2.0 * x * m * math.sin(alpha_rad)
        rows = [
            ("模    数", f"{m:g}"),
            ("齿    数", f"{z}"),
            ("齿 形 角", f"{alpha_deg:g}°"),
            ("齿顶高系数", f"{ha_star:g}"),
            ("顶隙系数", f"{c_star:g}"),
            ("变位系数", f"{x:+g}" if abs(x) > 1e-6 else "0"),
            ("分度圆直径", f"{d:g}"),
            ("全 齿 高", f"{(2.0 * ha_star + c_star) * m:.2f}"),
            ("精度等级", acc_str),
            ("公法线长度", str(params.get("span_len", f"W{k}={wn:.2f}"))),
            ("跨测齿数", str(params.get("span_teeth", f"{k}"))),
            ("齿厚极限偏差", str(params.get("tooth_thick_tol", "-0.050/-0.110"))),
        ]
        if z_mate is not None:
            a_center = m * (z + int(z_mate)) * 0.5
            rows.append(("配对齿轮齿数", f"{int(z_mate)}"))
            rows.append(("中 心 距", f"{a_center:g}"))
    elif gtype == "helical":
        mn = float(params.get("mn", params.get("m", 2.5)))
        z = int(params.get("z", 28))
        beta_deg = float(params.get("beta_deg", 12.0))
        alpha_deg = float(params.get("alpha_deg", 20.0))
        x = float(params.get("x", 0.0))
        hand = str(params.get("hand", "右旋"))
        acc_str = str(params.get("accuracy", "7 GB/T 10095.1-2022"))
        if compact:
            rows = [
                ("法向模数", f"{mn:g}"),
                ("齿    数", f"{z}"),
                ("法向压力角", f"{alpha_deg:g}°"),
                ("精度等级", acc_str),
            ]
            return [(k, overrides.get(k, v)) for k, v in rows]

        beta_rad = math.radians(beta_deg)
        cos_b = max(1e-6, math.cos(beta_rad))
        mt = mn / cos_b
        d = mt * z
        alpha_rad = math.radians(alpha_deg)
        alpha_t = math.atan(math.tan(alpha_rad) / cos_b)
        inv_at = math.tan(alpha_t) - alpha_t
        zv = z / (cos_b ** 3)
        k = max(2, int(round(zv * alpha_deg / 180.0 + 0.5)))
        wn = mn * math.cos(alpha_rad) * (math.pi * (k - 0.5) + z * inv_at) + 2.0 * x * mn * math.sin(alpha_rad)
        rows = [
            ("法向模数", f"{mn:g}"),
            ("齿    数", f"{z}"),
            ("法向齿形角", f"{alpha_deg:g}°"),
            ("螺 旋 角", str(params.get("beta_text", _format_dms(beta_rad)))),
            ("螺旋方向", hand),
            ("法向变位系数", f"{x:+g}" if abs(x) > 1e-6 else "0"),
            ("分度圆直径", f"{d:.2f}"),
            ("精度等级", acc_str),
            ("跨测齿数", str(params.get("span_teeth", f"{k}"))),
            ("公法线长度", str(params.get("span_len", f"W{k}={wn:.2f}"))),
        ]
    elif gtype in ("worm", "worm_wheel"):
        m = float(params.get("m", 1.5))
        z1 = int(params.get("z1", params.get("starts", 1)))
        z2 = int(params.get("z", params.get("z2", 25)))
        alpha_deg = float(params.get("alpha_deg", 20.0))
        d1 = float(params.get("d1", 15.0 * m))
        x2 = float(params.get("x2", params.get("x", 0.0)))
        gamma_rad = math.atan2(z1 * m, max(1e-6, d1))
        lead_text = str(params.get("gamma_text", params.get("beta_text", _format_dm(gamma_rad))))
        acc_str = str(params.get("accuracy", "7 GB/T 10089-2018"))
        if gtype == "worm":
            if compact:
                rows = [
                    ("模    数", f"{m:g}"),
                    ("蜗杆头数", f"{z1}"),
                    ("齿 形 角", f"{alpha_deg:g}°"),
                    ("导 程 角", lead_text),
                    ("精度等级", acc_str),
                ]
            else:
                q = d1 / max(1e-6, m)
                rows = [
                    ("模    数", f"{m:g}"),
                    ("蜗杆头数", f"{z1}"),
                    ("直径系数", f"{q:g}"),
                    ("分度圆直径", f"{d1:g}"),
                    ("齿 形 角", f"{alpha_deg:g}°"),
                    ("导 程 角", lead_text),
                    ("螺旋方向", str(params.get("hand", "右旋"))),
                    ("配对蜗轮齿数", f"{z2}"),
                    ("精度等级", acc_str),
                ]
        else:
            if compact:
                rows = [
                    ("模    数", f"{m:g}"),
                    ("齿    数", f"{z2}"),
                    ("齿 形 角", f"{alpha_deg:g}°"),
                    ("螺 旋 角", lead_text),
                    ("精度等级", acc_str),
                ]
            else:
                d2 = m * z2
                a_center = float(params.get("center_distance", 0.5 * (d1 + d2) + x2 * m))
                rows = [
                    ("模    数", f"{m:g}"),
                    ("齿    数", f"{z2}"),
                    ("分度圆直径", f"{d2:g}"),
                    ("齿 形 角", f"{alpha_deg:g}°"),
                    ("螺 旋 角", lead_text),
                    ("螺旋方向", str(params.get("hand", "右旋"))),
                ]
                if "x2" in params or "x" in params or abs(x2) > 1e-6:
                    rows.append(("变位系数", f"{x2:+g}" if abs(x2) > 1e-6 else "0"))
                rows.extend([
                    ("中 心 距", f"{a_center:g}"),
                    ("精度等级", acc_str),
                ])
    elif gtype == "sprocket":
        p = float(params.get("p", 19.05))
        dr = float(params.get("dr", 11.91))
        z = int(params.get("z", 25))
        dR = float(params.get("dR", dr))
        d = p / max(1e-9, math.sin(math.pi / max(3, z)))
        if "MR" in params:
            mr_val = float(params["MR"])
        elif z % 2 == 0:
            mr_val = d + dR
        else:
            mr_val = d * math.cos(math.pi / (2.0 * z)) + dR
        mr_tol = str(params.get("MR_tol", "")).strip()
        dR_tol = str(params.get("dR_tol", "")).strip()
        std_str = str(params.get("std", "按GB/T 1243-2024")).strip()
        mr_str = f"{mr_val:.2f}{(' ' + mr_tol) if mr_tol else ''}"
        dR_str = f"{dR:g}{(' ' + dR_tol) if dR_tol else ''}"
        rows = [
            ("节距", "p", f"{p:g}"),
            ("滚子直径", "dr", f"{dr:g}"),
            ("齿数", "z", f"{z}"),
            ("量柱测量距", "MR", mr_str),
            ("量柱直径", "dR", dR_str),
            ("齿形", "", std_str),
        ]
    elif gtype == "ratchet":
        m = float(params.get("m", 6.0))
        z = int(params.get("z", 29))
        p = float(params.get("p", math.pi * m))
        da = float(params.get("da", m * z))
        h = float(params.get("h", 0.75 * m))
        L = float(params.get("L", 2.0 * p))
        rows = [
            ("模数", "m", f"{m:g}"),
            ("齿数", "z", f"{z}"),
            ("齿距", "p", f"{p:.2f}"),
            ("齿顶圆直径", "da", f"Φ{da:g}"),
            ("齿高", "h", f"{h:g}"),
            ("棘爪长度", "L", f"{L:.2f}"),
        ]
    else:
        raise ValueError(f"不支持的齿轮/轮类参数表类型 '{gear_type}'，可选: bevel / spur / helical / worm / worm_wheel / sprocket / ratchet / custom")

    res: list[tuple[str, ...]] = []
    for r in rows:
        if len(r) >= 3:
            res.append((*r[:-1], overrides.get(r[0], r[-1])))
        else:
            res.append((r[0], overrides.get(r[0], r[1])))
    return res


def draw_gear_param_table(
    sheet,
    pos: Sequence[float] | None = None,
    rows: Sequence[Sequence[str]] | None = None,
    title: str | None = "直齿圆锥齿轮参数表",
    gear_type: str = "bevel",
    gear_params: Mapping | None = None,
    col1_w: float = 47.0,
    col2_w: float = 41.0,
    row_h: float = 6.7,
    header_h: float = 7.5,
    anchor: str = "top_right",
    compact: bool = False,
    sym_col_w: float = 14.0,
) -> tuple[float, float, float, float]:
    """
    绘制国标齿轮/链轮/棘轮参数表，默认自动贴合内图框右上角（anchor="top_right"）。
    - gear_type 支持 bevel / spur / helical / worm / worm_wheel / sprocket（GB/T 1243-2024）/ ratchet / custom；
    - 支持 2 列 (项目名, 数值) 或 3 列 (项目名, 代号, 数值) 行格式；
    - title=None 或 "" 时跳过标题行，直接输出无标题紧凑参数简表；
    - compact=True 时输出 4 行标准精简参数表（模数/齿数/压力角/精度等级）。
    返回包围盒 (xmin, ymin, xmax, ymax)。
    """
    if rows is None:
        table_rows: list[tuple[str, ...]] = build_gear_params(gear_type, compact=compact, **(dict(gear_params or {})))
    else:
        table_rows = [tuple(str(c) for c in r) for r in rows]

    is_3col = bool(table_rows) and all(len(r) >= 3 for r in table_rows)
    has_title = bool(title and str(title).strip())
    eff_header_h = float(header_h) if has_title else 0.0
    col_ws = [float(col1_w), float(sym_col_w), float(col2_w)] if is_3col else [float(col1_w), float(col2_w)]
    total_w = sum(col_ws)
    total_h = eff_header_h + len(table_rows) * float(row_h)

    if pos is None:
        _, _, x1, y1 = sheet.inner_rect
        x0 = x1 - total_w
        y_top = y1
    else:
        px, py = float(pos[0]), float(pos[1])
        if anchor == "top_right":
            x0 = px - total_w
            y_top = py
        else:
            x0 = px
            y_top = py

    y_bot = y_top - total_h
    _draw_table_box(sheet, x0, y_bot, total_w, total_h, lw_mm=0.55, dxf_layer="TEXT")

    y_head_bot = y_top - eff_header_h
    if has_title:
        sheet.draw_line((x0, y_head_bot), (x0 + total_w, y_head_bot), kind="visible", lw_mm=0.45, zorder=6)
        title_pt = _fit_cell_font_pt(sheet, str(title), total_w, 9.5, min_pt=7.2)
        sheet._text(x0 + total_w * 0.5, y_top - eff_header_h * 0.5, str(title), size_pt=title_pt, weight="bold", zorder=8)

    vx = x0
    for cw in col_ws[:-1]:
        vx += cw
        sheet.draw_line((vx, y_bot), (vx, y_head_bot), kind="thin", lw_mm=0.25, zorder=6)

    for idx, row_vals in enumerate(table_rows):
        ry_top = y_head_bot - idx * row_h
        ry_bot = ry_top - row_h
        ym = 0.5 * (ry_top + ry_bot)
        if idx > 0:
            sheet.draw_line((x0, ry_top), (x0 + total_w, ry_top), kind="thin", lw_mm=0.22, zorder=6)
        vx = x0
        for c_i, cw in enumerate(col_ws):
            cell_txt = str(row_vals[c_i]) if c_i < len(row_vals) else ""
            base_pt = 8.0 if c_i == 0 else (7.8 if is_3col and c_i == 1 else 8.2)
            min_pt = 6.0 if c_i == 0 else 5.6
            pt = _fit_cell_font_pt(sheet, cell_txt, cw, base_pt, min_pt=min_pt)
            sheet._text(vx + cw * 0.5, ym, cell_txt, size_pt=pt, ha="center", va="center", zorder=8)
            vx += cw

    bbox = (x0, y_bot, x0 + total_w, y_top)
    if hasattr(sheet, "_record_annotation"):
        sheet._record_annotation("gear_param_table", bbox=bbox, title=title or "", row_count=len(table_rows))
    return bbox


def draw_generic_table(
    sheet,
    pos: Sequence[float],
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    col_widths: Sequence[float] | None = None,
    row_h: float = 6.0,
    header_h: float = 6.8,
    title: str | None = None,
    anchor: str = "top_left",
    header_size_pt: float = 8.2,
    cell_size_pt: float = 7.8,
) -> tuple[float, float, float, float]:
    """
    绘制通用国标多列工程数据表（如系列零件参数表：件号|D|a|s，或孔槽坐标表）。
    返回包围盒 (xmin, ymin, xmax, ymax)。
    """
    hdrs = [str(h) for h in headers]
    n_cols = len(hdrs)
    if n_cols == 0:
        raise ValueError("headers 不能为空")
    widths = [float(w) for w in col_widths] if col_widths is not None else [22.0] * n_cols
    if len(widths) != n_cols:
        raise ValueError("col_widths 长度必须与 headers 一致")

    total_w = sum(widths)
    has_title = bool(title and str(title).strip())
    title_h = float(header_h) if has_title else 0.0
    norm_rows = [[str(c) for c in list(r)[:n_cols]] + [""] * max(0, n_cols - len(list(r))) for r in rows]
    total_h = title_h + float(header_h) + len(norm_rows) * float(row_h)

    px, py = float(pos[0]), float(pos[1])
    x0 = (px - total_w) if anchor == "top_right" else px
    y_top = py
    y_bot = y_top - total_h
    _draw_table_box(sheet, x0, y_bot, total_w, total_h, lw_mm=0.55, dxf_layer="TEXT")

    y_hdr_top = y_top - title_h
    if has_title:
        sheet.draw_line((x0, y_hdr_top), (x0 + total_w, y_hdr_top), kind="visible", lw_mm=0.42, zorder=6)
        t_pt = _fit_cell_font_pt(sheet, str(title), total_w, header_size_pt + 0.8, min_pt=6.8)
        sheet._text(x0 + total_w * 0.5, y_top - title_h * 0.5, str(title), size_pt=t_pt, weight="bold", zorder=8)

    y_hdr_bot = y_hdr_top - float(header_h)
    sheet.draw_line((x0, y_hdr_bot), (x0 + total_w, y_hdr_bot), kind="visible", lw_mm=0.45, zorder=6)

    vx = x0
    for c_i, (h_txt, cw) in enumerate(zip(hdrs, widths)):
        if c_i > 0:
            sheet.draw_line((vx, y_bot), (vx, y_hdr_top), kind="thin", lw_mm=0.22, zorder=6)
        h_pt = _fit_cell_font_pt(sheet, h_txt, cw, header_size_pt, min_pt=5.8)
        sheet._text(vx + cw * 0.5, 0.5 * (y_hdr_top + y_hdr_bot), h_txt, size_pt=h_pt, weight="bold", zorder=8)
        vx += cw

    for r_idx, r_vals in enumerate(norm_rows):
        ry_top = y_hdr_bot - r_idx * float(row_h)
        ry_bot = ry_top - float(row_h)
        if r_idx > 0:
            sheet.draw_line((x0, ry_top), (x0 + total_w, ry_top), kind="thin", lw_mm=0.20, zorder=6)
        vx = x0
        for val, cw in zip(r_vals, widths):
            pt = _fit_cell_font_pt(sheet, val, cw, cell_size_pt, min_pt=5.4)
            sheet._text(vx + cw * 0.5, 0.5 * (ry_top + ry_bot), val, size_pt=pt, zorder=8)
            vx += cw

    bbox = (x0, y_bot, x0 + total_w, y_top)
    if hasattr(sheet, "_record_annotation"):
        sheet._record_annotation("generic_table", bbox=bbox, title=title or "", row_count=len(norm_rows))
    return bbox


def draw_hole_table(
    sheet,
    pos: Sequence[float],
    holes: Sequence[Mapping | Sequence],
    title: str = "孔槽规格及定位明细表",
    anchor: str = "top_left",
    row_h: float = 5.8,
) -> tuple[float, float, float, float]:
    """绘制标准化孔表/槽表（含孔号、部位/基准、规格、数量、定位坐标），适配密集孔槽及 3D 打印外壳图。"""
    headers = ["孔号", "部位/基准", "规格", "数量", "定位尺寸 (mm)"]
    widths = [12.0, 24.0, 28.0, 10.0, 38.0]
    norm_rows = []
    for idx, h in enumerate(holes, start=1):
        if isinstance(h, Mapping):
            norm_rows.append([
                str(h.get("id", f"H{idx}")),
                str(h.get("datum", h.get("location", "底面/边"))),
                str(h.get("spec", h.get("specification", ""))),
                str(h.get("count", 1)),
                str(h.get("pos", h.get("coords", ""))),
            ])
        else:
            seq = [str(v) for v in h]
            norm_rows.append((seq + [""] * 5)[:5])
    return draw_generic_table(
        sheet,
        pos=pos,
        headers=headers,
        rows=norm_rows,
        col_widths=widths,
        row_h=row_h,
        header_h=6.4,
        title=title,
        anchor=anchor,
        header_size_pt=7.8,
        cell_size_pt=7.4,
    )


def draw_parts_list(
    sheet,
    tb_bbox: Sequence[float],
    rows: Sequence[Sequence[str] | Mapping[str, str]],
    columns: Sequence[tuple[str, float]] | None = None,
    row_h: float = 5.4,
    bottom_up: bool = True,
    header_size_pt: float = 7.4,
    cell_size_pt: float = 6.8,
    gb_full: bool = False,
    max_height: float | None = None,
) -> tuple[float, float, float, float]:
    """
    绘制符合 GB/T 10609.2-2009 的装配图明细栏，默认紧贴标题栏顶边自下而上排布。
    - tb_bbox: draw_border_and_title_block 返回的 (tx0, ty0, tx1, ty1)；
    - gb_full=True: 启用 8 列国标完整格式（含二级合并表头“质量 -> 单件/总计”）；
    - max_height: 若高度超出上限则自动向左侧紧邻位置续表（默认取至顶图框留白 10mm）；
    返回整体明细栏包围盒 (xmin, ymin, xmax, ymax)。
    """
    tx0_init, _, tx1_init, ty1 = [float(v) for v in tb_bbox]
    tb_w = tx1_init - tx0_init

    if gb_full and columns is None:
        raw_cols = [
            ("序号", 8.0),
            ("代号", 32.0),
            ("名称", 38.0),
            ("数量", 8.0),
            ("材料", 24.0),
            ("单件", 10.0),
            ("总计", 10.0),
            ("备注", 20.0),
        ]
    else:
        default_cols = [
            ("序号", 9.0),
            ("代号", 33.0),
            ("名称", 38.0),
            ("数量", 9.0),
            ("材料", 24.0),
            ("备注", 27.0),
        ]
        raw_cols = list(columns) if columns is not None else default_cols

    base_sum = sum(cw for _, cw in raw_cols)
    scale_x = tb_w / base_sum if base_sum > 1e-6 else 1.0
    cols = [(name, round(cw * scale_x, 3)) for name, cw in raw_cols]
    if cols:
        diff_w = tb_w - sum(cw for _, cw in cols)
        cols[-1] = (cols[-1][0], cols[-1][1] + diff_w)

    norm_rows: list[list[str]] = []
    for r in rows:
        if isinstance(r, Mapping):
            norm_rows.append([str(r.get(cname, "")) for cname, _ in cols])
        else:
            vals = [str(v) for v in r]
            while len(vals) < len(cols):
                vals.append("")
            norm_rows.append(vals[: len(cols)])

    header_rows = 2 if (gb_full and columns is None) else 1
    head_h = header_rows * float(row_h)
    y_frame_bot = float(sheet.inner_rect[1])
    eff_max_h_first = float(max_height) if max_height is not None else max(head_h + row_h * 4, sheet.inner_rect[3] - ty1 - 10.0)
    eff_max_h_cont = float(max_height) if max_height is not None else max(head_h + row_h * 4, sheet.inner_rect[3] - y_frame_bot - 10.0)
    cap_first = max(1, int((eff_max_h_first - head_h) // float(row_h)))
    cap_cont = max(1, int((eff_max_h_cont - head_h) // float(row_h)))

    chunks: list[list[list[str]]] = []
    if not norm_rows:
        chunks.append([])
    else:
        chunks.append(norm_rows[:cap_first])
        cursor = cap_first
        while cursor < len(norm_rows):
            chunks.append(norm_rows[cursor : cursor + cap_cont])
            cursor += cap_cont

    all_boxes: list[tuple[float, float, float, float]] = []
    x_left_limit = sheet.inner_rect[0] + 2.0
    for c_idx, chunk in enumerate(chunks):
        bx0 = tx0_init - c_idx * tb_w
        if c_idx > 0 and bx0 < x_left_limit:
            break
        bx1 = bx0 + tb_w
        # GB/T 10609.2-2009：主列紧贴标题栏顶边 ty1；向左续列底边紧贴下内图框线 y_frame_bot
        base_y = ty1 if c_idx == 0 else y_frame_bot
        total_h = head_h + len(chunk) * float(row_h)
        top_y = base_y + total_h
        _draw_table_box(sheet, bx0, base_y, tb_w, total_h, lw_mm=0.65, dxf_layer="TITLEBLOCK")

        # 竖直列线（gb_full 下，“单件”与“总计”之间竖线仅在表头下半行及数据区绘制）
        vx = bx0
        for _col_i, (cname, cw) in enumerate(cols[:-1]):
            vx += cw
            if gb_full and columns is None and cname == "单件":
                if bottom_up:
                    sheet.draw_line((vx, base_y), (vx, base_y + row_h), kind="thin", lw_mm=0.22, zorder=6)
                    sheet.draw_line((vx, base_y + head_h), (vx, top_y), kind="thin", lw_mm=0.22, zorder=6)
                else:
                    sheet.draw_line((vx, base_y), (vx, top_y - row_h), kind="thin", lw_mm=0.22, zorder=6)
            else:
                sheet.draw_line((vx, base_y), (vx, top_y), kind="thin", lw_mm=0.22, zorder=6)

        # 横向数据分隔线
        dir_y = 1.0 if bottom_up else -1.0
        y_sep = (base_y + head_h) if bottom_up else (top_y - head_h)
        sheet.draw_line((bx0, y_sep), (bx1, y_sep), kind="visible", lw_mm=0.50, zorder=6)
        if header_rows == 2:
            qx0 = bx0 + sum(cw for _, cw in cols[:5])
            qx1 = qx0 + cols[5][1] + cols[6][1]
            y_sub_sep = (base_y + row_h) if bottom_up else (top_y - row_h)
            sheet.draw_line((qx0, y_sub_sep), (qx1, y_sub_sep), kind="thin", lw_mm=0.22, zorder=6)
        for idx in range(1, len(chunk)):
            ry = y_sep + dir_y * idx * row_h
            sheet.draw_line((bx0, ry), (bx1, ry), kind="thin", lw_mm=0.22, zorder=6)

        # 表头文字
        vx = bx0
        if header_rows == 2:
            for col_i, (title_col, cw) in enumerate(cols):
                if col_i in (5, 6):
                    y_sub = (base_y + row_h * 0.5) if bottom_up else (top_y - 1.5 * row_h)
                    pt = _fit_cell_font_pt(sheet, title_col, cw, header_size_pt * 0.9, min_pt=5.2)
                    sheet._text(vx + cw * 0.5, y_sub, title_col, size_pt=pt, weight="bold", zorder=7)
                else:
                    y_mid = (base_y + row_h) if bottom_up else (top_y - row_h)
                    pt = _fit_cell_font_pt(sheet, title_col, cw, header_size_pt, min_pt=5.6)
                    sheet._text(vx + cw * 0.5, y_mid, title_col, size_pt=pt, weight="bold", zorder=7)
                vx += cw
            qx0 = bx0 + sum(cw for _, cw in cols[:5])
            qw = cols[5][1] + cols[6][1]
            y_mass = (base_y + 1.5 * row_h) if bottom_up else (top_y - 0.5 * row_h)
            sheet._text(qx0 + qw * 0.5, y_mass, "质量", size_pt=header_size_pt, weight="bold", zorder=7)
        else:
            head_ym = (base_y + row_h * 0.5) if bottom_up else (top_y - row_h * 0.5)
            for title_col, cw in cols:
                pt = _fit_cell_font_pt(sheet, title_col, cw, header_size_pt, min_pt=5.6)
                sheet._text(vx + cw * 0.5, head_ym, title_col, size_pt=pt, weight="bold", zorder=7)
                vx += cw

        # 数据行
        for idx, row_vals in enumerate(chunk):
            ym = (base_y + head_h + (idx + 0.5) * row_h) if bottom_up else (top_y - head_h - (idx + 0.5) * row_h)
            vx = bx0
            for val, (_, cw) in zip(row_vals, cols):
                pt = _fit_cell_font_pt(sheet, val, cw, cell_size_pt, min_pt=5.2)
                sheet._text(vx + cw * 0.5, ym, val, size_pt=pt, zorder=7)
                vx += cw

        all_boxes.append((bx0, base_y, bx1, top_y))

    bbox = (
        min(b[0] for b in all_boxes),
        min(b[1] for b in all_boxes),
        max(b[2] for b in all_boxes),
        max(b[3] for b in all_boxes),
    )
    if hasattr(sheet, "_record_annotation"):
        sheet._record_annotation("parts_list", bbox=bbox, row_count=len(norm_rows), bottom_up=bottom_up, chunks=len(all_boxes))
    return bbox


def add_part_number(
    sheet,
    num: str | int,
    target_pt: Sequence[float],
    shelf_pt: Sequence[float],
    shelf_len: float = 5.0,
    shelf_dir: int = 1,
    end_style: str = "dot",
    size_pt: float = 10.5,
    elbow_pt: Sequence[float] | None = None,
) -> tuple[float, float, float, float]:
    """
    绘制符合 GB/T 4458.2 的单个零件序号指引线（默认 10.5pt 大于尺寸数字 9.0pt）。
    - end_style="dot"（默认）：实体内起止用涂黑圆点（r=0.52mm）；
    - end_style="arrow"：薄板或轮廓边缘用箭头指向；
    - elbow_pt: 可选中间折点 (ex, ey)，避让相邻零件轮廓。
    返回横线与文字包围盒近似 (xmin, ymin, xmax, ymax)。
    """
    tx, ty = float(target_pt[0]), float(target_pt[1])
    sx, sy = float(shelf_pt[0]), float(shelf_pt[1])
    num_str = str(num).strip()
    eff_len = max(float(shelf_len), sheet._est_text_width_mm(num_str, size_pt) + 2.4)
    x_end = sx + (1.0 if shelf_dir >= 0 else -1.0) * eff_len

    first_hop = (float(elbow_pt[0]), float(elbow_pt[1])) if elbow_pt is not None else (sx, sy)
    _draw_part_leader_tip(sheet, (tx, ty), first_hop, end_style=end_style)
    if elbow_pt is not None:
        sheet.draw_line(first_hop, (sx, sy), kind="thin", lw_mm=0.22, zorder=8)

    sheet.draw_line((sx, sy), (x_end, sy), kind="thin", lw_mm=0.25, zorder=8)
    mx = 0.5 * (sx + x_end)
    sheet._text(mx, sy + 0.85, num_str, size_pt=size_pt, ha="center", va="bottom", zorder=9)

    bbox = (min(sx, x_end), sy - 0.3, max(sx, x_end), sy + 4.8)
    if hasattr(sheet, "_record_annotation"):
        sheet._record_annotation("part_number", bbox=bbox, num=num_str, target=(tx, ty), shelf=(sx, sy))
    return bbox


def add_group_part_numbers(
    sheet,
    nums: Sequence[str | int],
    target_pt: Sequence[float],
    elbow_pt: Sequence[float],
    shelf_len: float = 5.5,
    shelf_dir: int = 1,
    step_y: float = 5.8,
    end_style: str = "dot",
    size_pt: float = 10.5,
) -> list[tuple[float, float, float, float]]:
    """
    绘制 GB/T 4458.2 公共指引线成组零件序号（如 螺栓/垫圈/螺母 共用一条指引线，竖直阶梯排列横线）。
    """
    tx, ty = float(target_pt[0]), float(target_pt[1])
    ex, ey = float(elbow_pt[0]), float(elbow_pt[1])
    _draw_part_leader_tip(sheet, (tx, ty), (ex, ey), end_style=end_style)

    n_items = len(nums)
    if n_items == 0:
        return []
    sign_y = 1.0 if ey >= ty else -1.0
    if n_items > 1:
        y_last = ey + sign_y * (n_items - 1) * step_y
        sheet.draw_line((ex, ey), (ex, y_last), kind="thin", lw_mm=0.22, zorder=8)

    boxes = []
    for idx, num in enumerate(nums):
        sy = ey + sign_y * idx * step_y
        num_str = str(num).strip()
        eff_len = max(float(shelf_len), sheet._est_text_width_mm(num_str, size_pt) + 2.4)
        x_end = ex + (1.0 if shelf_dir >= 0 else -1.0) * eff_len
        sheet.draw_line((ex, sy), (x_end, sy), kind="thin", lw_mm=0.25, zorder=8)
        sheet._text(0.5 * (ex + x_end), sy + 0.85, num_str, size_pt=size_pt, ha="center", va="bottom", zorder=9)
        boxes.append((min(ex, x_end), sy - 0.3, max(ex, x_end), sy + 4.8))
    return boxes


def draw_part_numbers(
    sheet,
    items: Iterable[Mapping | Sequence],
    row_y: float | None = None,
    col_x: float | None = None,
    side: str = "top",
    min_gap: float = 10.0,
    shelf_len: float = 5.0,
    shelf_dir: int = 1,
    size_pt: float = 10.5,
) -> list[dict]:
    """
    批量绘制防交叉零件序号指引线（支持四周排布：side="top" | "bottom" | "left" | "right"）。

    items 中每项支持：
    - dict: {"num": "1", "target": (x, y), "shelf_x": optional, "shelf_y": optional, "elbow": optional, "end_style": "dot"|"arrow"}
    - tuple/list: (num, target_pt) 或 (num, target_pt, shelf_x) 或 (num, target_pt, shelf_x, shelf_y)
    """
    parsed: list[dict] = []
    for it in items:
        if isinstance(it, Mapping):
            parsed.append({
                "num": str(it["num"]),
                "target": (float(it["target"][0]), float(it["target"][1])),
                "shelf_x": float(it["shelf_x"]) if it.get("shelf_x") is not None else (col_x if side in ("left", "right") else None),
                "shelf_y": float(it["shelf_y"]) if it.get("shelf_y") is not None else (row_y if side in ("top", "bottom") else None),
                "elbow": tuple(it["elbow"]) if it.get("elbow") is not None else None,
                "end_style": str(it.get("end_style", "dot")),
                "shelf_dir": int(it.get("shelf_dir", (-1 if side == "left" else shelf_dir))),
            })
        else:
            seq = list(it)
            parsed.append({
                "num": str(seq[0]),
                "target": (float(seq[1][0]), float(seq[1][1])),
                "shelf_x": float(seq[2]) if len(seq) >= 3 and seq[2] is not None else (col_x if side in ("left", "right") else None),
                "shelf_y": float(seq[3]) if len(seq) >= 4 and seq[3] is not None else (row_y if side in ("top", "bottom") else None),
                "elbow": None,
                "end_style": "dot",
                "shelf_dir": -1 if side == "left" else shelf_dir,
            })

    if not parsed:
        return []

    x_left, y_bot, x_right, y_top = sheet.inner_rect
    if side in ("left", "right"):
        default_x = (x_left + 12.0 + shelf_len) if side == "left" else (x_right - 12.0 - shelf_len)
        parsed.sort(key=lambda d: (d["shelf_y"] if d["shelf_y"] is not None else d["target"][1]))
        auto_y = [i for i, d in enumerate(parsed) if d["shelf_y"] is None]
        if auto_y:
            cur_y = max(y_bot + 10.0, parsed[0]["target"][1] - 4.0)
            for d in parsed:
                if d["shelf_y"] is None:
                    sy = max(cur_y, d["target"][1])
                    d["shelf_y"] = sy
                    cur_y = sy + min_gap
                else:
                    cur_y = max(cur_y, d["shelf_y"] + min_gap)
            max_sy = max(d["shelf_y"] for d in parsed)
            limit_y = y_top - 8.0
            if max_sy > limit_y:
                shift = max_sy - limit_y
                for d in parsed:
                    d["shelf_y"] = max(y_bot + 6.0, d["shelf_y"] - shift)
        for d in parsed:
            if d["shelf_x"] is None:
                d["shelf_x"] = default_x
    else:
        default_y = (y_top - 16.0) if side == "top" else (y_bot + 52.0)
        parsed.sort(key=lambda d: (d["shelf_x"] if d["shelf_x"] is not None else d["target"][0]))
        auto_indices = [i for i, d in enumerate(parsed) if d["shelf_x"] is None]
        if auto_indices:
            cur_x = max(x_left + 8.0, parsed[0]["target"][0] - 4.0)
            for d in parsed:
                if d["shelf_x"] is None:
                    sx = max(cur_x, d["target"][0])
                    d["shelf_x"] = sx
                    cur_x = sx + min_gap
                else:
                    cur_x = max(cur_x, d["shelf_x"] + min_gap)
            max_sx = max(d["shelf_x"] for d in parsed)
            limit_x = x_right - shelf_len - 6.0
            if max_sx > limit_x:
                shift = max_sx - limit_x
                for d in parsed:
                    if d["shelf_x"] is not None:
                        d["shelf_x"] = max(x_left + 4.0, d["shelf_x"] - shift)
        for d in parsed:
            if d["shelf_y"] is None:
                d["shelf_y"] = default_y

    results = []
    for d in parsed:
        sy = float(d["shelf_y"])
        sx = float(d["shelf_x"])
        tx, ty = d["target"]
        bbox = add_part_number(
            sheet,
            num=d["num"],
            target_pt=(tx, ty),
            shelf_pt=(sx, sy),
            shelf_len=shelf_len,
            shelf_dir=d["shelf_dir"],
            end_style=d["end_style"],
            size_pt=size_pt,
            elbow_pt=d["elbow"],
        )
        ang = abs(math.degrees(math.atan2(sy - ty, sx - tx)))
        warn = None
        if abs(ang - 45.0) < 5.5 or abs(ang - 135.0) < 5.5:
            warn = f"序号 {d['num']} 指引线倾角 {ang:.1f}° 接近 45° 剖面线方向，建议微调横坐标错开"
        results.append({
            "num": d["num"],
            "target": (tx, ty),
            "shelf": (sx, sy),
            "bbox": bbox,
            "angle_deg": round(ang, 1),
            "warning": warn,
        })
    return results
