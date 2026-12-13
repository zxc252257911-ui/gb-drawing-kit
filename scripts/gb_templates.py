# -*- coding: utf-8 -*-
"""
GB/T 机械工程图 3.0 轴类、标准件与局部视图参数化模板库。

内置：
1. 国标查表常量：
   - GB_KEYWAY_TABLE（GB/T 1095-2003 / GB/T 1096-2003 普通平键键槽尺寸及公差）
   - GB_HEX_BOLT_TABLE（GB/T 5783 六角头螺栓尺寸）
   - GB_UNDERCUT_TABLE（GB/T 6403.5 砂轮越程槽/退刀槽参考尺寸）
2. 零件与局部视图模板：
   - draw_stepped_shaft：参数化阶梯轴主视图（含倒角、轴肩、键槽圆柱交线）
   - draw_blind_threaded_hole_section：轴端盲螺纹孔局部剖（大径细实线、小径粗实线、120° 锥底、波浪分界线）
   - add_threaded_hole_callout：双行国标孔深符号螺纹孔引线标注
   - draw_keyway_section_view：移出断面图（含查表键槽、可选中心孔/螺纹孔、双向剖面线、公差与粗糙度）
   - draw_hub_keyway_view：齿轮/联轴器轮毂键槽视图（右视图孔槽 + 公差 + 基准 + 对称度 + 粗糙度）
   - draw_undercut_detail_view：砂轮越程槽/退刀槽局部放大图（含自动圈出标号与分式比例标题）
3. 装配图标准件参数化绘制（支持自定义 tf 坐标映射与比例）：
   - draw_hex_bolt / draw_hex_nut / draw_flat_key / draw_rolling_bearing / draw_felt_seal
"""

from __future__ import annotations

import math
from typing import Callable, Mapping, Sequence

from matplotlib.patches import Circle, Polygon

try:
    from ._gb_common import mm_lw
except ImportError:
    from _gb_common import mm_lw

# ----------------------------------------------------------------------
# 1. 国标标准尺寸查表常量
# ----------------------------------------------------------------------

# GB/T 1095-2003 / GB/T 1096-2003 普通平键及键槽剖面尺寸 (d_min, d_max]: dict
GB_KEYWAY_TABLE: list[tuple[float, float, dict[str, float | str]]] = [
    (6.0, 8.0, {"b": 2.0, "h": 2.0, "t1": 1.2, "t2": 1.0, "t1_tol": 0.1, "t2_tol": 0.1, "b_tol_n9_up": "-0.004", "b_tol_n9_lo": "-0.029", "b_tol_n9": "-0.029", "b_tol_js9": "±0.0125"}),
    (8.0, 10.0, {"b": 3.0, "h": 3.0, "t1": 1.8, "t2": 1.4, "t1_tol": 0.1, "t2_tol": 0.1, "b_tol_n9_up": "-0.004", "b_tol_n9_lo": "-0.029", "b_tol_n9": "-0.029", "b_tol_js9": "±0.0125"}),
    (10.0, 12.0, {"b": 4.0, "h": 4.0, "t1": 2.5, "t2": 1.8, "t1_tol": 0.1, "t2_tol": 0.1, "b_tol_n9_up": "0", "b_tol_n9_lo": "-0.030", "b_tol_n9": "-0.030", "b_tol_js9": "±0.015"}),
    (12.0, 17.0, {"b": 5.0, "h": 5.0, "t1": 3.0, "t2": 2.3, "t1_tol": 0.1, "t2_tol": 0.1, "b_tol_n9_up": "0", "b_tol_n9_lo": "-0.030", "b_tol_n9": "-0.030", "b_tol_js9": "±0.015"}),
    (17.0, 22.0, {"b": 6.0, "h": 6.0, "t1": 3.5, "t2": 2.8, "t1_tol": 0.1, "t2_tol": 0.1, "b_tol_n9_up": "0", "b_tol_n9_lo": "-0.030", "b_tol_n9": "-0.030", "b_tol_js9": "±0.015"}),
    (22.0, 30.0, {"b": 8.0, "h": 7.0, "t1": 4.0, "t2": 3.3, "t1_tol": 0.2, "t2_tol": 0.2, "b_tol_n9_up": "0", "b_tol_n9_lo": "-0.036", "b_tol_n9": "-0.036", "b_tol_js9": "±0.018"}),
    (30.0, 38.0, {"b": 10.0, "h": 8.0, "t1": 5.0, "t2": 3.3, "t1_tol": 0.2, "t2_tol": 0.2, "b_tol_n9_up": "0", "b_tol_n9_lo": "-0.036", "b_tol_n9": "-0.036", "b_tol_js9": "±0.018"}),
    (38.0, 44.0, {"b": 12.0, "h": 8.0, "t1": 5.0, "t2": 3.3, "t1_tol": 0.2, "t2_tol": 0.2, "b_tol_n9_up": "0", "b_tol_n9_lo": "-0.043", "b_tol_n9": "-0.043", "b_tol_js9": "±0.0215"}),
    (44.0, 50.0, {"b": 14.0, "h": 9.0, "t1": 5.5, "t2": 3.8, "t1_tol": 0.2, "t2_tol": 0.2, "b_tol_n9_up": "0", "b_tol_n9_lo": "-0.043", "b_tol_n9": "-0.043", "b_tol_js9": "±0.0215"}),
    (50.0, 58.0, {"b": 16.0, "h": 10.0, "t1": 6.0, "t2": 4.3, "t1_tol": 0.2, "t2_tol": 0.2, "b_tol_n9_up": "0", "b_tol_n9_lo": "-0.043", "b_tol_n9": "-0.043", "b_tol_js9": "±0.0215"}),
    (58.0, 65.0, {"b": 18.0, "h": 11.0, "t1": 7.0, "t2": 4.4, "t1_tol": 0.2, "t2_tol": 0.2, "b_tol_n9_up": "0", "b_tol_n9_lo": "-0.043", "b_tol_n9": "-0.043", "b_tol_js9": "±0.0215"}),
    (65.0, 75.0, {"b": 20.0, "h": 12.0, "t1": 7.5, "t2": 4.9, "t1_tol": 0.2, "t2_tol": 0.2, "b_tol_n9_up": "0", "b_tol_n9_lo": "-0.052", "b_tol_n9": "-0.052", "b_tol_js9": "±0.026"}),
    (75.0, 85.0, {"b": 22.0, "h": 14.0, "t1": 9.0, "t2": 5.4, "t1_tol": 0.2, "t2_tol": 0.2, "b_tol_n9_up": "0", "b_tol_n9_lo": "-0.052", "b_tol_n9": "-0.052", "b_tol_js9": "±0.026"}),
    (85.0, 95.0, {"b": 25.0, "h": 14.0, "t1": 9.0, "t2": 5.4, "t1_tol": 0.2, "t2_tol": 0.2, "b_tol_n9_up": "0", "b_tol_n9_lo": "-0.052", "b_tol_n9": "-0.052", "b_tol_js9": "±0.026"}),
    (95.0, 110.0, {"b": 28.0, "h": 16.0, "t1": 10.0, "t2": 6.4, "t1_tol": 0.2, "t2_tol": 0.2, "b_tol_n9_up": "0", "b_tol_n9_lo": "-0.052", "b_tol_n9": "-0.052", "b_tol_js9": "±0.026"}),
]

# GB/T 276 深沟球轴承与 GB/T 297 圆锥滚子轴承常用型号外形尺寸
GB_BEARING_TABLE: dict[str, dict[str, float | str]] = {
    "6000": {"d": 10.0, "D": 26.0, "B": 8.0, "kind": "deep_groove"},
    "6001": {"d": 12.0, "D": 28.0, "B": 8.0, "kind": "deep_groove"},
    "6002": {"d": 15.0, "D": 32.0, "B": 9.0, "kind": "deep_groove"},
    "6003": {"d": 17.0, "D": 35.0, "B": 10.0, "kind": "deep_groove"},
    "6004": {"d": 20.0, "D": 42.0, "B": 12.0, "kind": "deep_groove"},
    "6005": {"d": 25.0, "D": 47.0, "B": 12.0, "kind": "deep_groove"},
    "6006": {"d": 30.0, "D": 55.0, "B": 13.0, "kind": "deep_groove"},
    "6007": {"d": 35.0, "D": 62.0, "B": 14.0, "kind": "deep_groove"},
    "6008": {"d": 40.0, "D": 68.0, "B": 15.0, "kind": "deep_groove"},
    "6200": {"d": 10.0, "D": 30.0, "B": 9.0, "kind": "deep_groove"},
    "6201": {"d": 12.0, "D": 32.0, "B": 10.0, "kind": "deep_groove"},
    "6202": {"d": 15.0, "D": 35.0, "B": 11.0, "kind": "deep_groove"},
    "6203": {"d": 17.0, "D": 40.0, "B": 12.0, "kind": "deep_groove"},
    "6204": {"d": 20.0, "D": 47.0, "B": 14.0, "kind": "deep_groove"},
    "6205": {"d": 25.0, "D": 52.0, "B": 15.0, "kind": "deep_groove"},
    "6206": {"d": 30.0, "D": 62.0, "B": 16.0, "kind": "deep_groove"},
    "6207": {"d": 35.0, "D": 72.0, "B": 17.0, "kind": "deep_groove"},
    "6208": {"d": 40.0, "D": 80.0, "B": 18.0, "kind": "deep_groove"},
    "6300": {"d": 10.0, "D": 35.0, "B": 11.0, "kind": "deep_groove"},
    "6301": {"d": 12.0, "D": 37.0, "B": 12.0, "kind": "deep_groove"},
    "6302": {"d": 15.0, "D": 42.0, "B": 13.0, "kind": "deep_groove"},
    "6303": {"d": 17.0, "D": 47.0, "B": 14.0, "kind": "deep_groove"},
    "6304": {"d": 20.0, "D": 52.0, "B": 15.0, "kind": "deep_groove"},
    "6305": {"d": 25.0, "D": 62.0, "B": 17.0, "kind": "deep_groove"},
    "6306": {"d": 30.0, "D": 72.0, "B": 19.0, "kind": "deep_groove"},
    "30204": {"d": 20.0, "D": 47.0, "B": 15.25, "kind": "tapered_roller"},
    "30205": {"d": 25.0, "D": 52.0, "B": 16.25, "kind": "tapered_roller"},
    "30206": {"d": 30.0, "D": 62.0, "B": 17.25, "kind": "tapered_roller"},
    "30207": {"d": 35.0, "D": 72.0, "B": 18.25, "kind": "tapered_roller"},
    "30208": {"d": 40.0, "D": 80.0, "B": 19.75, "kind": "tapered_roller"},
}


def lookup_bearing(code: str | int) -> dict[str, float | str]:
    """按轴承代号查询 GB/T 276/297 标准外形尺寸 (d, D, B, kind)。"""
    key = str(code).strip()
    if key not in GB_BEARING_TABLE:
        raise KeyError(f"未收录轴承型号 '{code}'，支持: {sorted(GB_BEARING_TABLE.keys())}")
    return dict(GB_BEARING_TABLE[key])

# GB/T 5783 六角头螺栓常用规格
GB_HEX_BOLT_TABLE: dict[str, dict[str, float]] = {
    "M4": {"d": 4.0, "s_flat": 7.0, "k_head": 2.8, "d_minor": 3.24, "pitch": 0.7},
    "M5": {"d": 5.0, "s_flat": 8.0, "k_head": 3.5, "d_minor": 4.13, "pitch": 0.8},
    "M6": {"d": 6.0, "s_flat": 10.0, "k_head": 4.0, "d_minor": 4.92, "pitch": 1.0},
    "M8": {"d": 8.0, "s_flat": 13.0, "k_head": 5.3, "d_minor": 6.65, "pitch": 1.25},
    "M10": {"d": 10.0, "s_flat": 16.0, "k_head": 6.4, "d_minor": 8.38, "pitch": 1.5},
    "M12": {"d": 12.0, "s_flat": 18.0, "k_head": 7.5, "d_minor": 10.11, "pitch": 1.75},
    "M16": {"d": 16.0, "s_flat": 24.0, "k_head": 10.0, "d_minor": 13.84, "pitch": 2.0},
    "M20": {"d": 20.0, "s_flat": 30.0, "k_head": 12.5, "d_minor": 17.29, "pitch": 2.5},
}

# GB/T 6403.5 常用砂轮越程槽标准尺寸
GB_UNDERCUT_TABLE: dict[str, dict[str, float]] = {
    "R0.5": {"b": 2.0, "t": 0.3, "r": 0.5, "h": 0.3},
    "R1.0": {"b": 3.0, "t": 0.5, "r": 1.0, "h": 0.5},
    "R1.6": {"b": 4.0, "t": 0.5, "r": 1.6, "h": 0.5},
}

# GB/T 1144-2001 小径定心矩形花键常用标准规格 (轻系列 light / 中系列 medium)
GB_SPLINE_TABLE: dict[str, list[dict[str, float | int | str]]] = {
    "light": [
        {"N": 6, "d": 23.0, "D": 26.0, "B": 6.0, "mark": "6×23×26×6"},
        {"N": 6, "d": 26.0, "D": 30.0, "B": 6.0, "mark": "6×26×30×6"},
        {"N": 6, "d": 28.0, "D": 32.0, "B": 7.0, "mark": "6×28×32×7"},
        {"N": 8, "d": 32.0, "D": 36.0, "B": 6.0, "mark": "8×32×36×6"},
        {"N": 8, "d": 36.0, "D": 40.0, "B": 7.0, "mark": "8×36×40×7"},
        {"N": 8, "d": 42.0, "D": 46.0, "B": 8.0, "mark": "8×42×46×8"},
        {"N": 8, "d": 46.0, "D": 50.0, "B": 9.0, "mark": "8×46×50×9"},
        {"N": 8, "d": 52.0, "D": 58.0, "B": 10.0, "mark": "8×52×58×10"},
    ],
    "medium": [
        {"N": 6, "d": 16.0, "D": 20.0, "B": 4.0, "mark": "6×16×20×4"},
        {"N": 6, "d": 21.0, "D": 25.0, "B": 5.0, "mark": "6×21×25×5"},
        {"N": 6, "d": 23.0, "D": 28.0, "B": 6.0, "mark": "6×23×28×6"},
        {"N": 6, "d": 26.0, "D": 32.0, "B": 6.0, "mark": "6×26×32×6"},
        {"N": 6, "d": 28.0, "D": 34.0, "B": 7.0, "mark": "6×28×34×7"},
        {"N": 8, "d": 32.0, "D": 38.0, "B": 6.0, "mark": "8×32×38×6"},
        {"N": 8, "d": 36.0, "D": 42.0, "B": 7.0, "mark": "8×36×42×7"},
        {"N": 8, "d": 42.0, "D": 48.0, "B": 8.0, "mark": "8×42×48×8"},
        {"N": 8, "d": 46.0, "D": 54.0, "B": 9.0, "mark": "8×46×54×9"},
        {"N": 8, "d": 52.0, "D": 60.0, "B": 10.0, "mark": "8×52×60×10"},
    ],
}


def lookup_spline(d_minor: float, series: str = "medium") -> dict[str, float | int | str]:
    """按花键小径 d_minor 与系列（'light'/'medium'）查询 GB/T 1144-2001 小径定心矩形花键规格及推荐配合公差带。"""
    key = (series or "medium").lower().strip()
    rows = GB_SPLINE_TABLE.get(key)
    if rows is None:
        raise KeyError(f"不支持的花键系列 '{series}'，可选: light / medium")
    for row in rows:
        if abs(float(row["d"]) - float(d_minor)) < 1e-6:
            res = dict(row)
            N_v = int(row["N"])
            d_v = float(row["d"])
            D_v = float(row["D"])
            B_v = float(row["B"])
            res["centering"] = "minor_diameter"
            res["std"] = "GB/T 1144-2001"
            res["inner_d"] = "H7"
            res["inner_D"] = "H10"
            res["inner_B"] = "H11"
            res["inner_B_precision"] = "H9"
            res["outer_d"] = "f7"
            res["outer_D"] = "a11"
            res["outer_B"] = "d10"
            res["inner_mark"] = f"{N_v}×{d_v:g}H7×{D_v:g}H10×{B_v:g}H11"
            res["outer_mark"] = f"{N_v}×{d_v:g}f7×{D_v:g}a11×{B_v:g}d10"
            return res
    supported = [int(r["d"]) for r in rows]
    raise KeyError(f"GB/T 1144-2001 ({key}) 未收录小径 d={d_minor}，常用小径: {supported}")


# GB/T 1800.2-2020 (ISO 286-2) 标准公差与常用孔/轴极限偏差查表（单位：μm，区间前不含后含 (d_lo, d_hi]）
GB_ISO_SIZE_BANDS: list[tuple[float, float]] = [
    (0.0, 3.0),
    (3.0, 6.0),
    (6.0, 10.0),
    (10.0, 18.0),
    (18.0, 30.0),
    (30.0, 50.0),
    (50.0, 80.0),
    (80.0, 120.0),
    (120.0, 180.0),
    (180.0, 250.0),
    (250.0, 315.0),
]

GB_ISO_IT_TABLE: dict[int, list[int]] = {
    5: [4, 5, 6, 8, 9, 11, 13, 15, 18, 20, 23],
    6: [6, 8, 9, 11, 13, 16, 19, 22, 25, 29, 32],
    7: [10, 12, 15, 18, 21, 25, 30, 35, 40, 46, 52],
    8: [14, 18, 22, 27, 33, 39, 46, 54, 63, 72, 81],
    9: [25, 30, 36, 43, 52, 62, 74, 87, 100, 115, 130],
    10: [40, 48, 58, 70, 84, 100, 120, 140, 160, 185, 210],
    11: [60, 75, 90, 110, 130, 160, 190, 220, 250, 290, 320],
}

GB_ISO_FUND_DEV: dict[str, list[int]] = {
    "f": [-6, -10, -13, -16, -20, -25, -30, -36, -43, -50, -56],
    "g": [-2, -4, -5, -6, -7, -9, -10, -12, -14, -15, -17],
    "k_fine": [0, 1, 1, 1, 2, 2, 2, 3, 3, 4, 4],
    "m_fine": [2, 4, 6, 7, 8, 9, 11, 13, 15, 17, 20],
    "n_fine": [4, 8, 10, 12, 15, 17, 20, 23, 27, 31, 34],
}


def _fmt_iso_dev_mm(dev_um: float) -> tuple[float, str]:
    """将微米偏差转为规范工程图毫米字符串（零写 '0'，其余保留 3 位小数，半微米如 .0125 去尾零）。"""
    if abs(dev_um) < 1e-6:
        return 0.0, "0"
    val_mm = dev_um / 1000.0
    sign = "+" if val_mm > 0 else "-"
    abs_um = abs(dev_um)
    if abs(abs_um - round(abs_um)) > 1e-4:
        s = f"{abs(val_mm):.4f}".rstrip("0").rstrip(".")
    else:
        s = f"{abs(val_mm):.3f}"
    return round(val_mm, 4), f"{sign}{s}"


def lookup_iso_tol(zone: str, d_mm: float) -> dict[str, str | float | int]:
    """
    按 GB/T 1800.2-2020（ISO 286-2）分段前不含后含 (d_lo, d_hi] 查询标准公差带极限偏差：
    支持孔 H6~H11、JS6~JS11，以及轴 h5~h11、js5~js11、f7/f8、g6、k5/k6/k7、m6、n6。
    """
    import re
    z_raw = str(zone or "").strip()
    m = re.match(r"^(JS|js|[Hhfgkmn])(\d{1,2})$", z_raw)
    if not m:
        raise KeyError(f"暂不支持查询公差带 '{zone}'")
    letter, grade_s = m.group(1), m.group(2)
    grade = int(grade_s)
    if grade not in GB_ISO_IT_TABLE:
        raise KeyError(f"未收录公差等级 IT{grade}（支持 IT5~IT11）")
    d_val = float(d_mm)
    if d_val <= 0.0 or d_val > 315.0:
        raise KeyError(f"公称尺寸 {d_mm} 超出 GB/T 1800.2-2020 常用查表范围 (0, 315] mm")

    band_idx = 0
    for idx, (d_lo, d_hi) in enumerate(GB_ISO_SIZE_BANDS):
        if d_lo < d_val <= d_hi:
            band_idx = idx
            break
    it_um = GB_ISO_IT_TABLE[grade][band_idx]

    if letter == "H":
        if grade < 6:
            raise KeyError(f"未收录孔公差带 '{zone}'")
        es_um, ei_um = float(it_um), 0.0
    elif letter == "h":
        es_um, ei_um = 0.0, -float(it_um)
    elif letter in ("JS", "js"):
        if letter == "JS" and grade < 6:
            raise KeyError(f"未收录孔公差带 '{zone}'")
        es_um, ei_um = 0.5 * it_um, -0.5 * it_um
    elif letter in ("f", "g"):
        es_um = float(GB_ISO_FUND_DEV[letter][band_idx])
        ei_um = es_um - float(it_um)
    elif letter == "k":
        ei_um = float(GB_ISO_FUND_DEV["k_fine"][band_idx]) if grade <= 7 else 0.0
        es_um = ei_um + float(it_um)
    elif letter in ("m", "n"):
        if grade > 7:
            raise KeyError(f"仅收录 IT5~IT7 过渡/过盈轴公差带 '{zone}'")
        ei_um = float(GB_ISO_FUND_DEV[f"{letter}_fine"][band_idx])
        es_um = ei_um + float(it_um)
    else:
        raise KeyError(f"暂不支持查询公差带 '{zone}'")

    up_mm, up_str = _fmt_iso_dev_mm(es_um)
    lo_mm, lo_str = _fmt_iso_dev_mm(ei_um)
    return {
        "zone": z_raw,
        "d_mm": d_val,
        "upper_mm": up_mm,
        "lower_mm": lo_mm,
        "upper_str": up_str,
        "lower_str": lo_str,
        "it_um": it_um,
        "std": "GB/T 1800.2-2020",
    }


def lookup_keyway(d_mm: float) -> dict[str, float | str]:
    """按轴径 d_mm 查询 GB/T 1095-2003 / GB/T 1096-2003 标准键槽尺寸。"""
    for d_lo, d_hi, spec in GB_KEYWAY_TABLE:
        if d_lo < d_mm <= d_hi:
            return dict(spec)
    if d_mm <= 6.0:
        return dict(GB_KEYWAY_TABLE[0][2])
    return dict(GB_KEYWAY_TABLE[-1][2])


def _lookup_bolt_by_d(nominal_d: float) -> dict[str, float]:
    key = f"M{int(round(nominal_d))}"
    if key in GB_HEX_BOLT_TABLE:
        return dict(GB_HEX_BOLT_TABLE[key])
    return {
        "d": nominal_d,
        "s_flat": round(nominal_d * 1.6, 2),
        "k_head": round(nominal_d * 0.68, 2),
        "d_minor": round(nominal_d * 0.84, 2),
        "pitch": round(nominal_d * 0.16, 2),
    }


def _make_tf(tf: Callable[[float, float], tuple[float, float]] | None, scale: float):
    if tf is not None:
        return tf
    return lambda x, y: (x * scale, y * scale)


def _draw_poly_mapped(
    sheet,
    pts: Sequence[Sequence[float]],
    map_fn: Callable[[float, float], tuple[float, float]],
    closed: bool = True,
    kind: str = "visible",
    lw_mm: float | None = None,
    zorder: float = 4.0,
    fill_white: bool = False,
):
    mapped = [map_fn(float(px), float(py)) for px, py in pts]
    if fill_white and len(mapped) >= 3:
        sheet.ax.add_patch(Polygon(mapped, closed=True, facecolor="white", edgecolor="none", zorder=zorder - 0.1))
    sheet.draw_polyline(mapped, closed=closed, kind=kind, lw_mm=lw_mm, zorder=zorder)


# ----------------------------------------------------------------------
# 2. 轴类、孔槽与局部放大模板
# ----------------------------------------------------------------------


def draw_stepped_shaft(
    sheet,
    origin: Sequence[float],
    segments: Sequence[Mapping],
    scale: float = 1.0,
    draw_centerline: bool = True,
    half_section: bool = False,
    bore_segments: Sequence[Mapping] | None = None,
    hatch_spacing: float = 2.4,
) -> dict:
    """
    参数化绘制阶梯轴主视图（支持实心轴与“上半视图+下半剖视”空心/内锥孔轴）。

    segments 每项字段：
    - length (float): 轴段长度（真实 mm）
    - diameter (float): 轴段直径（真实 mm）
    - chamfer_l / chamfer_r (float, optional): 左右端倒角 C 值，默认 0
    - thread / threads: 单个或列表 {"pitch": 螺距, "length": 螺纹长, "side": "right"|"left", "chamfer": 端倒角, "to_groove": bool}
    - grooves (list[dict], optional): [{"x_offset": 槽左偏移, "width": 槽宽, "diameter": 槽底径}, ...]
    - keyway (dict, optional): {"x_offset": 段内起点偏移, "length": 槽长, "width": 键宽b, "depth": 槽深t1,
                                "open_left": False, "open_right": False, "view": "top"|"front"|"bottom"}
    bore_segments（仅 half_section=True 时生效，从左向右描述内孔/内锥孔）：
    - [{"length": L, "d_left": D1, "d_right": D2}, ...]（或用 "diameter" 代替等径内孔）。
    """
    x0, yc = float(origin[0]), float(origin[1])
    cur_x = x0
    max_r = 0.0
    seg_records = []
    outer_bot_pts: list[tuple[float, float]] = []

    def _build_profile_pts(
        sx0: float,
        sx1: float,
        r_v: float,
        ch_l_v: float,
        ch_r_v: float,
        grooves_list: Sequence[Mapping],
        sign_y: float,
    ) -> list[tuple[float, float]]:
        pts: list[tuple[float, float]] = []
        if ch_l_v > 0.0:
            pts.append((sx0, yc + sign_y * (r_v - ch_l_v)))
            pts.append((sx0 + ch_l_v, yc + sign_y * r_v))
        else:
            pts.append((sx0, yc + sign_y * r_v))

        ordered_g = sorted(grooves_list, key=lambda g: float(g.get("x_offset", 0.0)))
        for g in ordered_g:
            gx0 = sx0 + float(g["x_offset"]) * scale
            gw = float(g["width"]) * scale
            gx1 = gx0 + gw
            gr = float(g["diameter"]) * 0.5 * scale
            if gx0 > pts[-1][0] + 1e-4:
                pts.append((gx0, yc + sign_y * r_v))
            pts.append((gx0, yc + sign_y * gr))
            pts.append((gx1, yc + sign_y * gr))
            pts.append((gx1, yc + sign_y * r_v))

        if ch_r_v > 0.0:
            if sx1 - ch_r_v > pts[-1][0] + 1e-4:
                pts.append((sx1 - ch_r_v, yc + sign_y * r_v))
            pts.append((sx1, yc + sign_y * (r_v - ch_r_v)))
        else:
            if sx1 > pts[-1][0] + 1e-4:
                pts.append((sx1, yc + sign_y * r_v))
        return pts

    n_segs = len(segments)
    for idx, seg in enumerate(segments):
        seg_len = float(seg["length"]) * scale
        d_val = float(seg["diameter"]) * scale
        r_val = d_val * 0.5
        thd_list = list(seg.get("threads") or [])
        if seg.get("thread"):
            thd_list.append(seg["thread"])
        ch_l = float(seg.get("chamfer_l", 0.0)) * scale
        ch_r = float(seg.get("chamfer_r", 0.0)) * scale
        for thd in thd_list:
            t_side = str(thd.get("side", "right")).lower()
            t_ch = float(thd.get("chamfer", max(0.8, 0.7 * float(thd.get("pitch", 1.25))))) * scale
            if not thd.get("no_auto_chamfer", False):
                if t_side == "left":
                    ch_l = max(ch_l, t_ch)
                elif t_side == "right":
                    ch_r = max(ch_r, t_ch)

        x1 = cur_x + seg_len
        max_r = max(max_r, r_val)
        grooves_list = list(seg.get("grooves") or [])

        kw = seg.get("keyway")
        kw_view = str(kw.get("view", "top")).lower() if kw else "none"
        open_l = False
        open_r = False
        y_int_top = yc + r_val

        # 下母线（含退刀槽与端面倒角）
        bot_pts = _build_profile_pts(cur_x, x1, r_val, ch_l, ch_r, grooves_list, -1.0)
        sheet.draw_polyline(bot_pts, closed=False, kind="visible", zorder=3)
        outer_bot_pts.extend(bot_pts)

        # 上母线（半剖时上半部分保持外视图；处理上侧键槽或正面腰形键槽）
        if kw and kw_view in ("top", "bottom"):
            kw_off = float(kw.get("x_offset", 0.0)) * scale
            kw_len = float(kw["length"]) * scale
            kw_w = float(kw.get("width", lookup_keyway(float(seg["diameter"]))["b"])) * scale
            kw_r_half = kw_w * 0.5
            open_l = bool(kw.get("open_left", kw_off <= 1e-4))
            open_r = bool(kw.get("open_right", (kw_off + kw_len) >= seg_len - 1e-4))
            sgn_k = 1.0 if kw_view == "top" else -1.0

            kx0 = cur_x + kw_off
            kx1 = kx0 + kw_len
            y_int = yc + sgn_k * math.sqrt(max(0.0, r_val**2 - kw_r_half**2))
            if kw_view == "top":
                y_int_top = y_int

            if kw_view == "top":
                if kx0 > cur_x + 1e-4:
                    left_top = []
                    if ch_l > 0.0:
                        left_top.extend([(cur_x, yc + r_val - ch_l), (cur_x + ch_l, yc + r_val)])
                    else:
                        left_top.append((cur_x, yc + r_val))
                    left_top.append((kx0, yc + r_val))
                    sheet.draw_polyline(left_top, closed=False, kind="visible", zorder=3)

                if kx1 < x1 - 1e-4:
                    right_top = [(kx1, yc + r_val)]
                    if ch_r > 0.0:
                        right_top.extend([(x1 - ch_r, yc + r_val), (x1, yc + r_val - ch_r)])
                    else:
                        right_top.append((x1, yc + r_val))
                    sheet.draw_polyline(right_top, closed=False, kind="visible", zorder=3)
            else:
                top_pts = _build_profile_pts(cur_x, x1, r_val, ch_l, ch_r, grooves_list, 1.0)
                sheet.draw_polyline(top_pts, closed=False, kind="visible", zorder=3)

            lx_straight = kx0 if open_l else (kx0 + kw_r_half)
            rx_straight = kx1 if open_r else (kx1 - kw_r_half)
            if rx_straight > lx_straight:
                sheet.draw_line((lx_straight, y_int), (rx_straight, y_int), kind="visible", zorder=3)
            if not open_l:
                arc_l = []
                for k in range(13):
                    t = k / 12.0 * (math.pi * 0.5)
                    px = (kx0 + kw_r_half) - kw_r_half * math.sin(t)
                    py = yc + sgn_k * math.sqrt(max(0.0, r_val**2 - (kw_r_half * math.cos(t)) ** 2))
                    arc_l.append((px, py))
                sheet.draw_polyline(arc_l, closed=False, kind="visible", zorder=3)
            if not open_r:
                arc_r = []
                for k in range(13):
                    t = k / 12.0 * (math.pi * 0.5)
                    px = (kx1 - kw_r_half) + kw_r_half * math.sin(t)
                    py = yc + sgn_k * math.sqrt(max(0.0, r_val**2 - (kw_r_half * math.cos(t)) ** 2))
                    arc_r.append((px, py))
                sheet.draw_polyline(arc_r, closed=False, kind="visible", zorder=3)
        else:
            top_pts = _build_profile_pts(cur_x, x1, r_val, ch_l, ch_r, grooves_list, 1.0)
            sheet.draw_polyline(top_pts, closed=False, kind="visible", zorder=3)
            if kw and kw_view == "front":
                kw_off = float(kw.get("x_offset", 0.0)) * scale
                kw_len = float(kw["length"]) * scale
                kw_w = float(kw.get("width", lookup_keyway(float(seg["diameter"]))["b"])) * scale
                kw_r_half = kw_w * 0.5
                kx0 = cur_x + kw_off
                kx1 = kx0 + kw_len
                c_l = kx0 + kw_r_half
                c_r = kx1 - kw_r_half
                if c_r > c_l:
                    sheet.draw_line((c_l, yc + kw_r_half), (c_r, yc + kw_r_half), kind="visible", zorder=4)
                    sheet.draw_line((c_l, yc - kw_r_half), (c_r, yc - kw_r_half), kind="visible", zorder=4)
                    sheet.draw_arc((c_l, yc), kw_r_half, 90.0, 270.0, kind="visible", zorder=4)
                    sheet.draw_arc((c_r, yc), kw_r_half, -90.0, 90.0, kind="visible", zorder=4)
                    sheet.draw_line((c_l, yc - kw_r_half - 2.0), (c_l, yc + kw_r_half + 2.0), kind="center", zorder=2)
                    sheet.draw_line((c_r, yc - kw_r_half - 2.0), (c_r, yc + kw_r_half + 2.0), kind="center", zorder=2)

        # 退刀槽两侧竖线（半剖时下半部仅画到小径/轮廓，外槽仍完整可见）
        for g in grooves_list:
            gx0 = cur_x + float(g["x_offset"]) * scale
            gx1 = gx0 + float(g["width"]) * scale
            gr = float(g["diameter"]) * 0.5 * scale
            y_low = yc if half_section else (yc - gr)
            sheet.draw_line((gx0, y_low), (gx0, yc + gr), kind="visible", zorder=3)
            sheet.draw_line((gx1, y_low), (gx1, yc + gr), kind="visible", zorder=3)

        # 外螺纹段小径细实线（半剖时下半部螺纹大径/小径按剖视画法，小径细实线仅绘至剖切面或整段，接退刀槽时省略冗余终止线）
        for thd in thd_list:
            pitch = float(thd.get("pitch", 1.25)) * scale
            t_len = float(thd.get("length", seg_len)) * scale
            t_side = str(thd.get("side", "right")).lower()
            to_groove = bool(thd.get("to_groove", False))
            r_min_t = max(0.5, r_val - 0.54125 * pitch)
            if t_side == "left":
                tx_a = cur_x + min(ch_l, r_val - r_min_t)
                tx_b = cur_x + t_len
                term_x = tx_b
            elif t_side == "span":
                x_off = float(thd.get("x_offset", 0.0)) * scale
                tx_a = cur_x + x_off
                tx_b = tx_a + t_len
                term_x = None
            else:
                tx_b = x1 - min(ch_r, r_val - r_min_t)
                tx_a = x1 - t_len
                term_x = tx_a
            sheet.draw_line((tx_a, yc + r_min_t), (tx_b, yc + r_min_t), kind="thin", zorder=3.5)
            sheet.draw_line((tx_a, yc - r_min_t), (tx_b, yc - r_min_t), kind="thin", zorder=3.5)
            if not to_groove and term_x is not None and abs(term_x - cur_x) > 1e-3 and abs(term_x - x1) > 1e-3:
                y_term_lo = yc if half_section else (yc - r_val)
                sheet.draw_line((term_x, y_term_lo), (term_x, yc + r_val), kind="visible", zorder=3.5)

        # 左端竖线或台阶轴肩竖线（半剖时下半部仅画至孔壁或半截面，不贯穿内部通孔）
        if idx == 0:
            y_end_top = min(yc + r_val - ch_l, y_int_top) if (kw_view == "top" and open_l) else (yc + r_val - ch_l)
            y_end_bot = yc if (half_section and bore_segments) else (yc - (r_val - ch_l))
            sheet.draw_line((cur_x, y_end_bot), (cur_x, y_end_top), kind="visible", zorder=3)
        else:
            prev_r = seg_records[-1]["r"]
            step_r = max(prev_r, r_val)
            if half_section:
                # 上半视图完整轴肩；下半剖视无外部阶梯竖线（仅剖面外廓阶梯，已在 bot_pts 绘制）
                sheet.draw_line((cur_x, yc), (cur_x, yc + step_r), kind="visible", zorder=3)
            else:
                sheet.draw_line((cur_x, yc - step_r), (cur_x, yc + step_r), kind="visible", zorder=3)

        if ch_l > 0.0 and not half_section:
            y_top_ch = y_int_top if (kw_view == "top" and open_l) else (yc + r_val)
            sheet.draw_line((cur_x + ch_l, yc - r_val), (cur_x + ch_l, y_top_ch), kind="visible", lw_mm=0.35, zorder=3)
        elif ch_l > 0.0 and half_section:
            y_top_ch = y_int_top if (kw_view == "top" and open_l) else (yc + r_val)
            sheet.draw_line((cur_x + ch_l, yc), (cur_x + ch_l, y_top_ch), kind="visible", lw_mm=0.35, zorder=3)

        if ch_r > 0.0 and not half_section:
            y_top_ch = y_int_top if (kw_view == "top" and open_r) else (yc + r_val)
            sheet.draw_line((x1 - ch_r, yc - r_val), (x1 - ch_r, y_top_ch), kind="visible", lw_mm=0.35, zorder=3)
        elif ch_r > 0.0 and half_section:
            y_top_ch = y_int_top if (kw_view == "top" and open_r) else (yc + r_val)
            sheet.draw_line((x1 - ch_r, yc), (x1 - ch_r, y_top_ch), kind="visible", lw_mm=0.35, zorder=3)

        if idx == n_segs - 1:
            y_end_top = min(yc + r_val - ch_r, y_int_top) if (kw_view == "top" and open_r) else (yc + r_val - ch_r)
            y_end_bot = yc if (half_section and bore_segments) else (yc - (r_val - ch_r))
            sheet.draw_line((x1, y_end_bot), (x1, y_end_top), kind="visible", zorder=3)

        seg_records.append({
            "x0": cur_x,
            "x1": x1,
            "r": r_val,
            "d": d_val,
            "yc": yc,
        })
        cur_x = x1

    # 半剖空心内孔/内锥孔与下半 45° 剖面线填充
    if half_section and bore_segments:
        bx = x0
        bore_bot_pts: list[tuple[float, float]] = []
        prev_br: float | None = None
        for bseg in bore_segments:
            blen = float(bseg["length"]) * scale
            dl = float(bseg.get("d_left", bseg.get("diameter", 10.0))) * scale
            dr = float(bseg.get("d_right", bseg.get("diameter", dl / scale))) * scale
            rl, rr = dl * 0.5, dr * 0.5
            bx1 = bx + blen
            if prev_br is not None and abs(prev_br - rl) > 1e-4:
                sheet.draw_line((bx, yc - prev_br), (bx, yc - rl), kind="visible", zorder=4)
            sheet.draw_line((bx, yc - rl), (bx1, yc - rr), kind="visible", zorder=4)
            bore_bot_pts.append((bx, yc - rl))
            bore_bot_pts.append((bx1, yc - rr))
            prev_br = rr
            bx = bx1
        # 两端端面壁厚粗实线封口
        if outer_bot_pts and bore_bot_pts:
            sheet.draw_line((x0, bore_bot_pts[0][1]), (x0, outer_bot_pts[0][1]), kind="visible", zorder=4)
            sheet.draw_line((cur_x, bore_bot_pts[-1][1]), (cur_x, outer_bot_pts[-1][1]), kind="visible", zorder=4)
            hatch_poly = list(outer_bot_pts) + list(reversed(bore_bot_pts))
            sheet.draw_hatch_polygon(hatch_poly, spacing=hatch_spacing, angle_deg=45.0, zorder=2.5)

    if draw_centerline:
        sheet.draw_centerline((x0, yc), (cur_x, yc), extend=5.5)

    bbox = (x0, yc - max_r, cur_x, yc + max_r)
    if hasattr(sheet, "_record_annotation"):
        sheet._record_annotation("stepped_shaft", bbox=bbox, segment_count=len(segments), half_section=half_section)
    return {
        "origin": (x0, yc),
        "x_end": cur_x,
        "total_length": cur_x - x0,
        "segments": seg_records,
        "bbox": bbox,
    }


def draw_blind_threaded_hole_section(
    sheet,
    end_pt: Sequence[float],
    direction: str = "right",
    nominal_d: float = 6.0,
    thread_depth: float = 18.0,
    drill_depth: float = 23.1,
    chamfer: float = 1.0,
    shaft_r: float = 12.5,
    break_offset: float = 28.0,
    keyway_slot: Mapping | None = None,
    scale: float = 1.0,
    hatch_spacing: float = 2.2,
) -> dict:
    """
    在轴端（或零件端面）绘制符合国标的盲螺纹孔局部剖视图。
    - direction="right"：孔口在左端面，向右侧钻入（左轴端）；
    - direction="left"：孔口在右端面，向左侧钻入（右轴端）；
    - keyway_slot: 可选 {"x_start": 绝对X或相对偏移, "x_end": ..., "y_bot": 槽底Y}，用于在剖面中同步挖出键槽空腔。
    """
    ex, yc = float(end_pt[0]), float(end_pt[1])
    sgn = 1.0 if direction == "right" else -1.0
    bolt_spec = _lookup_bolt_by_d(nominal_d)

    r_maj = (nominal_d * 0.5) * scale
    r_min = (bolt_spec["d_minor"] * 0.5) * scale
    ch = float(chamfer) * scale
    r_mouth = r_maj + ch * 0.5  # 孔口倒角外缘半径
    r_shaft = float(shaft_r) * scale

    x_chf = ex + sgn * ch
    x_thd = ex + sgn * float(thread_depth) * scale
    x_cyl = ex + sgn * float(drill_depth) * scale
    tip_extra = r_min / math.tan(math.radians(60.0))  # 120° 钻头锥尖
    x_tip = x_cyl + sgn * tip_extra
    x_brk = ex + sgn * float(break_offset) * scale

    # 波浪分界线
    wave_pts = []
    n_w = 7
    for i in range(n_w):
        t = i / (n_w - 1)
        wy = (yc + r_shaft) - 2.0 * r_shaft * t
        amp = 0.7 * scale * (0.0 if (i == 0 or i == n_w - 1) else (1.0 if i % 2 == 1 else -1.0))
        wave_pts.append((x_brk + amp, wy))
    sheet.draw_wavy_break(wave_pts, lw_mm=0.25, zorder=4.5)

    # 先白底覆盖端面范围，消除轴端实心竖线穿孔
    x_lo, x_hi = min(ex, x_brk), max(ex, x_brk)
    sheet.ax.add_patch(
        Polygon(
            [(x_lo, yc - r_mouth), (x_hi, yc - r_mouth), (x_hi, yc + r_mouth), (x_lo, yc + r_mouth)],
            closed=True,
            facecolor="white",
            edgecolor="none",
            zorder=3.2,
        )
    )

    # 孔口端面与倒角
    sheet.draw_line((ex, yc - r_mouth), (ex, yc + r_mouth), kind="visible", zorder=4.0)
    sheet.draw_line((ex, yc + r_mouth), (x_chf, yc + r_min), kind="visible", zorder=4.0)
    sheet.draw_line((ex, yc - r_mouth), (x_chf, yc - r_min), kind="visible", zorder=4.0)
    sheet.draw_line((x_chf, yc - r_min), (x_chf, yc + r_min), kind="visible", zorder=4.0)

    # 小径粗实线 + 孔底 + 120° 锥尖
    sheet.draw_line((x_chf, yc + r_min), (x_cyl, yc + r_min), kind="visible", zorder=4.0)
    sheet.draw_line((x_chf, yc - r_min), (x_cyl, yc - r_min), kind="visible", zorder=4.0)
    sheet.draw_line((x_cyl, yc - r_min), (x_cyl, yc + r_min), kind="visible", zorder=4.0)
    sheet.draw_line((x_cyl, yc + r_min), (x_tip, yc), kind="visible", zorder=4.0)
    sheet.draw_line((x_cyl, yc - r_min), (x_tip, yc), kind="visible", zorder=4.0)

    # 螺纹大径细实线（与孔口倒角线精确几何相交）+ 螺纹终止粗实线
    t_ratio = (r_mouth - r_maj) / max(1e-6, r_mouth - r_min)
    x_maj_start = ex + sgn * ch * max(0.0, min(1.0, t_ratio))
    sheet.draw_line((x_maj_start, yc + r_maj), (x_thd, yc + r_maj), kind="thin", zorder=4.0)
    sheet.draw_line((x_maj_start, yc - r_maj), (x_thd, yc - r_maj), kind="thin", zorder=4.0)
    sheet.draw_line((x_thd, yc - r_maj), (x_thd, yc + r_maj), kind="visible", zorder=4.0)

    # 上、下剖面线多边形（严格止于小径，穿过细实线大径）
    if keyway_slot:
        kx0 = float(keyway_slot["x_start"])
        kx1 = float(keyway_slot["x_end"])
        ky_bot = float(keyway_slot["y_bot"])
        # 键槽轮廓线（剖面内）
        sheet.draw_line((kx0, ky_bot), (kx1, ky_bot), kind="visible", zorder=4.0)
        if abs(kx0 - ex) > 1e-4:
            sheet.draw_line((kx0, ky_bot), (kx0, yc + r_shaft), kind="visible", zorder=4.0)
        if abs(kx1 - x_brk) > 1e-4:
            sheet.draw_line((kx1, ky_bot), (kx1, yc + r_shaft), kind="visible", zorder=4.0)
        # 构造上方剖面闭合多边形（避开键槽槽腔）
        if direction == "right":
            poly_top = [(ex, yc + r_mouth), (x_chf, yc + r_min), (x_cyl, yc + r_min), (x_tip, yc)]
            poly_top.extend(reversed([pt for pt in wave_pts if pt[1] >= yc - 1e-4]))
            if kx1 < x_brk:
                poly_top.extend([(kx1, yc + r_shaft), (kx1, ky_bot), (ex, ky_bot)])
            else:
                poly_top.append((ex, ky_bot))
        else:
            poly_top = [(ex, yc + r_mouth), (x_chf, yc + r_min), (x_cyl, yc + r_min), (x_tip, yc)]
            poly_top.extend(reversed([pt for pt in wave_pts if pt[1] >= yc - 1e-4]))
            poly_top.extend([(kx0, yc + r_shaft), (kx0, ky_bot), (kx1, ky_bot), (kx1, yc + r_shaft), (ex, yc + r_shaft)])
    else:
        poly_top = [(ex, yc + r_mouth), (x_chf, yc + r_min), (x_cyl, yc + r_min), (x_tip, yc)]
        poly_top.extend(reversed([pt for pt in wave_pts if pt[1] >= yc - 1e-4]))
        poly_top.append((ex, yc + r_shaft))

    poly_bot = [(ex, yc - r_shaft)]
    poly_bot.extend(reversed([pt for pt in wave_pts if pt[1] <= yc + 1e-4]))
    poly_bot.extend([(x_tip, yc), (x_cyl, yc - r_min), (x_chf, yc - r_min), (ex, yc - r_mouth)])

    sheet.draw_hatch_polygon(poly_top, spacing=hatch_spacing, angle_deg=45.0, zorder=3.5)
    sheet.draw_hatch_polygon(poly_bot, spacing=hatch_spacing, angle_deg=45.0, zorder=3.5)

    return {
        "x_tip": x_tip,
        "x_break": x_brk,
        "r_mouth": r_mouth,
    }


def add_threaded_hole_callout(
    sheet,
    target_pt: Sequence[float],
    elbow_pt: Sequence[float],
    top_text: str = "2×M6-6H",
    thread_depth_text: str | None = "18",
    hole_depth_text: str | None = "24.6",
    ra_text: str | None = "Ra 6.3",
    side: str = "left",
    size_pt: float = 8.4,
    bottom_text: str | None = None,
    ra_side: str = "right",
) -> tuple[float, float, float, float]:
    """
    绘制国标螺纹孔引线标注（采用现行 '2×M6-6H' 乘号语法；当 hole_depth_text=None 时自动退化为单行通孔或配合 bottom_text='通孔'/'配作'）。
    """
    import re
    tx, ty = float(target_pt[0]), float(target_pt[1])
    ex, ey = float(elbow_pt[0]), float(elbow_pt[1])

    sym_w = 2.6
    gap = 0.6
    w_top_pre = sheet._est_text_width_mm(top_text, size_pt)
    if thread_depth_text:
        w_top_num = sheet._est_text_width_mm(thread_depth_text, size_pt)
        w_top_txt = w_top_pre + gap + sym_w + gap + w_top_num
    else:
        w_top_num = 0.0
        w_top_txt = w_top_pre

    ra_left = 0.0
    ra_total_w = 0.0
    ra_scale = 0.96
    if ra_text:
        raw_ra = str(ra_text).strip()
        ra_disp = raw_ra if re.match(r"^(?:Ra|Rz|Ry|Rsm|Rp|Rv|Rt)(?=\s|\d|$)", raw_ra, re.I) else f"Ra {raw_ra}"
        h1_ra = 3.2 * ra_scale
        h2_ra = 6.4 * ra_scale
        tan30 = math.tan(math.radians(30.0))
        ra_txt_pt = 7.8 * ra_scale
        ra_left = h1_ra * tan30
        ra_shelf_w = max(7.5 * ra_scale, sheet._est_text_width_mm(ra_disp, ra_txt_pt) + 1.8 * ra_scale)
        ra_total_w = ra_left + h2_ra * tan30 + ra_shelf_w

    has_bot_depth = bool(hole_depth_text)
    extra_bot = (bottom_text or "").strip() if not has_bot_depth else ""
    if has_bot_depth:
        w_bot_pre = sheet._est_text_width_mm("孔", size_pt)
        w_bot_num = sheet._est_text_width_mm(hole_depth_text, size_pt)
        w_bot_txt = w_bot_pre + gap + sym_w + gap + w_bot_num
    elif extra_bot:
        w_bot_pre, w_bot_num = 0.0, 0.0
        w_bot_txt = sheet._est_text_width_mm(extra_bot, size_pt)
    else:
        w_bot_pre, w_bot_num, w_bot_txt = 0.0, 0.0, 0.0

    top_total_w = w_top_txt + (3.2 + ra_total_w if ra_text else 0.0)
    shelf_len = max(top_total_w + 4.4, w_bot_txt + (3.2 + ra_total_w if (ra_text and ra_side == "left") else 6.0), 22.0 if not has_bot_depth else 44.0)

    sx = (ex - shelf_len) if side == "left" else ex
    x_line_end = ex if side == "left" else (ex + shelf_len)

    sheet.draw_line((tx, ty), (ex, ey), kind="thin", zorder=5)
    sheet.draw_line((sx, ey), (x_line_end, ey), kind="thin", zorder=5)
    sheet._draw_arrow((tx, ty), (tx - ex, ty - ey))

    y_top_base = ey + 1.1
    eff_ra_side = (ra_side or "right").lower().strip()
    if ra_text and eff_ra_side == "left":
        sheet.add_roughness((sx + 2.0 + ra_left, ey), ra_text, angle_deg=0.0, scale=ra_scale, size_pt=7.8)
        text_start_x = sx + 2.0 + ra_total_w + 2.8
    else:
        text_start_x = sx + 2.0

    cur_x = text_start_x
    sheet._text(cur_x, y_top_base, top_text, size_pt=size_pt, ha="left", va="bottom", zorder=9)
    if thread_depth_text:
        cur_x += w_top_pre + gap
        sheet.draw_depth_symbol(cur_x + sym_w * 0.5, y_top_base + 0.15, h=2.55, zorder=9)
        cur_x += sym_w + gap
        sheet._text(cur_x, y_top_base, thread_depth_text, size_pt=size_pt, ha="left", va="bottom", zorder=9)
        cur_x += w_top_num
    else:
        cur_x += w_top_pre

    if ra_text and eff_ra_side != "left":
        cur_x += 2.8 + ra_left
        sheet.add_roughness((cur_x, ey), ra_text, angle_deg=0.0, scale=ra_scale, size_pt=7.8)

    if has_bot_depth:
        y_bot_base = ey - 4.0
        bot_center_x = text_start_x + w_top_txt * 0.52
        bx = bot_center_x - w_bot_txt * 0.5
        sheet._text(bx, y_bot_base, "孔", size_pt=size_pt, ha="left", va="bottom", zorder=9)
        bx += w_bot_pre + gap
        sheet.draw_depth_symbol(bx + sym_w * 0.5, y_bot_base + 0.15, h=2.55, zorder=9)
        bx += sym_w + gap
        sheet._text(bx, y_bot_base, hole_depth_text, size_pt=size_pt, ha="left", va="bottom", zorder=9)
    elif extra_bot:
        y_bot_base = ey - 4.0
        bot_center_x = text_start_x + w_top_txt * 0.5
        sheet._text(bot_center_x, y_bot_base, extra_bot, size_pt=size_pt, ha="center", va="bottom", zorder=9)

    bbox = (sx, ey - (4.5 if (has_bot_depth or extra_bot) else 0.5), x_line_end, ey + 9.0)
    if hasattr(sheet, "_record_annotation"):
        sheet._record_annotation("threaded_hole_callout", bbox=bbox, text=top_text)
    return bbox


def draw_keyway_section_view(
    sheet,
    center: Sequence[float],
    d_mm: float,
    b_mm: float | None = None,
    t1_mm: float | None = None,
    scale: float = 2.0,
    label: str = "A—A",
    datum_ref: str | None = None,
    bore_d: float | None = None,
    bore_thread: Mapping | None = None,
    b_tol: tuple[str, str | None, str | None] | None = None,
    depth_tol: tuple[str, str] | None = None,
    sym_tol: str | None = "0.02",
    ra_side: str | None = "Ra 3.2",
    ra_bot: str | None = "Ra 6.3",
    dim_side: str = "left",
    hatch_spacing: float = 2.2,
    keyway_dir: str = "top",
    show_scale: bool | None = None,
) -> tuple[float, float, float, float]:
    """
    绘制轴类移出断面图（支持 GB/T 1095 自动查表、4 方向键槽开口 top/right/bottom/left、中心盲螺纹孔/通孔、
    1:1 自动隐藏分式标题、槽宽公差/仅标公差带、对称度与底点深度标注）。
    返回整个断面图与标注的近似包围盒。
    """
    cx, cy = float(center[0]), float(center[1])
    spec = lookup_keyway(d_mm)
    b_val = float(b_mm if b_mm is not None else spec["b"])
    t1_val = float(t1_mm if t1_mm is not None else spec["t1"])
    if b_tol is None:
        b_tol = ("N9", str(spec["b_tol_n9_up"]), str(spec["b_tol_n9_lo"]))
    if depth_tol is None:
        t1_tol_str = f"-{float(spec['t1_tol']):g}"
        depth_tol = ("0", t1_tol_str)

    R = (d_mm * 0.5) * scale
    half_b = (b_val * 0.5) * scale
    y_slot_bot = -R + (d_mm - t1_val) * scale

    dy_top = math.sqrt(max(0.0, R**2 - half_b**2))
    ang_r_deg = math.degrees(math.atan2(dy_top, half_b))
    ang_l_deg = 180.0 - ang_r_deg

    dir_rot_map = {"top": 0.0, "right": -90.0, "bottom": 180.0, "left": 90.0}
    kdir = (keyway_dir or "top").lower().strip()
    rot_deg = dir_rot_map.get(kdir, 0.0)
    rot_rad = math.radians(rot_deg)
    ca, sa = math.cos(rot_rad), math.sin(rot_rad)

    def l2s(lx: float, ly: float) -> tuple[float, float]:
        return (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca)

    sheet.draw_cross_centerlines((cx, cy), R, extend=4.0)

    # 外圆弧 + 键槽三边（局部旋转后统一绘制）
    arc_start = (ang_l_deg + rot_deg) % 360.0
    arc_end = (360.0 + ang_r_deg + rot_deg)
    while arc_end <= arc_start:
        arc_end += 360.0
    sheet.draw_arc((cx, cy), R, arc_start, arc_end, kind="visible")
    sheet.draw_polyline(
        [l2s(-half_b, dy_top), l2s(-half_b, y_slot_bot), l2s(half_b, y_slot_bot), l2s(half_b, dy_top)],
        closed=False,
        kind="visible",
    )

    r_hole = 0.0
    if bore_thread is not None:
        d_nom = float(bore_thread.get("d", 6.0))
        d_min = float(bore_thread.get("d_minor", _lookup_bolt_by_d(d_nom)["d_minor"]))
        r_hole = (d_min * 0.5) * scale
        r_maj = (d_nom * 0.5) * scale
        sheet.draw_circle((cx, cy), r_hole, kind="visible")
        sheet.draw_arc((cx, cy), r_maj, -15.0, 255.0, kind="thin")
    elif bore_d is not None and bore_d > 0:
        r_hole = (float(bore_d) * 0.5) * scale
        sheet.draw_circle((cx, cy), r_hole, kind="visible")

    # 剖面线填充（局部坐标构造后整体旋转）
    if r_hole > 0.0:
        pts_left = [(0.0, y_slot_bot), (-half_b, y_slot_bot), (-half_b, dy_top)]
        for k in range(1, 33):
            a = math.radians(ang_l_deg + (270.0 - ang_l_deg) * (k / 32.0))
            pts_left.append((R * math.cos(a), R * math.sin(a)))
        for k in range(33):
            a = math.radians(270.0 - 180.0 * (k / 32.0))
            pts_left.append((r_hole * math.cos(a), r_hole * math.sin(a)))
        sheet.draw_hatch_polygon([l2s(px, py) for px, py in pts_left], spacing=hatch_spacing, angle_deg=45.0)

        pts_right = [(0.0, y_slot_bot)]
        for k in range(33):
            a = math.radians(90.0 - 180.0 * (k / 32.0))
            pts_right.append((r_hole * math.cos(a), r_hole * math.sin(a)))
        for k in range(33):
            a = math.radians(270.0 + (360.0 + ang_r_deg - 270.0) * (k / 32.0))
            pts_right.append((R * math.cos(a), R * math.sin(a)))
        pts_right.append((half_b, y_slot_bot))
        sheet.draw_hatch_polygon([l2s(px, py) for px, py in pts_right], spacing=hatch_spacing, angle_deg=45.0)
    else:
        pts_full = [(-half_b, y_slot_bot), (-half_b, dy_top)]
        for k in range(1, 65):
            a = math.radians(ang_l_deg + (360.0 + ang_r_deg - ang_l_deg) * (k / 64.0))
            pts_full.append((R * math.cos(a), R * math.sin(a)))
        pts_full.append((half_b, y_slot_bot))
        sheet.draw_hatch_polygon([l2s(px, py) for px, py in pts_full], spacing=hatch_spacing, angle_deg=45.0)

    # 视图标题：默认仅非 1:1 比例才绘制分式横线；1:1 时仅写名称
    use_scale_lbl = (abs(scale - 1.0) > 1e-6) if show_scale is None else bool(show_scale)
    title_y = cy + R + (21.5 if kdir == "top" else 14.5)
    if use_scale_lbl:
        scale_str = f"{scale:g}:1" if scale >= 1.0 else f"1:{1.0 / scale:g}"
        sheet.add_detail_view_label((cx, title_y), roman=label, scale_text=scale_str, size_pt=10.5)
    else:
        sheet.add_view_label((cx, title_y - 2.0), label, size_pt=10.5)

    tol_code, tol_up, tol_lo = b_tol
    b_str = f"{b_val:g}{tol_code}"
    val_h = f"{d_mm - t1_val:.2f}".rstrip("0").rstrip(".")

    if kdir in ("top", "bottom"):
        sgn_dir = 1.0 if kdir == "top" else -1.0
        p_w1 = l2s(-half_b, dy_top)
        p_w2 = l2s(half_b, dy_top)
        dim_y_b = cy + sgn_dir * (R + 6.5)
        sheet.add_linear_dim(
            p_w1,
            p_w2,
            offset=dim_y_b - p_w1[1],
            text=b_str,
            orientation="horizontal",
            tol_upper=tol_up,
            tol_lower=tol_lo,
            tol_parens=bool(tol_code),
            narrow_text_side="right",
            size_pt=8.4,
        )
        if sym_tol and datum_ref:
            sheet.add_gdt_frame(
                box_origin=(cx - R - 34.0, dim_y_b - 3.2),
                symbol="symmetry",
                tol_text=sym_tol,
                datums=[datum_ref],
                arrow_pt=(cx - half_b, dim_y_b),
                leader_mode="straight",
                row_h=6.4,
            )
        p_opp = l2s(0.0, -R)
        p_bot_s = l2s(half_b if dim_side == "left" else -half_b, y_slot_bot)
        off_v = (R + 8.5) if dim_side == "left" else -(R + 9.0)
        sheet.add_linear_dim(
            p_opp if dim_side == "left" else p_bot_s,
            p_bot_s if dim_side == "left" else p_opp,
            offset=off_v,
            text=val_h,
            orientation="vertical",
            tol_upper=depth_tol[0],
            tol_lower=depth_tol[1],
            tol_parens=False,
            size_pt=8.4,
        )
        if ra_side:
            p_s_hit = l2s(half_b, 0.5 * (dy_top + y_slot_bot))
            sheet.add_roughness((cx + half_b + 10.0, cy + R + 12.0), ra_side, leader_pt=p_s_hit, size_pt=7.8)
        if ra_bot:
            p_b_hit = l2s(-2.0 if dim_side == "left" else 2.0, y_slot_bot)
            ra_pos = (cx - R - 20.0, cy + 5.0) if dim_side == "left" else (cx + R + 8.0, cy + 4.0)
            sheet.add_roughness(ra_pos, ra_bot, leader_pt=p_b_hit, size_pt=7.8)
    else:
        # right / left 朝向：槽宽竖直标于侧方，底点深度 d-t1 水平标于底部
        sgn_x = 1.0 if kdir == "right" else -1.0
        p_w1 = l2s(-half_b, dy_top)
        p_w2 = l2s(half_b, dy_top)
        dim_x_b = cx + sgn_x * (R + 8.5)
        sheet.add_linear_dim(
            p_w1,
            p_w2,
            offset=dim_x_b - p_w1[0],
            text=b_str,
            orientation="vertical",
            tol_upper=tol_up,
            tol_lower=tol_lo,
            tol_parens=bool(tol_code),
            narrow_text_side="left",
            size_pt=8.4,
        )
        if sym_tol and datum_ref:
            box_x_sym = (dim_x_b + 5.5) if sgn_x > 0 else (dim_x_b - 34.0)
            sheet.add_gdt_frame(
                box_origin=(box_x_sym, cy + R + 2.5),
                symbol="symmetry",
                tol_text=sym_tol,
                datums=[datum_ref],
                arrow_pt=(dim_x_b, cy + half_b),
                elbow_pt=(dim_x_b, cy + R + 5.7),
                row_h=6.4,
            )
        p_opp = l2s(0.0, -R)
        p_bot_s = l2s(0.0, y_slot_bot)
        sheet.add_linear_dim(
            p_opp,
            p_bot_s,
            offset=-(R + 9.0),
            text=val_h,
            orientation="horizontal",
            tol_upper=depth_tol[0],
            tol_lower=depth_tol[1],
            tol_parens=False,
            size_pt=8.4,
        )
        if ra_side:
            p_s_hit = (dim_x_b + sgn_x * 2.4, cy + half_b)
            ra_pos = (dim_x_b - 6.5, cy + 11.5) if sgn_x < 0 else (dim_x_b + 6.5, cy + 11.5)
            sheet.add_roughness(ra_pos, ra_side, leader_pt=p_s_hit, size_pt=7.8)
        if ra_bot:
            p_b_hit = l2s(0.0, y_slot_bot)
            sheet.add_roughness((cx - sgn_x * (R + 18.0), cy + 6.0), ra_bot, leader_pt=p_b_hit, size_pt=7.8)

    bbox = (cx - R - 35.0, cy - R - 14.0, cx + R + 28.0, cy + R + 28.0)
    if hasattr(sheet, "_record_annotation"):
        sheet._record_annotation("keyway_section_view", bbox=bbox, label=label, d_mm=d_mm, keyway_dir=kdir)
    return bbox


def draw_hub_keyway_view(
    sheet,
    center: Sequence[float],
    d_mm: float,
    b_mm: float | None = None,
    t2_mm: float | None = None,
    chamfer_d: float | None = None,
    outer_circles: Sequence[Mapping] | None = None,
    scale: float = 2.0,
    bore_tol: tuple[str, str | None, str | None] = ("H7", "+0.021", "0"),
    b_tol: tuple[str, str | None, str | None] | None = None,
    depth_tol: tuple[str, str] | None = None,
    datum_ref: str | None = "A",
    sym_tol: str | None = "0.012",
    ra_bore: str | None = "Ra 3.2",
    ra_side: str | None = "Ra 3.2",
    ra_top: str | None = "Ra 6.3",
    draw_bore_dim: bool = True,
) -> tuple[float, float, float, float]:
    """
    绘制齿轮/联轴器/带轮的轮毂中心孔与键槽局部端视图（右视图常用模板）。
    自动绘制：孔+键槽轮廓、可选外圈（齿顶/分度圆等）、可选孔径公差与基准（draw_bore_dim=False 避免与主剖重标）、槽宽公差与对称度、d+t2 高度（自动查表 t2_tol）及 3 处粗糙度。
    """
    cx, cy = float(center[0]), float(center[1])
    spec = lookup_keyway(d_mm)
    b_val = float(b_mm if b_mm is not None else spec["b"])
    t2_val = float(t2_mm if t2_mm is not None else spec["t2"])
    if depth_tol is None:
        depth_tol = (f"+{float(spec['t2_tol']):g}", "0")
    if b_tol is None:
        tol_str = str(spec["b_tol_js9"])
        if tol_str.startswith("±"):
            v = tol_str[1:]
            b_tol = ("JS9", f"+{v}", f"-{v}")
        else:
            b_tol = ("JS9", "+0.018", "-0.018")

    R_bore = (d_mm * 0.5) * scale
    half_k = (b_val * 0.5) * scale
    y_k_top = cy - R_bore + (d_mm + t2_val) * scale
    y_k_edge = cy + math.sqrt(max(0.0, R_bore**2 - half_k**2))
    ang_r = math.degrees(math.atan2(y_k_edge - cy, half_k))
    ang_l = 180.0 - ang_r

    # 可选外圈（如齿顶圆、分度圆、轮毂外圆）
    max_r = R_bore
    if outer_circles:
        for oc in outer_circles:
            r_oc = (float(oc["diameter"]) * 0.5) * scale
            max_r = max(max_r, r_oc)
            sheet.draw_circle((cx, cy), r_oc, kind=str(oc.get("kind", "visible")), zorder=3)

    if chamfer_d is not None and chamfer_d > d_mm:
        r_ch = (float(chamfer_d) * 0.5) * scale
        max_r = max(max_r, r_ch)
        sheet.draw_circle((cx, cy), r_ch, kind="thin", zorder=3)

    sheet.draw_cross_centerlines((cx, cy), max_r, extend=4.5)
    # 中心孔弧 + 键槽三边
    sheet.draw_arc((cx, cy), R_bore, ang_r, 360.0 + ang_l, kind="visible", zorder=4)
    sheet.draw_line((cx - half_k, y_k_edge), (cx - half_k, y_k_top), kind="visible", zorder=4)
    sheet.draw_line((cx - half_k, y_k_top), (cx + half_k, y_k_top), kind="visible", zorder=4)
    sheet.draw_line((cx + half_k, y_k_top), (cx + half_k, y_k_edge), kind="visible", zorder=4)

    # 孔径 ΦdH7 + 基准 A（若主剖视图已标基准孔，可设 draw_bore_dim=False 避免重复）
    dim_y_bore = cy - max_r - 12.0
    if draw_bore_dim:
        b_code, b_up, b_lo = bore_tol
        sheet.add_linear_dim(
            (cx - R_bore, cy),
            (cx + R_bore, cy),
            offset=dim_y_bore - cy,
            text=f"Φ{d_mm:g}{b_code}",
            orientation="horizontal",
            tol_upper=b_up,
            tol_lower=b_lo,
            tol_parens=bool(b_code),
            size_pt=8.6,
        )
        if datum_ref:
            sheet.add_datum_symbol((cx + R_bore, dim_y_bore), datum_ref, direction="right", stem_len=5.5)

    # 键槽宽 b JS9 或对称偏差 b±...
    dim_y_kw = max(cy + max_r + 10.0, y_k_top + 12.0)
    kw_code, kw_up, kw_lo = b_tol
    kw_text = f"{b_val:g}{kw_code}"
    kw_tol_up, kw_tol_lo = kw_up, kw_lo
    if not kw_code:
        if kw_up and str(kw_up).startswith("±"):
            kw_text = f"{b_val:g}{kw_up}"
            kw_tol_up, kw_tol_lo = None, None
        elif kw_up and kw_lo and str(kw_up).startswith("+") and str(kw_lo).startswith("-") and str(kw_up)[1:] == str(kw_lo)[1:]:
            kw_text = f"{b_val:g}±{str(kw_up)[1:]}"
            kw_tol_up, kw_tol_lo = None, None
    sheet.add_linear_dim(
        (cx - half_k, y_k_top),
        (cx + half_k, y_k_top),
        offset=dim_y_kw - y_k_top,
        text=kw_text,
        orientation="horizontal",
        tol_upper=kw_tol_up,
        tol_lower=kw_tol_lo,
        tol_parens=bool(kw_code),
        narrow_text_side="left",
        size_pt=8.4,
    )

    if sym_tol and datum_ref:
        sheet.add_gdt_frame(
            box_origin=(cx + half_k + 10.0, dim_y_kw - 3.2),
            symbol="symmetry",
            tol_text=sym_tol,
            datums=[datum_ref],
            arrow_pt=(cx + half_k, dim_y_kw),
            leader_mode="straight",
            row_h=6.4,
        )

    # 键槽高度 d + t2（避开水平中心线）
    dim_x_kh = cx - max_r - 11.0
    h_text = f"{d_mm + t2_val:.2f}".rstrip("0").rstrip(".")
    sheet.add_linear_dim(
        (cx, cy - R_bore),
        (cx - half_k, y_k_top),
        offset=dim_x_kh - (cx - half_k),
        text=h_text,
        orientation="vertical",
        tol_upper=depth_tol[0],
        tol_lower=depth_tol[1],
        tol_parens=False,
        text_shift=(0.0, 12.0),
        size_pt=8.4,
    )

    # 3 处粗糙度（全部指引线正立）
    if ra_bore:
        ang_b = math.radians(-38.0)
        p_bore = (cx + R_bore * math.cos(ang_b), cy + R_bore * math.sin(ang_b))
        sheet.add_roughness((cx + max_r + 8.0, cy - max_r + 2.0), ra_bore, leader_pt=p_bore, size_pt=7.8)
    if ra_side:
        sheet.add_roughness((cx + max_r + 8.0, y_k_top - 4.0), ra_side, leader_pt=(cx + half_k, 0.5 * (y_k_edge + y_k_top)), size_pt=7.8)
    if ra_top:
        sheet.add_roughness((cx - max_r - 12.0, y_k_top + 6.0), ra_top, leader_pt=(cx - half_k * 0.3, y_k_top), size_pt=7.8)

    bbox_bot = (dim_y_bore - 6.0) if draw_bore_dim else (cy - max_r - 6.0)
    bbox = (dim_x_kh - 16.0, bbox_bot, cx + max_r + 24.0, dim_y_kw + 20.0)
    if hasattr(sheet, "_record_annotation"):
        sheet._record_annotation("hub_keyway_view", bbox=bbox, d_mm=d_mm)
    return bbox


def draw_undercut_detail_view(
    sheet,
    center: Sequence[float],
    groove_w: float = 2.0,
    groove_depth: float = 0.5,
    fillet_r: float = 0.4,
    scale: float = 5.0,
    roman: str | None = "Ⅰ",
    call_origin: Sequence[float] | None = None,
    call_radius: float = 4.5,
    call_angle_deg: float = 135.0,
    ra_groove: str = "Ra 3.2",
    style: str = "cylinder",
    groove_dia_text: str | None = None,
) -> tuple[float, float, float, float]:
    """
    绘制轴类砂轮越程槽/退刀槽局部放大图（GB/T 6403.5-2008）：
    - style="cylinder"：单面圆柱磨削越程槽（可选 groove_dia_text 标注折断槽底直径如 'Φ93'）；
    - style="both_45"：B 型/F 型 45° 圆柱面与端面双面磨削砂轮越程槽；
    - roman=None/""：按 GB/T 4458.1-2002 单一局部放大图省略罗马数字，仅圈出并在上方注写比例。
    """
    if call_origin is not None:
        sheet.add_detail_view_call(call_origin, radius=call_radius, label=roman, angle_deg=call_angle_deg)

    cx, cy = float(center[0]), float(center[1])
    scale_str = f"{scale:g}:1"
    st_norm = (style or "cylinder").lower().strip()

    if st_norm == "both_45":
        # GB/T 6403.5-2008 B 型 45° 双面磨削砂轮越程槽
        gw = groove_w * scale
        gd = groove_depth * scale
        fr = min(fillet_r * scale, gd * 0.45, gw * 0.3)
        arm = max(12.0, gw * 1.45, gd * 2.2)
        s2 = math.sqrt(0.5)  # cos(45°) = sin(45°)

        # 圆柱面左延伸、轴肩上延伸（交点理论在 (cx, cy)）
        x_left = cx - arm
        y_top = cy + arm
        # 45° 槽入口与轴肩上入口（沿轴线与竖向各切出一段）
        # 槽中心线沿 (-1, +1) -> 往 (+1, -1) 方向斜切入实体内（右上角实心）
        # 外轮廓在左侧圆柱 y=cy、上方端面 x=cx，实体在右侧与下方（x>=cx 或 y<=cy 的内角处）
        # 典型轴肩左圆柱+右法兰端面：左圆柱面 y=cy (x<=cx)，端面 x=cx (y>=cy)
        # 45° 越程槽从左圆柱切入，向右下 (+s2, -s2) 方向深 gd，宽度 gw 垂直于槽深方向 (s2, s2)
        p_c0 = (cx - gw * s2 * 0.5, cy)
        p_c1 = (cx, cy + gw * s2 * 0.5)
        # 沿 (+s2, -s2) 进入实体：槽底左、右端
        d_vec = (s2, -s2)
        w_vec = (s2, s2)
        p_bot_l = (cx + d_vec[0] * gd - w_vec[0] * (gw * 0.35), cy + d_vec[1] * gd - w_vec[1] * (gw * 0.35))
        p_bot_r = (cx + d_vec[0] * gd + w_vec[0] * (gw * 0.35), cy + d_vec[1] * gd + w_vec[1] * (gw * 0.35))
        # 上、下延伸边界闭合剖面区（实体位于下方与右侧）
        y_cut_bot = cy - max(10.0, gd * 1.9)
        x_cut_right = cx + max(11.0, gd * 1.9)

        prof = [
            (x_left, cy),
            p_c0,
            p_bot_l,
            p_bot_r,
            p_c1,
            (cx, y_top),
        ]
        sheet.draw_polyline(prof, closed=False, kind="visible", zorder=4)
        sheet.draw_wavy_break((x_left, y_cut_bot), (x_left, cy), amplitude=0.5, waves=3, lw_mm=0.22, zorder=4.5)
        sheet.draw_wavy_break((cx, y_top), (x_cut_right, y_top), amplitude=0.5, waves=3, lw_mm=0.22, zorder=4.5)
        sheet.draw_wavy_break((x_left, y_cut_bot), (x_cut_right, y_cut_bot), amplitude=0.5, waves=4, lw_mm=0.22, zorder=4.5)
        sheet.draw_wavy_break((x_cut_right, y_cut_bot), (x_cut_right, y_top), amplitude=0.5, waves=4, lw_mm=0.22, zorder=4.5)

        hatch_poly = [
            (x_left, y_cut_bot),
            (x_cut_right, y_cut_bot),
            (x_cut_right, y_top),
            (cx, y_top),
            p_c1,
            p_bot_r,
            p_bot_l,
            p_c0,
            (x_left, cy),
        ]
        sheet.draw_hatch_polygon(hatch_poly, spacing=2.0, angle_deg=45.0, zorder=2.5)
        sheet.draw_line((cx, cy), (cx, cy + arm * 0.7), kind="thin", zorder=3.5)

        sheet.add_detail_view_label((cx, y_top + 11.0), roman=roman, scale_text=scale_str, size_pt=10.5)

        # 标注 45°、斜槽宽 groove_w、斜槽深 groove_depth、双圆角 R 及可选粗糙度
        sheet.add_angular_dim((cx, cy), r_arc=max(8.5, gw * 1.05), ang1_deg=90.0, ang2_deg=135.0, text="45°", text_r_offset=2.8, size_pt=8.2)
        p_w0 = (p_c0[0] - w_vec[0] * 0.2, p_c0[1] - w_vec[1] * 0.2)
        p_w1 = (p_c1[0] + w_vec[0] * 0.2, p_c1[1] + w_vec[1] * 0.2)
        sheet.add_linear_dim(p_w0, p_w1, offset=15.5, text=f"{groove_w:g}", orientation="aligned", size_pt=8.2)
        p_d_top = (0.5 * (p_c0[0] + p_c1[0]), 0.5 * (p_c0[1] + p_c1[1]))
        p_d_bot = (0.5 * (p_bot_l[0] + p_bot_r[0]), 0.5 * (p_bot_l[1] + p_bot_r[1]))
        sheet.add_linear_dim(p_d_top, p_d_bot, offset=14.5, text=f"{groove_depth:g}", orientation="aligned", size_pt=8.2)
        sheet.add_leader_note(
            p_bot_r,
            (x_cut_right + 5.5, cy + 1.5),
            text=f"R{fillet_r:g}",
            shelf_len=8.5,
            extra_target_pts=[p_bot_l],
            size_pt=8.0,
        )
        if ra_groove:
            sheet.add_roughness((cx - arm - 4.0, cy + 8.5), ra_groove, leader_pt=p_d_bot, size_pt=7.8)

        bbox = (x_left - 18.0, y_cut_bot - 6.0, x_cut_right + 18.0, y_top + 18.0)
        if hasattr(sheet, "_record_annotation"):
            sheet._record_annotation("undercut_detail_view", bbox=bbox, roman=roman or "", style="both_45")
        return bbox

    gw = groove_w * scale
    gd = groove_depth * scale
    fr = min(fillet_r * scale, gd * 0.85, gw * 0.35)

    x_left = cx - gw * 0.85
    x_g0 = cx - gw * 0.5
    x_g1 = cx + gw * 0.5
    x_right = cx + gw * 1.15
    y_shaft = cy
    y_bot = cy - gd
    y_shoulder = cy + max(8.0, gd * 2.8)
    y_cut = cy - max(7.0, gd * 2.5)

    # 槽与轴肩轮廓
    prof = [
        (x_left, y_shaft),
        (x_g0, y_shaft),
        (x_g0 + fr * 0.4, y_bot),
        (x_g1 - fr * 0.4, y_bot),
        (x_g1, y_shaft),
        (x_g1, y_shoulder),
    ]
    sheet.draw_polyline(prof, closed=False, kind="visible", zorder=4)
    # 轴肩顶横延至右截断线
    sheet.draw_line((x_g1, y_shoulder), (x_right, y_shoulder), kind="visible", zorder=4)

    # 左侧与右侧局部放大波浪截断线
    sheet.draw_wavy_break((x_left, y_cut), (x_left, y_shaft), amplitude=0.55, waves=3, lw_mm=0.22, zorder=4.5)
    sheet.draw_wavy_break((x_right, y_cut), (x_right, y_shoulder), amplitude=0.55, waves=4, lw_mm=0.22, zorder=4.5)

    # 放大图剖面线
    hatch_poly = [
        (x_left, y_cut),
        (x_right, y_cut),
        (x_right, y_shoulder),
        (x_g1, y_shoulder),
        (x_g1, y_shaft),
        (x_g1 - fr * 0.4, y_bot),
        (x_g0 + fr * 0.4, y_bot),
        (x_g0, y_shaft),
        (x_left, y_shaft),
    ]
    sheet.draw_hatch_polygon(hatch_poly, spacing=2.0, angle_deg=45.0, zorder=2.5)

    # 放大图标题（单一放大省略罗马数字）
    sheet.add_detail_view_label((cx, y_shoulder + 13.0), roman=roman, scale_text=scale_str, size_pt=10.5)

    # 槽宽、槽深或折断槽底直径、圆角与粗糙度标注
    sheet.add_linear_dim((x_g0, y_shaft), (x_g1, y_shaft), offset=7.5, text=f"{groove_w:g}", orientation="horizontal", size_pt=8.2)
    if groove_dia_text:
        dia_x = cx - gw * 0.2
        y_brk = y_cut - 7.0
        sheet.draw_line((dia_x, y_brk), (dia_x, y_bot), kind="thin", zorder=5)
        sheet._draw_arrow((dia_x, y_bot), (0.0, 1.0))
        sheet._text(dia_x - 1.8, 0.5 * (y_brk + y_bot), str(groove_dia_text), size_pt=8.2, ha="center", va="center", rotation=90.0, zorder=9, clear_bg=True)
    else:
        sheet.add_linear_dim((x_g0, y_shaft), (x_g0 + fr * 0.4, y_bot), offset=-(gw * 0.9 + 5.0), text=f"{groove_depth:g}", orientation="vertical", size_pt=8.2)
    sheet.add_leader_note((x_g1 - fr * 0.4, y_bot), (x_g1 + 6.0, y_cut - 4.5), text=f"R{fillet_r:g}", shelf_len=8.0, size_pt=8.0)
    if ra_groove:
        sheet.add_roughness((cx + 2.0, y_bot + 10.0), ra_groove, leader_pt=(cx, y_bot), size_pt=7.8)

    bbox = (x_left - 12.0, y_cut - 8.0, x_right + 8.0, y_shoulder + 20.0)
    if hasattr(sheet, "_record_annotation"):
        sheet._record_annotation("undercut_detail_view", bbox=bbox, roman=roman or "", style="cylinder")
    return bbox


# ----------------------------------------------------------------------
# 3. 装配图标准件参数化绘制（均支持 tf 坐标变换与比例）
# ----------------------------------------------------------------------


def draw_hex_bolt(
    sheet,
    head_anchor: Sequence[float],
    nominal_d: float = 6.0,
    length: float = 20.0,
    thread_len: float | None = None,
    orientation: str = "right",
    tf: Callable[[float, float], tuple[float, float]] | None = None,
    scale: float = 1.0,
    zorder: float = 7.0,
) -> None:
    """
    绘制 GB/T 5783 六角头螺栓（支持 right/left/up/down 四方向，含六角头端面 30° 倒角圆弧，标准实心紧固件不剖）。
    - head_anchor: (hx, hy)，螺栓头部外端面中心局部坐标；
    """
    map_fn = _make_tf(tf, scale)
    spec = _lookup_bolt_by_d(nominal_d)
    hx, hy = float(head_anchor[0]), float(head_anchor[1])
    head_w = spec["k_head"]
    s_flat = spec["s_flat"]
    d_nom = spec["d"]
    r_maj = d_nom * 0.5
    r_min = spec["d_minor"] * 0.5
    e_half = s_flat / math.sqrt(3.0)
    f_half = e_half * 0.5
    t_len = float(thread_len) if thread_len is not None else min(float(length), max(2.0 * d_nom + 6.0, float(length) * 0.85))
    ch = min(0.8, 0.13 * d_nom)

    ori_map = {
        "right": (1.0, 0.0),
        "left": (-1.0, 0.0),
        "up": (0.0, 1.0),
        "down": (0.0, -1.0),
    }
    ux, uy = ori_map.get((orientation or "right").lower(), (1.0, 0.0))
    nx, ny = -uy, ux

    def to_local(u: float, v: float) -> tuple[float, float]:
        return (hx + u * ux + v * nx, hy + u * uy + v * ny)

    def map_uv(u: float, v: float) -> tuple[float, float]:
        lx, ly = to_local(u, v)
        return map_fn(lx, ly)

    # 头部 u∈[0, head_w]，螺杆 u∈[head_w, head_w + length]
    u_head_end = head_w
    u_shank_end = head_w + float(length)
    u_thd_start = u_shank_end - t_len
    ch_head = min(0.32 * head_w, (e_half - f_half) * math.tan(math.radians(30.0)))

    # 六角头矩形轮廓（外端带小倒角斜边）与棱线
    head_pts = [
        to_local(ch_head, -e_half),
        to_local(0.0, -f_half),
        to_local(0.0, f_half),
        to_local(ch_head, e_half),
        to_local(u_head_end, e_half),
        to_local(u_head_end, -e_half),
    ]
    _draw_poly_mapped(sheet, head_pts, map_fn, lw_mm=0.42, zorder=zorder, fill_white=True)
    sheet.draw_line(map_uv(0.0, -f_half), map_uv(u_head_end, -f_half), kind="visible", lw_mm=0.35, zorder=zorder + 0.1)
    sheet.draw_line(map_uv(0.0, f_half), map_uv(u_head_end, f_half), kind="visible", lw_mm=0.35, zorder=zorder + 0.1)
    # 三面投影倒角抛物圆弧（中面宽为 s_flat*0.5 近似弧）
    for v_mid, span_h in ((0.0, f_half), (0.75 * e_half, 0.25 * e_half), (-0.75 * e_half, 0.25 * e_half)):
        arc_pts = []
        for k in range(7):
            s = -1.0 + 2.0 * (k / 6.0)
            v_p = v_mid + s * span_h
            u_p = ch_head * (s * s)
            arc_pts.append(map_uv(u_p, v_p))
        sheet.draw_polyline(arc_pts, closed=False, kind="thin", lw_mm=0.25, zorder=zorder + 0.15)

    # 螺杆（含头部倒角）
    pts_shank = [
        to_local(u_head_end, -r_maj),
        to_local(u_shank_end - ch, -r_maj),
        to_local(u_shank_end, -r_min),
        to_local(u_shank_end, r_min),
        to_local(u_shank_end - ch, r_maj),
        to_local(u_head_end, r_maj),
    ]
    _draw_poly_mapped(sheet, pts_shank, map_fn, lw_mm=0.40, zorder=zorder, fill_white=True)
    sheet.draw_line(map_uv(u_shank_end - ch, -r_maj), map_uv(u_shank_end - ch, r_maj), kind="visible", lw_mm=0.35, zorder=zorder + 0.1)

    # 小径细实线 + 螺纹终止粗实线
    sheet.draw_line(map_uv(u_thd_start, -r_min), map_uv(u_shank_end, -r_min), kind="thin", lw_mm=0.20, zorder=zorder + 0.1)
    sheet.draw_line(map_uv(u_thd_start, r_min), map_uv(u_shank_end, r_min), kind="thin", lw_mm=0.20, zorder=zorder + 0.1)
    sheet.draw_line(map_uv(u_thd_start, -r_maj), map_uv(u_thd_start, r_maj), kind="visible", lw_mm=0.35, zorder=zorder + 0.1)


def draw_hex_nut(
    sheet,
    center_anchor: Sequence[float],
    nominal_d: float = 6.0,
    orientation: str = "horizontal",
    tf: Callable[[float, float], tuple[float, float]] | None = None,
    scale: float = 1.0,
    zorder: float = 7.0,
) -> None:
    """绘制 GB/T 6170 六角螺母（不剖，白底遮罩）。"""
    map_fn = _make_tf(tf, scale)
    spec = _lookup_bolt_by_d(nominal_d)
    cx, cy = float(center_anchor[0]), float(center_anchor[1])
    m_thick = round(nominal_d * 0.8, 2)
    e_half = spec["s_flat"] / math.sqrt(3.0)
    f_half = e_half * 0.5
    hm = m_thick * 0.5
    if orientation == "horizontal":
        pts = [(cx - hm, cy - e_half), (cx + hm, cy - e_half), (cx + hm, cy + e_half), (cx - hm, cy + e_half)]
        _draw_poly_mapped(sheet, pts, map_fn, lw_mm=0.42, zorder=zorder, fill_white=True)
        sheet.draw_line(map_fn(cx - hm, cy - f_half), map_fn(cx + hm, cy - f_half), kind="visible", lw_mm=0.35, zorder=zorder + 0.1)
        sheet.draw_line(map_fn(cx - hm, cy + f_half), map_fn(cx + hm, cy + f_half), kind="visible", lw_mm=0.35, zorder=zorder + 0.1)
    else:
        pts = [(cx - e_half, cy - hm), (cx + e_half, cy - hm), (cx + e_half, cy + hm), (cx - e_half, cy + hm)]
        _draw_poly_mapped(sheet, pts, map_fn, lw_mm=0.42, zorder=zorder, fill_white=True)
        sheet.draw_line(map_fn(cx - f_half, cy - hm), map_fn(cx - f_half, cy + hm), kind="visible", lw_mm=0.35, zorder=zorder + 0.1)
        sheet.draw_line(map_fn(cx + f_half, cy - hm), map_fn(cx + f_half, cy + hm), kind="visible", lw_mm=0.35, zorder=zorder + 0.1)


def draw_flat_key(
    sheet,
    x_start: float,
    y_bot: float,
    length: float,
    height: float,
    tf: Callable[[float, float], tuple[float, float]] | None = None,
    scale: float = 1.0,
    zorder: float = 6.7,
) -> None:
    """绘制装配图中的普通平键（不剖，自动白底遮罩）。"""
    map_fn = _make_tf(tf, scale)
    pts = [
        (x_start, y_bot),
        (x_start + length, y_bot),
        (x_start + length, y_bot + height),
        (x_start, y_bot + height),
    ]
    _draw_poly_mapped(sheet, pts, map_fn, lw_mm=0.42, zorder=zorder, fill_white=True)


def draw_rolling_bearing(
    sheet,
    x0: float,
    d_inner: float,
    d_outer: float,
    width: float,
    kind: str = "tapered_roller",
    facing: str = "right",
    upper_section: bool = True,
    lower_simplified: bool = True,
    outer_x0: float | None = None,
    outer_width: float | None = None,
    inner_width: float | None = None,
    tf: Callable[[float, float], tuple[float, float]] | None = None,
    scale: float = 1.0,
    zorder: float = 5.2,
    simplified_style: str = "cross_x",
    hatch_angle: float = -45.0,
) -> None:
    """
    绘制装配图滚动轴承（支持圆锥滚子轴承 tapered_roller 与深沟球轴承 deep_groove）。
    - simplified_style="cross_x"（默认，GB/T 4459.7-2017 通用简化画法）：外框矩形 + 对角 X 交叉细实线；
      "ortho"：外框矩形 + 中心正交十字细实线；
    - hatch_angle：可配置内外圈剖面线倾角（默认 -45°），便于在装配图与邻件错开方向。
    """
    map_fn = _make_tf(tf, scale)
    r_in = d_inner * 0.5
    r_out = d_outer * 0.5
    h_rad = r_out - r_in

    xi0 = float(x0)
    wi = float(inner_width if inner_width is not None else (width * 0.93 if kind == "tapered_roller" else width))
    xi1 = xi0 + wi
    xo0 = float(outer_x0 if outer_x0 is not None else x0)
    wo = float(outer_width if outer_width is not None else (width * 0.81 if kind == "tapered_roller" else width))
    xo1 = xo0 + wo
    x_min = min(xi0, xo0)
    x_max = max(xi1, xo1, xi0 + width)

    if lower_simplified:
        _draw_poly_mapped(
            sheet,
            [(x_min, -r_in), (x_max, -r_in), (x_max, -r_out), (x_min, -r_out)],
            map_fn,
            lw_mm=0.42,
            zorder=zorder,
            fill_white=True,
        )
        if (simplified_style or "cross_x").lower() == "cross_x":
            sheet.draw_line(map_fn(x_min, -r_in), map_fn(x_max, -r_out), kind="thin", lw_mm=0.22, zorder=zorder + 0.2)
            sheet.draw_line(map_fn(x_min, -r_out), map_fn(x_max, -r_in), kind="thin", lw_mm=0.22, zorder=zorder + 0.2)
        else:
            xm = 0.5 * (x_min + x_max)
            ym = -0.5 * (r_in + r_out)
            cross_half = min(5.0, 0.42 * min(x_max - x_min, h_rad))
            sheet.draw_line(map_fn(xm - cross_half, ym), map_fn(xm + cross_half, ym), kind="thin", lw_mm=0.20, zorder=zorder + 0.2)
            sheet.draw_line(map_fn(xm, ym - cross_half), map_fn(xm, ym + cross_half), kind="thin", lw_mm=0.20, zorder=zorder + 0.2)

    if not upper_section:
        return

    _draw_poly_mapped(
        sheet,
        [(x_min, r_in), (x_max, r_in), (x_max, r_out), (x_min, r_out)],
        map_fn,
        lw_mm=0.20,
        kind="thin",
        zorder=zorder - 0.4,
        fill_white=True,
    )

    if kind == "tapered_roller":
        if facing == "right":
            inner_pts = [
                (xi0, r_in), (xi1, r_in), (xi1, r_in + 0.49 * h_rad),
                (xi1 - 0.14 * wi, r_in + 0.49 * h_rad), (xi1 - 0.14 * wi, r_in + 0.35 * h_rad),
                (xi0 + 0.09 * wi, r_in + 0.17 * h_rad), (xi0, r_in + 0.17 * h_rad),
            ]
            outer_pts = [
                (xo0, r_out), (xo1, r_out), (xo1, r_out - 0.21 * h_rad),
                (xo0 + 0.11 * wo, r_out - 0.41 * h_rad), (xo0, r_out - 0.41 * h_rad),
            ]
            roller_pts = [
                (xi0 + 0.14 * wi, r_in + 0.19 * h_rad),
                (xi1 - 0.16 * wi, r_in + 0.35 * h_rad),
                (xi1 - 0.21 * wi, r_in + 0.66 * h_rad),
                (xi0 + 0.09 * wi, r_in + 0.56 * h_rad),
            ]
            cage_p1 = (xi0 + 0.06 * wi, r_in + 0.59 * h_rad)
            cage_p2 = (xi1 - 0.13 * wi, r_in + 0.70 * h_rad)
        else:
            inner_pts = [
                (xi0, r_in), (xi1, r_in), (xi1, r_in + 0.17 * h_rad),
                (xi1 - 0.09 * wi, r_in + 0.17 * h_rad), (xi0 + 0.14 * wi, r_in + 0.35 * h_rad),
                (xi0 + 0.14 * wi, r_in + 0.49 * h_rad), (xi0, r_in + 0.49 * h_rad),
            ]
            outer_pts = [
                (xo0, r_out), (xo1, r_out), (xo1, r_out - 0.41 * h_rad),
                (xo1 - 0.11 * wo, r_out - 0.41 * h_rad), (xo0, r_out - 0.21 * h_rad),
            ]
            roller_pts = [
                (xi0 + 0.16 * wi, r_in + 0.35 * h_rad),
                (xi1 - 0.14 * wi, r_in + 0.19 * h_rad),
                (xi1 - 0.09 * wi, r_in + 0.56 * h_rad),
                (xi0 + 0.21 * wi, r_in + 0.66 * h_rad),
            ]
            cage_p1 = (xi0 + 0.13 * wi, r_in + 0.70 * h_rad)
            cage_p2 = (xi1 - 0.06 * wi, r_in + 0.59 * h_rad)

        for ring_pts in (inner_pts, outer_pts):
            _draw_poly_mapped(sheet, ring_pts, map_fn, lw_mm=0.40, zorder=zorder, fill_white=True)
            sheet.draw_hatch_polygon([map_fn(px, py) for px, py in ring_pts], spacing=0.95, angle_deg=hatch_angle, zorder=zorder + 0.1, lw_mm=0.18)
        _draw_poly_mapped(sheet, roller_pts, map_fn, lw_mm=0.40, zorder=zorder + 0.3, fill_white=True)
        sheet.draw_line(map_fn(*cage_p1), map_fn(*cage_p2), kind="thin", lw_mm=0.20, zorder=zorder + 0.4)
    else:
        # 深沟球轴承剖视图
        xm = 0.5 * (xi0 + xi1)
        ym = 0.5 * (r_in + r_out)
        r_ball = 0.30 * h_rad
        inner_pts = [(xi0, r_in), (xi1, r_in), (xi1, r_in + 0.32 * h_rad), (xi0, r_in + 0.32 * h_rad)]
        outer_pts = [(xo0, r_out - 0.32 * h_rad), (xo1, r_out - 0.32 * h_rad), (xo1, r_out), (xo0, r_out)]
        for ring_pts in (inner_pts, outer_pts):
            _draw_poly_mapped(sheet, ring_pts, map_fn, lw_mm=0.40, zorder=zorder, fill_white=True)
            sheet.draw_hatch_polygon([map_fn(px, py) for px, py in ring_pts], spacing=0.95, angle_deg=hatch_angle, zorder=zorder + 0.1, lw_mm=0.18)
        c_ball = map_fn(xm, ym)
        r_ball_mapped = math.hypot(map_fn(xm + r_ball, ym)[0] - c_ball[0], map_fn(xm + r_ball, ym)[1] - c_ball[1])
        sheet.ax.add_patch(Circle(c_ball, r_ball_mapped, facecolor="white", edgecolor="black", linewidth=mm_lw(0.40), zorder=zorder + 0.3))


def draw_felt_seal(
    sheet,
    x_center: float,
    r_inner: float,
    r_outer: float,
    width_inner: float = 5.0,
    width_outer: float = 1.0,
    both_sides: bool = True,
    tf: Callable[[float, float], tuple[float, float]] | None = None,
    scale: float = 1.0,
    zorder: float = 6.4,
) -> None:
    """绘制装配图梯形槽羊毛毡圈（自动填白底并绘制 45°/-45° 交叉网格剖面线）。"""
    map_fn = _make_tf(tf, scale)
    xc = float(x_center)
    hi = width_inner * 0.5
    ho = width_outer * 0.5
    top_pts = [(xc - hi, r_inner), (xc - ho, r_outer), (xc + ho, r_outer), (xc + hi, r_inner)]
    halves = [top_pts, [(px, -py) for px, py in top_pts]] if both_sides else [top_pts]
    for half in halves:
        _draw_poly_mapped(sheet, half, map_fn, lw_mm=0.38, zorder=zorder, fill_white=True)
        sheet.draw_cross_hatch_polygon([map_fn(px, py) for px, py in half], spacing=0.75, zorder=zorder + 0.1, lw_mm=0.18)


# ----------------------------------------------------------------------
# 4. 常用零件与标准件模板（均布孔/齿轮全剖/螺钉/垫圈/挡圈/圆螺母/半圆键）
# ----------------------------------------------------------------------


def draw_bolt_circle(
    sheet,
    center: Sequence[float],
    pcd: float,
    n_holes: int,
    hole_d: float,
    start_angle_deg: float = 0.0,
    scale: float = 1.0,
    thread_d: float | None = None,
    counterbore_d: float | None = None,
) -> list[tuple[float, float]]:
    """绘制分度圆均布圆孔/螺纹孔/沉头孔（含细点画分度圆与各孔正交中心线），返回各孔圆心坐标。"""
    cx, cy = float(center[0]), float(center[1])
    r_pcd = (float(pcd) * 0.5) * scale
    r_hole = (float(hole_d) * 0.5) * scale
    sheet.draw_circle((cx, cy), r_pcd, kind="center", lw_mm=0.22, zorder=2)

    centers: list[tuple[float, float]] = []
    for k in range(int(n_holes)):
        ang = math.radians(start_angle_deg + k * (360.0 / max(1, int(n_holes))))
        hx = cx + r_pcd * math.cos(ang)
        hy = cy + r_pcd * math.sin(ang)
        centers.append((hx, hy))
        sheet.draw_circle((hx, hy), r_hole, kind="visible", zorder=4)
        if thread_d is not None and thread_d > hole_d:
            sheet.draw_arc((hx, hy), (float(thread_d) * 0.5) * scale, -15.0, 255.0, kind="thin", zorder=4)
        if counterbore_d is not None and counterbore_d > hole_d:
            sheet.draw_circle((hx, hy), (float(counterbore_d) * 0.5) * scale, kind="visible", zorder=4)
        ext_r = max(r_hole, ((counterbore_d or thread_d or hole_d) * 0.5) * scale)
        sheet.draw_cross_centerlines((hx, hy), ext_r, extend=2.0)
    return centers


def draw_spur_gear_section(
    sheet,
    center: Sequence[float],
    m: float,
    z: int,
    width: float,
    bore_d: float,
    hub_d: float | None = None,
    hub_w: float | None = None,
    web_t: float | None = None,
    rim_t: float | None = None,
    scale: float = 1.0,
    helix_hand: str | None = None,
) -> dict:
    """绘制国标直齿/斜齿圆柱齿轮全剖主视图（含齿顶粗实线、分度细点画线、齿根不画剖面线、可选斜齿旋向示意及轮辐结构）。"""
    cx, cy = float(center[0]), float(center[1])
    da = (m * (z + 2.0)) * scale
    d_p = (m * z) * scale
    df = (m * (z - 2.5)) * scale
    ra, rp, rf = da * 0.5, d_p * 0.5, df * 0.5
    bw = width * scale
    rb = (bore_d * 0.5) * scale
    rh = ((hub_d if hub_d is not None else bore_d * 1.6) * 0.5) * scale
    hw = (hub_w if hub_w is not None else width) * scale
    r_rim = rf - ((rim_t if rim_t is not None else 2.2 * m) * scale)
    wt = (web_t if web_t is not None else width * 0.55) * scale

    x0, x1 = cx - bw * 0.5, cx + bw * 0.5
    xh0, xh1 = cx - hw * 0.5, cx + hw * 0.5
    xw0, xw1 = cx - wt * 0.5, cx + wt * 0.5

    sheet.draw_centerline((min(x0, xh0) - 4.0, cy), (max(x1, xh1) + 4.0, cy), extend=3.0)
    # 齿顶、分度圆、齿根
    for sgn in (1.0, -1.0):
        sheet.draw_line((x0, cy + sgn * ra), (x1, cy + sgn * ra), kind="visible", zorder=4)
        sheet.draw_line((x0 - 2.5, cy + sgn * rp), (x1 + 2.5, cy + sgn * rp), kind="center", zorder=3)
        sheet.draw_line((x0, cy + sgn * rf), (x1, cy + sgn * rf), kind="visible", zorder=4)
        sheet.draw_line((x0, cy + sgn * rf), (x0, cy + sgn * ra), kind="visible", zorder=4)
        sheet.draw_line((x1, cy + sgn * rf), (x1, cy + sgn * ra), kind="visible", zorder=4)
        # 轮体实体剖面多边形（含腹板凹槽或平直轮廓）
        if r_rim > rh + 2.0 * scale and wt < bw * 0.9:
            poly = [
                (xh0, cy + sgn * rb), (xh1, cy + sgn * rb),
                (xh1, cy + sgn * rh), (xw1, cy + sgn * rh),
                (xw1, cy + sgn * r_rim), (x1, cy + sgn * r_rim),
                (x1, cy + sgn * rf), (x0, cy + sgn * rf),
                (x0, cy + sgn * r_rim), (xw0, cy + sgn * r_rim),
                (xw0, cy + sgn * rh), (xh0, cy + sgn * rh),
            ]
        else:
            poly = [
                (xh0, cy + sgn * rb), (xh1, cy + sgn * rb),
                (xh1, cy + sgn * rf), (xh0, cy + sgn * rf),
            ]
        sheet.draw_polyline(poly, closed=True, kind="visible", zorder=4)
        sheet.draw_hatch_polygon(poly, spacing=2.2, angle_deg=45.0, zorder=3)
    sheet.draw_line((xh0, cy - rb), (xh0, cy + rb), kind="visible", zorder=4)
    sheet.draw_line((xh1, cy - rb), (xh1, cy + rb), kind="visible", zorder=4)
    if helix_hand:
        hand_norm = str(helix_hand).strip().lower()
        h_tooth = max(1.0, ra - rf)
        dx_h = min(bw * 0.22, h_tooth * 1.43)
        y_bot_t, y_top_t = cy - ra, cy - rf
        for offset_x in (-dx_h * 0.65, 0.0, dx_h * 0.65):
            xc = cx + offset_x
            if hand_norm in ("left", "l", "左", "左旋"):
                sheet.draw_line((xc - dx_h * 0.5, y_bot_t), (xc + dx_h * 0.5, y_top_t), kind="thin", zorder=3.5)
            elif hand_norm in ("right", "r", "右", "右旋"):
                sheet.draw_line((xc - dx_h * 0.5, y_top_t), (xc + dx_h * 0.5, y_bot_t), kind="thin", zorder=3.5)
    return {"da": da, "dp": d_p, "df": df, "bbox": (min(x0, xh0), cy - ra, max(x1, xh1), cy + ra)}


def draw_bevel_gear_section(
    sheet,
    apex: Sequence[float],
    m: float,
    z: int,
    z_mate: int,
    face_w: float,
    bore_d: float,
    hub_d: float | None = None,
    hub_len: float | None = None,
    scale: float = 1.0,
) -> dict:
    """绘制直齿圆锥齿轮全剖视图（含锥顶、分度锥细点画线、背锥、齿高线与轮毂剖面）。"""
    xo, yc = float(apex[0]), float(apex[1])
    delta = math.atan2(z, z_mate)
    R = (m * z / (2.0 * math.sin(delta))) * scale
    ha = m * scale
    hf = 1.2 * m * scale
    theta_a = math.atan(ha / max(1e-6, R))
    theta_f = math.atan(hf / max(1e-6, R))
    delta_a = delta + theta_a
    delta_f = delta - theta_f
    R_in = max(ha * 1.5, R - face_w * scale)
    rb = (bore_d * 0.5) * scale
    rh = ((hub_d if hub_d is not None else bore_d * 1.7) * 0.5) * scale
    h_len = (hub_len if hub_len is not None else face_w * 1.15) * scale

    def cone_pt(r_dist: float, ang: float, sgn: float = 1.0) -> tuple[float, float]:
        return (xo + r_dist * math.cos(ang), yc + sgn * r_dist * math.sin(ang))

    p_a_out = cone_pt(R, delta_a)
    p_f_in = cone_pt(R_in, delta_f)
    p_f_out = cone_pt(R, delta_f)
    x_hub_end = p_f_out[0] + h_len * 0.55

    sheet.draw_centerline((xo - 4.0, yc), (x_hub_end + 6.0, yc), extend=0.0)
    for sgn in (1.0, -1.0):
        sheet.draw_line((xo, yc), cone_pt(R + 4.0 * scale, delta, sgn), kind="center", zorder=3)
        sheet.draw_line((xo, yc), cone_pt(R, delta_a, sgn), kind="thin", zorder=2.5)
        pa_i, pa_o = cone_pt(R_in, delta_a, sgn), cone_pt(R, delta_a, sgn)
        pf_i, pf_o = cone_pt(R_in, delta_f, sgn), cone_pt(R, delta_f, sgn)
        sheet.draw_polyline([pa_i, pa_o, pf_o, pf_i], closed=True, kind="visible", zorder=4)
        body_poly = [
            (pf_i[0], yc + sgn * rb),
            (x_hub_end, yc + sgn * rb),
            (x_hub_end, yc + sgn * rh),
            (pf_o[0], yc + sgn * rh),
            pf_o,
            pf_i,
        ]
        sheet.draw_polyline(body_poly, closed=True, kind="visible", zorder=4)
        sheet.draw_hatch_polygon(body_poly, spacing=2.2, angle_deg=45.0, zorder=3)
    sheet.draw_line((p_f_in[0], yc - rb), (p_f_in[0], yc + rb), kind="visible", zorder=4)
    sheet.draw_line((x_hub_end, yc - rb), (x_hub_end, yc + rb), kind="visible", zorder=4)
    return {"delta_deg": math.degrees(delta), "cone_distance": R / scale, "bbox": (xo, 2.0 * yc - p_a_out[1], x_hub_end, p_a_out[1])}


def _make_fastener_frame(
    head_anchor: Sequence[float],
    orientation: str,
    map_fn: Callable[[float, float], tuple[float, float]],
):
    """构建紧固件局部坐标系映射 uv(u, v) 与图面映射 muv(u, v)。"""
    hx, hy = float(head_anchor[0]), float(head_anchor[1])
    ori_map = {"right": (1.0, 0.0), "left": (-1.0, 0.0), "up": (0.0, 1.0), "down": (0.0, -1.0)}
    ux, uy = ori_map.get((orientation or "down").lower(), (0.0, -1.0))
    nx, ny = -uy, ux
    uv = lambda u, v: (hx + u * ux + v * nx, hy + u * uy + v * ny)
    muv = lambda u, v: map_fn(*uv(u, v))
    return uv, muv


def _draw_threaded_shank(
    sheet,
    uv,
    muv,
    u_start: float,
    u_end: float,
    d: float,
    r_min: float,
    map_fn: Callable[[float, float], tuple[float, float]],
    zorder: float,
) -> None:
    """绘制带末端 45° 倒角与细实线小径的外螺纹螺杆。"""
    r_maj = d * 0.5
    ch = min(0.7, 0.13 * d)
    _draw_poly_mapped(
        sheet,
        [uv(u_start, -r_maj), uv(u_end - ch, -r_maj), uv(u_end, -r_min), uv(u_end, r_min), uv(u_end - ch, r_maj), uv(u_start, r_maj)],
        map_fn,
        lw_mm=0.40,
        zorder=zorder,
        fill_white=True,
    )
    sheet.draw_line(muv(u_start, -r_min), muv(u_end, -r_min), kind="thin", lw_mm=0.20, zorder=zorder + 0.1)
    sheet.draw_line(muv(u_start, r_min), muv(u_end, r_min), kind="thin", lw_mm=0.20, zorder=zorder + 0.1)


def draw_slotted_screw(
    sheet,
    head_anchor: Sequence[float],
    nominal_d: float = 5.0,
    length: float = 10.0,
    orientation: str = "down",
    tf: Callable[[float, float], tuple[float, float]] | None = None,
    scale: float = 1.0,
    zorder: float = 7.0,
) -> None:
    """绘制 GB/T 68 开槽圆柱头螺钉（不剖，自动白底遮罩）。"""
    map_fn = _make_tf(tf, scale)
    d = float(nominal_d)
    dk = round(d * 1.7, 2)
    k_h = round(d * 0.65, 2)
    r_h = dk * 0.5
    r_min = _lookup_bolt_by_d(d)["d_minor"] * 0.5
    uv, muv = _make_fastener_frame(head_anchor, orientation, map_fn)

    _draw_poly_mapped(sheet, [uv(0.0, -r_h), uv(k_h, -r_h), uv(k_h, r_h), uv(0.0, r_h)], map_fn, lw_mm=0.42, zorder=zorder, fill_white=True)
    slot_w = max(0.8, 0.22 * d)
    _draw_poly_mapped(sheet, [uv(0.0, -slot_w * 0.5), uv(k_h * 0.45, -slot_w * 0.5), uv(k_h * 0.45, slot_w * 0.5), uv(0.0, slot_w * 0.5)], map_fn, lw_mm=0.25, zorder=zorder + 0.1, fill_white=True)
    _draw_threaded_shank(sheet, uv, muv, k_h, k_h + float(length), d, r_min, map_fn, zorder)


def draw_spring_washer(
    sheet,
    center_anchor: Sequence[float],
    nominal_d: float = 8.0,
    orientation: str = "horizontal",
    tf: Callable[[float, float], tuple[float, float]] | None = None,
    scale: float = 1.0,
    zorder: float = 7.0,
) -> None:
    """绘制 GB/T 93 弹簧垫圈（含开口斜线特征，不剖白底遮罩）。"""
    map_fn = _make_tf(tf, scale)
    d = float(nominal_d)
    r_out = d * 0.82
    s_thick = round(max(1.2, d * 0.25), 2)
    cx, cy = float(center_anchor[0]), float(center_anchor[1])
    hs = s_thick * 0.5
    if orientation == "horizontal":
        pts = [(cx - hs, cy - r_out), (cx + hs, cy - r_out), (cx + hs, cy + r_out), (cx - hs, cy + r_out)]
        _draw_poly_mapped(sheet, pts, map_fn, lw_mm=0.40, zorder=zorder, fill_white=True)
        sheet.draw_line(map_fn(cx - hs, cy - r_out * 0.35), map_fn(cx + hs, cy + r_out * 0.15), kind="visible", lw_mm=0.32, zorder=zorder + 0.1)
    else:
        pts = [(cx - r_out, cy - hs), (cx + r_out, cy - hs), (cx + r_out, cy + hs), (cx - r_out, cy + hs)]
        _draw_poly_mapped(sheet, pts, map_fn, lw_mm=0.40, zorder=zorder, fill_white=True)
        sheet.draw_line(map_fn(cx - r_out * 0.35, cy - hs), map_fn(cx + r_out * 0.15, cy + hs), kind="visible", lw_mm=0.32, zorder=zorder + 0.1)


def draw_retaining_ring(
    sheet,
    x_center: float,
    r_inner: float,
    r_outer: float,
    thickness: float = 1.75,
    both_sides: bool = True,
    tf: Callable[[float, float], tuple[float, float]] | None = None,
    scale: float = 1.0,
    zorder: float = 6.8,
) -> None:
    """绘制 GB/T 894.1 轴用弹性挡圈（斜剖或涂黑/细密剖面矩形环，默认双侧对称）。"""
    map_fn = _make_tf(tf, scale)
    ht = thickness * 0.5
    top_pts = [(x_center - ht, r_inner), (x_center + ht, r_inner), (x_center + ht, r_outer), (x_center - ht, r_outer)]
    halves = [top_pts, [(px, -py) for px, py in top_pts]] if both_sides else [top_pts]
    for half in halves:
        _draw_poly_mapped(sheet, half, map_fn, lw_mm=0.40, zorder=zorder, fill_white=True)
        sheet.draw_hatch_polygon([map_fn(px, py) for px, py in half], spacing=0.75, angle_deg=45.0, zorder=zorder + 0.1, lw_mm=0.18)


def draw_round_nut_and_washer(
    sheet,
    x_start: float,
    nominal_d: float = 22.0,
    nut_width: float = 6.0,
    washer_thick: float = 1.25,
    tf: Callable[[float, float], tuple[float, float]] | None = None,
    scale: float = 1.0,
    zorder: float = 6.8,
) -> None:
    """绘制 GB/T 812 圆螺母 + GB/T 858 止动垫圈组合（含外缘开槽与止动折耳）。"""
    map_fn = _make_tf(tf, scale)
    r_in = nominal_d * 0.5
    r_out = nominal_d * 0.78
    r_slot = r_out - max(1.5, 0.10 * nominal_d)
    # 止动垫圈（左侧薄片）
    wt = float(washer_thick)
    for sgn in (1.0, -1.0):
        w_pts = [(x_start, sgn * r_in), (x_start + wt, sgn * r_in), (x_start + wt, sgn * (r_out + 0.8)), (x_start, sgn * (r_out + 0.8))]
        _draw_poly_mapped(sheet, w_pts, map_fn, lw_mm=0.38, zorder=zorder, fill_white=True)
    # 圆螺母（上下剖视半剖轮廓 + 槽线）
    nx0 = x_start + wt
    nx1 = nx0 + float(nut_width)
    for sgn in (1.0, -1.0):
        n_pts = [(nx0, sgn * r_in), (nx1, sgn * r_in), (nx1, sgn * r_out), (nx0, sgn * r_out)]
        _draw_poly_mapped(sheet, n_pts, map_fn, lw_mm=0.42, zorder=zorder, fill_white=True)
        sheet.draw_hatch_polygon([map_fn(px, py) for px, py in n_pts], spacing=1.1, angle_deg=-45.0, zorder=zorder + 0.1, lw_mm=0.18)
        sheet.draw_line(map_fn(nx0, sgn * r_slot), map_fn(nx1, sgn * r_slot), kind="visible", lw_mm=0.32, zorder=zorder + 0.2)


def draw_woodruff_key(
    sheet,
    center: Sequence[float],
    d_key: float = 13.0,
    height: float = 5.0,
    tf: Callable[[float, float], tuple[float, float]] | None = None,
    scale: float = 1.0,
    zorder: float = 6.7,
) -> None:
    """绘制 GB/T 1099.1 半圆键（半圆弧底面 + 平顶面，装配图中不剖白底遮罩）。"""
    map_fn = _make_tf(tf, scale)
    cx, cy = float(center[0]), float(center[1])
    R = d_key * 0.5
    dy = float(height) - R
    if dy < 0.0 and abs(dy) < R:
        delta = math.asin(min(1.0, abs(dy) / R))
        a0 = math.radians(180.0 - math.degrees(delta))
        a1 = math.radians(360.0 + math.degrees(delta))
    else:
        a0, a1 = math.radians(180.0), math.radians(360.0)
    pts = [(cx + R * math.cos(a0 + (a1 - a0) * (k / 24.0)), cy + R * math.sin(a0 + (a1 - a0) * (k / 24.0))) for k in range(25)]
    _draw_poly_mapped(sheet, pts, map_fn, closed=True, lw_mm=0.42, zorder=zorder, fill_white=True)


def draw_socket_head_screw(
    sheet,
    head_anchor: Sequence[float],
    nominal_d: float = 5.0,
    length: float = 16.0,
    orientation: str = "down",
    tf: Callable[[float, float], tuple[float, float]] | None = None,
    scale: float = 1.0,
    zorder: float = 7.0,
) -> None:
    """绘制 GB/T 70.1 内六角圆柱头螺钉（支持四向、含内六角凹孔剖线与不剖白底遮罩）。"""
    map_fn = _make_tf(tf, scale)
    d = float(nominal_d)
    dk = round(d * 1.7, 2)
    k_h = round(d * 1.0, 2)
    r_h = dk * 0.5
    r_min = _lookup_bolt_by_d(d)["d_minor"] * 0.5
    s_hex = max(2.0, round(d * 0.8, 2))
    t_hex = round(k_h * 0.52, 2)
    uv, muv = _make_fastener_frame(head_anchor, orientation, map_fn)

    ch_h = min(0.6, 0.1 * dk)
    _draw_poly_mapped(
        sheet,
        [uv(ch_h, -r_h), uv(0.0, -(r_h - ch_h)), uv(0.0, r_h - ch_h), uv(ch_h, r_h), uv(k_h, r_h), uv(k_h, -r_h)],
        map_fn,
        lw_mm=0.42,
        zorder=zorder,
        fill_white=True,
    )
    sheet.draw_line(muv(ch_h, -r_h), muv(ch_h, r_h), kind="thin", lw_mm=0.22, zorder=zorder + 0.1)
    r_hex = s_hex * 0.5
    sheet.draw_polyline([muv(0.0, -r_hex), muv(t_hex, -r_hex), muv(t_hex, r_hex), muv(0.0, r_hex)], closed=False, kind="hidden", lw_mm=0.22, zorder=zorder + 0.1)
    _draw_threaded_shank(sheet, uv, muv, k_h, k_h + float(length), d, r_min, map_fn, zorder)


def draw_set_screw(
    sheet,
    head_anchor: Sequence[float],
    nominal_d: float = 4.0,
    length: float = 10.0,
    point_type: str = "cone",
    orientation: str = "down",
    tf: Callable[[float, float], tuple[float, float]] | None = None,
    scale: float = 1.0,
    zorder: float = 7.0,
) -> None:
    """绘制 GB/T 65 开槽锥端（或平端 flat）紧定螺钉（全长外螺纹，不剖白底遮罩）。"""
    map_fn = _make_tf(tf, scale)
    d = float(nominal_d)
    r_maj = d * 0.5
    r_min = _lookup_bolt_by_d(d)["d_minor"] * 0.5
    uv, muv = _make_fastener_frame(head_anchor, orientation, map_fn)

    u_end = float(length)
    if point_type == "cone":
        cone_h = max(1.2, r_maj * 1.1)
        u_cyl = max(1.5, u_end - cone_h)
        _draw_poly_mapped(
            sheet,
            [uv(0.0, -r_maj), uv(u_cyl, -r_maj), uv(u_end, 0.0), uv(u_cyl, r_maj), uv(0.0, r_maj)],
            map_fn,
            lw_mm=0.40,
            zorder=zorder,
            fill_white=True,
        )
        u_t_end = u_end - cone_h
        sheet.draw_line(muv(0.0, -r_min), muv(u_t_end, -r_min), kind="thin", lw_mm=0.20, zorder=zorder + 0.1)
        sheet.draw_line(muv(0.0, r_min), muv(u_t_end, r_min), kind="thin", lw_mm=0.20, zorder=zorder + 0.1)
    else:
        _draw_threaded_shank(sheet, uv, muv, 0.0, u_end, d, r_min, map_fn, zorder)

    slot_w = max(0.7, 0.22 * d)
    slot_d = max(1.2, 0.35 * d)
    _draw_poly_mapped(
        sheet,
        [uv(0.0, -slot_w * 0.5), uv(slot_d, -slot_w * 0.5), uv(slot_d, slot_w * 0.5), uv(0.0, slot_w * 0.5)],
        map_fn,
        lw_mm=0.25,
        zorder=zorder + 0.1,
        fill_white=True,
    )


def draw_helical_spring(
    sheet,
    center_start: Sequence[float],
    D_mean: float = 16.0,
    wire_d: float = 2.0,
    free_height: float = 36.0,
    n_active: float = 5.0,
    mode: str = "section",
    orientation: str = "horizontal",
    tf: Callable[[float, float], tuple[float, float]] | None = None,
    scale: float = 1.0,
    zorder: float = 6.5,
) -> None:
    """
    绘制符合 GB/T 4459.4-2003 的圆柱螺旋压缩弹簧（含两端并紧磨平圈）：
    - mode="section"：全剖视图（左侧/上侧与右侧/下侧圆形截面自动绘剖面线或涂黑，中心斜直线连接）；
    - mode="simplified"：简化画法（中心线 + 外框双点画线/细实线斜交叉）。
    """
    map_fn = _make_tf(tf, scale)
    sx, sy = float(center_start[0]), float(center_start[1])
    ux, uy = (1.0, 0.0) if orientation == "horizontal" else (0.0, 1.0)
    nx, ny = -uy, ux
    muv = lambda u, v: map_fn(sx + u * ux + v * nx, sy + u * uy + v * ny)

    r_mean = float(D_mean) * 0.5
    rw = float(wire_d) * 0.5
    H = float(free_height)
    n_turns = max(2, int(round(n_active)))
    pitch = max(wire_d * 1.25, (H - 2.0 * wire_d) / max(1, n_turns))

    if mode == "simplified":
        pts = [(0.0, -r_mean - rw), (H, -r_mean - rw), (H, r_mean + rw), (0.0, r_mean + rw)]
        _draw_poly_mapped(sheet, [(sx + u * ux + v * nx, sy + u * uy + v * ny) for u, v in pts], map_fn, lw_mm=0.35, zorder=zorder)
        for k in range(n_turns):
            u0 = wire_d + k * pitch
            sheet.draw_line(muv(u0, -r_mean), muv(u0 + 0.5 * pitch, r_mean), kind="visible", lw_mm=0.38, zorder=zorder + 0.1)
            sheet.draw_line(muv(u0 + 0.5 * pitch, r_mean), muv(u0 + pitch, -r_mean), kind="visible", lw_mm=0.38, zorder=zorder + 0.1)
        return

    # 剖视图：上下各一组圆形线径截面 + 对角线轮廓
    top_centers = [rw] + [rw + wire_d + k * pitch for k in range(n_turns)] + [H - rw]
    bot_centers = [rw + 0.5 * wire_d + k * pitch for k in range(n_turns + 1)]
    r_screen = math.hypot(muv(rw, 0.0)[0] - muv(0.0, 0.0)[0], muv(rw, 0.0)[1] - muv(0.0, 0.0)[1])

    for k in range(len(top_centers) - 1):
        u_t = top_centers[k]
        if k < len(bot_centers):
            u_b = bot_centers[k]
            sheet.draw_line(muv(u_t, r_mean - rw), muv(u_b, -r_mean + rw), kind="thin", lw_mm=0.22, zorder=zorder - 0.1)
            sheet.draw_line(muv(u_t, r_mean + rw), muv(u_b, -r_mean - rw), kind="thin", lw_mm=0.22, zorder=zorder - 0.1)

    for u_c in top_centers:
        c_pt = muv(u_c, r_mean)
        sheet.ax.add_patch(Circle(c_pt, r_screen, facecolor="white", edgecolor="black", linewidth=mm_lw(0.38), zorder=zorder + 0.2))
        pts_c = [(c_pt[0] + r_screen * math.cos(2 * math.pi * i / 16), c_pt[1] + r_screen * math.sin(2 * math.pi * i / 16)) for i in range(16)]
        sheet.draw_hatch_polygon(pts_c, spacing=max(0.55, r_screen * 0.6), angle_deg=45.0, zorder=zorder + 0.3, lw_mm=0.16)
    for u_c in bot_centers:
        c_pt = muv(u_c, -r_mean)
        sheet.ax.add_patch(Circle(c_pt, r_screen, facecolor="white", edgecolor="black", linewidth=mm_lw(0.38), zorder=zorder + 0.2))
        pts_c = [(c_pt[0] + r_screen * math.cos(2 * math.pi * i / 16), c_pt[1] + r_screen * math.sin(2 * math.pi * i / 16)) for i in range(16)]
        sheet.draw_hatch_polygon(pts_c, spacing=max(0.55, r_screen * 0.6), angle_deg=45.0, zorder=zorder + 0.3, lw_mm=0.16)


def draw_spline_shaft_views(
    sheet,
    front_origin: Sequence[float],
    section_center: Sequence[float] | None,
    N: int = 8,
    d_minor: float = 26.0,
    d_major: float = 30.0,
    b_key: float = 6.0,
    spline_len: float = 55.0,
    runout_r: float = 9.0,
    scale: float = 1.0,
) -> dict:
    """
    绘制 GB/T 4459.3-2000 矩形外花键主视图（大径粗实线、小径平行细实线、工作长度终止细实线及 R 铣刀退刀细实线圆弧）
    与可选移出断面图（剖面填充）。
    """
    fx, fy = float(front_origin[0]), float(front_origin[1])
    rmaj = (d_major * 0.5) * scale
    rmin = (d_minor * 0.5) * scale
    hb = (b_key * 0.5) * scale
    slen = spline_len * scale
    rr = runout_r * scale

    # 主视图：大径上下外轮廓（粗实线）+ 小径水平直线（细实线）+ 工作长度终止线（细实线）+ R 退刀圆弧（细实线）
    sheet.draw_line((fx, fy - rmaj), (fx, fy + rmaj), kind="visible", zorder=4)
    sheet.draw_line((fx, fy + rmaj), (fx + slen, fy + rmaj), kind="visible", zorder=4)
    sheet.draw_line((fx, fy - rmaj), (fx + slen, fy - rmaj), kind="visible", zorder=4)
    sheet.draw_line((fx, fy + rmin), (fx + slen, fy + rmin), kind="thin", zorder=3.5)
    sheet.draw_line((fx, fy - rmin), (fx + slen, fy - rmin), kind="thin", zorder=3.5)
    sheet.draw_line((fx + slen, fy - rmaj), (fx + slen, fy + rmaj), kind="thin", zorder=3.5)

    # 铣刀退刀圆弧（从工作长度终止处向上/向下翘起至大径，细实线）
    h_diff = max(0.2, rmaj - rmin)
    dx_arc = math.sqrt(max(0.1, rr * rr - (rr - h_diff) ** 2))
    ang_s = math.degrees(math.acos(max(-1.0, min(1.0, (rr - h_diff) / rr))))
    sheet.draw_arc((fx + slen, fy + rmin + rr), rr, 270.0, 270.0 + ang_s, kind="thin", zorder=3.5)
    sheet.draw_arc((fx + slen, fy - rmin - rr), rr, 90.0 - ang_s, 90.0, kind="thin", zorder=3.5)
    sheet.draw_centerline((fx, fy), (fx + slen + dx_arc + 4.0, fy), extend=4.0)

    sec_bbox = None
    if section_center is not None:
        cx, cy = float(section_center[0]), float(section_center[1])
        sheet.draw_cross_centerlines((cx, cy), rmaj, extend=4.0)
        poly_pts: list[tuple[float, float]] = []
        half_ang_maj = math.asin(min(0.95, hb / max(1e-6, rmaj)))
        half_ang_min = math.asin(min(0.95, hb / max(1e-6, rmin)))
        step = 2.0 * math.pi / max(3, int(N))
        for k in range(int(N)):
            th = k * step
            # 当前齿顶弧
            for m in range(5):
                a = (th - half_ang_maj) + (2.0 * half_ang_maj) * (m / 4.0)
                poly_pts.append((cx + rmaj * math.cos(a), cy + rmaj * math.sin(a)))
            # 齿侧降到小径，再沿小径弧到下一齿侧
            a_r_min = th + half_ang_min
            a_next_min = (k + 1) * step - half_ang_min
            for m in range(5):
                a = a_r_min + (a_next_min - a_r_min) * (m / 4.0)
                poly_pts.append((cx + rmin * math.cos(a), cy + rmin * math.sin(a)))
        sheet.draw_polyline(poly_pts, closed=True, kind="visible", zorder=4)
        sheet.draw_hatch_polygon(poly_pts, spacing=2.0, angle_deg=45.0, zorder=2.5)
        sec_bbox = (cx - rmaj, cy - rmaj, cx + rmaj, cy + rmaj)

    return {"front_bbox": (fx, fy - rmaj, fx + slen + dx_arc, fy + rmaj), "section_bbox": sec_bbox}


def draw_spline_hub_views(
    sheet,
    front_origin: Sequence[float],
    end_center: Sequence[float] | None = None,
    N: int = 8,
    d_minor: float = 42.0,
    d_major: float = 48.0,
    b_key: float = 8.0,
    outer_d: float = 72.0,
    hub_len: float = 45.0,
    scale: float = 1.0,
    d_tol: str = "H7",
    D_tol: str = "H10",
    B_tol: str = "H11",
    datum_letter: str = "A",
    pos_tol: str = "0.02Ⓜ",
    sym_tol: str = "0.015",
    tooth_ra: str = "3.2",
    draw_callout: bool = True,
) -> dict:
    """
    绘制 GB/T 4459.3-2000 + GB/T 1144-2001 矩形内花键套轴向全剖视图与可选端视图（小径定心）：
    - 主剖视图：大小径均粗实线，剖面线止于大径线，可选引出 ⎍ N×d×D×B / GB/T 1144-2001；
    - 端视图：小径粗实线（顶部开口）、大径细实线 + 顶部单齿槽粗实线齿廓，下方内小外大标 Φd{d_tol}(基准A) 与 ΦD{D_tol}，
      上方标键槽宽 {b_key}{B_tol} 及叠放位置度/对称度框格（顶部带 Ra 粗糙度）。
    """
    fx, fy = float(front_origin[0]), float(front_origin[1])
    rmaj = (d_major * 0.5) * scale
    rmin = (d_minor * 0.5) * scale
    rout = (outer_d * 0.5) * scale
    hb = (b_key * 0.5) * scale
    hlen = hub_len * scale

    # 1. 轴向全剖视图：外圆、大径、小径均为粗实线，剖面线止于大径线
    top_wall = [(fx, fy + rmaj), (fx + hlen, fy + rmaj), (fx + hlen, fy + rout), (fx, fy + rout)]
    bot_wall = [(fx, fy - rout), (fx + hlen, fy - rout), (fx + hlen, fy - rmaj), (fx, fy - rmaj)]
    sheet.draw_polyline(top_wall, closed=True, kind="visible", zorder=4)
    sheet.draw_polyline(bot_wall, closed=True, kind="visible", zorder=4)
    sheet.draw_hatch_polygon(top_wall, spacing=2.2, angle_deg=45.0, zorder=2.5)
    sheet.draw_hatch_polygon(bot_wall, spacing=2.2, angle_deg=45.0, zorder=2.5)
    # 小径线及端面投影封闭粗实线
    sheet.draw_line((fx, fy + rmin), (fx + hlen, fy + rmin), kind="visible", zorder=4)
    sheet.draw_line((fx, fy - rmin), (fx + hlen, fy - rmin), kind="visible", zorder=4)
    sheet.draw_line((fx, fy - rmaj), (fx, fy + rmaj), kind="visible", zorder=4)
    sheet.draw_line((fx + hlen, fy - rmaj), (fx + hlen, fy + rmaj), kind="visible", zorder=4)
    sheet.draw_centerline((fx, fy), (fx + hlen, fy), extend=4.0)

    if draw_callout:
        sheet.add_spline_callout(
            (fx + hlen * 0.35, fy + rmaj),
            (fx + hlen * 0.52, fy + rout + 12.0),
            spec=f"{int(N)}×{d_minor:g}×{d_major:g}×{b_key:g}",
            std_code="GB/T 1144-2001",
            size_pt=8.4,
        )

    front_bbox = (fx, fy - rout, fx + hlen, fy + rout)
    end_bbox = None
    if end_center is not None:
        cx, cy = float(end_center[0]), float(end_center[1])
        sheet.draw_cross_centerlines((cx, cy), rout, extend=4.0)
        sheet.draw_circle((cx, cy), rout, kind="visible", zorder=4)
        sheet.draw_circle((cx, cy), rmaj, kind="thin", zorder=3.5)

        deg_min = math.degrees(math.asin(min(0.95, hb / max(1e-6, rmin))))
        deg_maj = math.degrees(math.asin(min(0.95, hb / max(1e-6, rmaj))))
        sheet.draw_arc((cx, cy), rmin, 90.0 + deg_min, 450.0 - deg_min, kind="visible", zorder=4)
        sheet.draw_arc((cx, cy), rmaj, 90.0 - deg_maj, 90.0 + deg_maj, kind="visible", zorder=4)
        y_side_min = math.sqrt(max(0.0, rmin * rmin - hb * hb))
        y_side_maj = math.sqrt(max(0.0, rmaj * rmaj - hb * hb))
        sheet.draw_line((cx - hb, cy + y_side_min), (cx - hb, cy + y_side_maj), kind="visible", zorder=4)
        sheet.draw_line((cx + hb, cy + y_side_min), (cx + hb, cy + y_side_maj), kind="visible", zorder=4)

        # 下方内小外大标小径与大径（小径挂基准 A）
        sheet.add_linear_dim(
            (cx - rmin, cy),
            (cx + rmin, cy),
            offset=-(rout + 10.0),
            text=f"Φ{d_minor:g}{d_tol}",
            orientation="horizontal",
            datum_letter=datum_letter,
            datum_side="end",
            size_pt=8.4,
        )
        sheet.add_linear_dim(
            (cx - rmaj, cy),
            (cx + rmaj, cy),
            offset=-(rout + 19.5),
            text=f"Φ{d_major:g}{D_tol}",
            orientation="horizontal",
            size_pt=8.4,
        )

        # 上方键槽宽及叠放复合 GD&T 框格（带框顶 Ra，左侧水平引出后 90° 折下对齐槽宽界线）
        dim_y_kw = cy + rout + 7.0
        sheet.add_linear_dim(
            (cx - hb, cy + y_side_maj),
            (cx + hb, cy + y_side_maj),
            offset=dim_y_kw - (cy + y_side_maj),
            text=f"{b_key:g}{B_tol}",
            orientation="horizontal",
            narrow_text_side="left",
            size_pt=8.4,
        )
        gdt_rows = [
            {"symbol": "position", "tol_text": pos_tol, "datums": [datum_letter]},
            {"symbol": "symmetry", "tol_text": sym_tol, "datums": [datum_letter]},
        ]
        sheet.add_gdt_frames(
            (cx + hb + 6.5, dim_y_kw + 4.5),
            gdt_rows,
            arrow_pt=(cx + hb, dim_y_kw),
            elbow_pt=(cx + hb, dim_y_kw + 7.5),
            row_h=6.0,
            top_roughness=tooth_ra,
        )
        end_bbox = (cx - rout - 6.0, cy - rout - 32.0, cx + max(rout + 6.0, 42.0), dim_y_kw + 25.0)

    return {"front_bbox": front_bbox, "end_bbox": end_bbox}


def draw_worm_wheel_section(
    sheet,
    center: Sequence[float],
    m: float = 1.5,
    z2: int = 25,
    d1_worm: float = 22.5,
    face_w: float = 26.0,
    bore_d: float = 30.0,
    hub_d: float = 36.0,
    scale: float = 1.0,
    x2: float = 0.0,
    center_distance: float | None = None,
) -> dict:
    """
    绘制 GB/T 10089 圆柱蜗轮全剖主视图（含共享咽喉圆心的喉圆、分度圆细点画线、齿根凹弧及轮毂）。
    """
    cx, cy = float(center[0]), float(center[1])
    d2 = m * z2
    da2 = d2 + 2.0 * m * (1.0 + x2)
    df2 = d2 - 2.0 * m * (1.2 - x2)
    d_outer = da2 + 2.0 * m
    rp = (d2 * 0.5) * scale
    ra = (da2 * 0.5) * scale
    rf = (df2 * 0.5) * scale
    ro = (d_outer * 0.5) * scale
    rb = (bore_d * 0.5) * scale
    rh = (hub_d * 0.5) * scale
    bw = face_w * scale
    x0, x1 = cx - bw * 0.5, cx + bw * 0.5

    # 共享咽喉圆心距轴线 a = 0.5*(d1 + d2) + x2*m（喉圆半径 R_throat = a - da2/2）
    a_mm = float(center_distance) if center_distance is not None else (0.5 * (d1_worm + d2) + x2 * m)
    a_s = max(ro + 2.0 * scale, a_mm * scale)
    r_tip = max(1.0, a_s - ra)
    r_pitch = max(1.0, a_s - rp)
    r_root = max(1.0, a_s - rf)
    sheet.draw_centerline((x0 - 4.0, cy), (x1 + 4.0, cy), extend=3.0)
    sheet.draw_centerline((cx, cy - ro - 3.0), (cx, cy + ro + 3.0), extend=2.0)

    for sgn in (1.0, -1.0):
        # 齿顶喉弧、分度圆弧、齿根凹弧共享同一咽喉圆心 (cx, cy + sgn * a_s)
        span_x = min(bw * 0.42, r_tip * 0.90)
        tip_span_x = span_x * 0.85
        y_throat_c = cy + sgn * a_s
        half_ang_root = math.degrees(math.asin(min(0.95, span_x / r_root)))
        half_ang_pitch = math.degrees(math.asin(min(0.95, span_x / r_pitch)))
        half_ang_tip = math.degrees(math.asin(min(0.95, tip_span_x / r_tip)))
        if sgn > 0:
            sheet.draw_arc((cx, y_throat_c), r_root, 270.0 - half_ang_root, 270.0 + half_ang_root, kind="visible", zorder=4)
            sheet.draw_arc((cx, y_throat_c), r_tip, 270.0 - half_ang_tip, 270.0 + half_ang_tip, kind="visible", zorder=4)
            sheet.draw_arc((cx, y_throat_c), r_pitch, 270.0 - half_ang_pitch, 270.0 + half_ang_pitch, kind="center", zorder=3)
        else:
            sheet.draw_arc((cx, y_throat_c), r_root, 90.0 - half_ang_root, 90.0 + half_ang_root, kind="visible", zorder=4)
            sheet.draw_arc((cx, y_throat_c), r_tip, 90.0 - half_ang_tip, 90.0 + half_ang_tip, kind="visible", zorder=4)
            sheet.draw_arc((cx, y_throat_c), r_pitch, 90.0 - half_ang_pitch, 90.0 + half_ang_pitch, kind="center", zorder=3)

        # 将齿顶喉弧两端与端面齿根/外圆封闭连接，杜绝浮空弧段
        dy_tip_end = r_tip - math.sqrt(max(0.0, r_tip**2 - tip_span_x**2))
        y_tip_end = cy + sgn * (ra + dy_tip_end)
        y_outer_chamfer = cy + sgn * ro
        y_root_end = cy + sgn * rf
        sheet.draw_polyline(
            [
                (cx - tip_span_x, y_tip_end),
                (x0, y_outer_chamfer),
                (x0, y_root_end),
            ],
            closed=False,
            kind="visible",
            zorder=4,
        )
        sheet.draw_polyline(
            [
                (cx + tip_span_x, y_tip_end),
                (x1, y_outer_chamfer),
                (x1, y_root_end),
            ],
            closed=False,
            kind="visible",
            zorder=4,
        )

        # 外缘与轮体剖面多边形
        throat_pts = []
        for k in range(13):
            px = (cx - span_x) + (2.0 * span_x) * (k / 12.0)
            dy_sag = r_root - math.sqrt(max(0.0, r_root**2 - (px - cx) ** 2))
            throat_pts.append((px, cy + sgn * (rf + dy_sag)))
        body_poly = [
            (x0, cy + sgn * rb),
            (x1, cy + sgn * rb),
            (x1, cy + sgn * rh),
            (x1, cy + sgn * rf),
        ] + list(reversed(throat_pts)) + [
            (x0, cy + sgn * rf),
            (x0, cy + sgn * rh),
        ]
        sheet.draw_polyline(body_poly, closed=True, kind="visible", zorder=4)
        sheet.draw_hatch_polygon(body_poly, spacing=2.2, angle_deg=45.0, zorder=3)

    sheet.draw_line((x0, cy - rb), (x0, cy + rb), kind="visible", zorder=4)
    sheet.draw_line((x1, cy - rb), (x1, cy + rb), kind="visible", zorder=4)
    return {
        "d2": d2,
        "da2": da2,
        "df2": df2,
        "center_distance": a_mm,
        "throat_radius": a_mm - da2 * 0.5,
        "bbox": (x0, cy - ro, x1, cy + ro),
    }
