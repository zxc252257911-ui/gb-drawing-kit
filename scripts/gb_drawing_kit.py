# -*- coding: utf-8 -*-
"""
GB/T 国标机械工程图无头矢量渲染工具包（纯 Python / 零外部 CAD 交互）。

核心特性：
1. 严格 1:1 真实毫米坐标系（A4H/A4V/A3/A2），输出无限缩放矢量 PDF 与 300DPI PNG。
2. 跨平台优先加载仿宋字体（支持 `GB_DRAWING_FONT` 环境变量与 Windows/macOS/Linux 自动探测），矢量 PDF 内嵌 Type42 字体，中文与负号零乱码。
3. 支持从 SolidWorks 导出的 DXF 按区域裁剪与分层线宽渲染（粗实线/细实线/虚线/中心线）。
4. 内置全套国标标注：线性尺寸（含上下偏差堆叠）、直径/半径、引线说明、60° 粗糙度、
   纯矢量形位公差框格（同轴度/跳动/垂直度/平行度/对称度等）、基准符号、剖切符号与技术要求。
"""

from __future__ import annotations

from contextlib import contextmanager
import math
import re
from pathlib import Path
from typing import Iterable, Sequence

import ezdxf
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Arc, Circle, Polygon, Rectangle

if __package__:
    from ._gb_common import (
        SHEET_SIZES_MM,
        clip_segment_to_rect,
        find_gb_font_path,
        iter_flat_entities,
        mm_lw as _mm_lw,
    )
else:
    from _gb_common import (
        SHEET_SIZES_MM,
        clip_segment_to_rect,
        find_gb_font_path,
        iter_flat_entities,
        mm_lw as _mm_lw,
    )


# 全局字体与 PDF 内嵌设置，杜绝负号方块与缺字
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["pdf.fonttype"] = 42
plt.rcParams["ps.fonttype"] = 42

_LINE_STYLES: dict[str, tuple[str, float, object]] = {
    "visible": ("black", 0.50, "-"),
    "thick": ("black", 0.50, "-"),
    "thin": ("black", 0.25, "-"),
    "hidden": ("black", 0.25, (0, (4.0, 2.0))),
    "center": ("black", 0.22, (0, (10.0, 2.0, 2.0, 2.0))),
    "phantom": ("black", 0.22, (0, (10.0, 2.0, 2.0, 2.0, 2.0, 2.0))),
    "thick_center": ("black", 0.50, (0, (10.0, 2.0, 2.0, 2.0))),
}


def _find_gb_font() -> FontProperties:
    """优先查找跨平台仿宋或开源替代字体，不存在时回退到 sans-serif。"""
    fp = find_gb_font_path("drawing")
    if fp is not None:
        return FontProperties(fname=str(fp))
    return FontProperties(family="sans-serif")


class GBDrawingSheet:
    """国标（GB/T）二维工程图画布，所有坐标单位均为毫米（mm）。"""

    def __init__(
        self,
        size: str = "A3",
        bg_color: str = "white",
        gb_strict_margin: bool = True,
        view_scale: float = 1.0,
    ):
        key = size.upper()
        if key not in SHEET_SIZES_MM:
            raise ValueError(f"不支持的图幅 '{size}'，可选: {list(SHEET_SIZES_MM.keys())}")
        self.size_name = key
        self.width, self.height = SHEET_SIZES_MM[key]
        self.font = _find_gb_font()

        self.fig = plt.figure(figsize=(self.width / 25.4, self.height / 25.4), facecolor=bg_color)
        self.ax = self.fig.add_axes([0.0, 0.0, 1.0, 1.0], facecolor=bg_color)
        self.ax.set_xlim(0.0, self.width)
        self.ax.set_ylim(0.0, self.height)
        self.ax.set_aspect("equal", adjustable="box")
        self.ax.axis("off")

        # GB/T 14689-2008 表 1：留装订边 a=25mm 时，A3/A4 周边宽 c=5mm，A0/A1/A2 周边宽 c=10mm
        c_margin = 5.0 if (gb_strict_margin and key in ("A3", "A4H", "A4V")) else 10.0
        self.margin_left = 25.0
        self.margin_right = c_margin
        self.margin_top = c_margin
        self.margin_bottom = c_margin
        self.inner_rect = (
            self.margin_left,
            self.margin_bottom,
            self.width - self.margin_right,
            self.height - self.margin_top,
        )
        self.view_scale = float(view_scale) if float(view_scale) > 0 else 1.0
        self._last_tb_bbox: tuple[float, float, float, float] | None = None
        # 2.0/3.0 元数据追踪与同构 DXF 矢量指令记录
        self._annotations: list[dict] = []
        self._dxf_records: list[dict] = []
        self._dxf_layer_override: str | None = None
        self._dxf_suppress_depth: int = 0

    def set_view_scale(self, scale: float) -> None:
        """设置当前视图绘图比例（如 1:2 传 0.5，2:1 传 2.0），后续标注自动反算真实物理尺寸。"""
        val = float(scale)
        if val <= 0:
            raise ValueError("view_scale 必须大于 0")
        self.view_scale = val

    @contextmanager
    def scaled_view(self, scale: float):
        """临时切换当前视图比例的上下文管理器，退出后自动恢复原比例。"""
        prev = self.view_scale
        self.set_view_scale(scale)
        try:
            yield
        finally:
            self.view_scale = prev

    @contextmanager
    def _dxf_layer(self, layer_name: str | None):
        prev = self._dxf_layer_override
        self._dxf_layer_override = layer_name
        try:
            yield
        finally:
            self._dxf_layer_override = prev

    @contextmanager
    def _suppress_dxf(self):
        self._dxf_suppress_depth += 1
        try:
            yield
        finally:
            self._dxf_suppress_depth = max(0, self._dxf_suppress_depth - 1)

    def _emit_dxf(self, kind: str, **payload):
        if self._dxf_suppress_depth > 0:
            return
        rec = {"type": kind}
        rec.update(payload)
        if self._dxf_layer_override and "layer" not in rec:
            rec["layer"] = self._dxf_layer_override
        self._dxf_records.append(rec)

    def _resolve_dxf_layer(self, kind: str, lw_mm: float | None = None) -> str:
        if self._dxf_layer_override:
            return self._dxf_layer_override
        k = (kind or "visible").lower()
        if k == "center" or k == "thick_center":
            return "CENTER"
        if k == "hidden":
            return "HIDDEN"
        if k == "phantom":
            return "PHANTOM"
        if k == "thin":
            return "THIN"
        if lw_mm is not None and lw_mm < 0.34:
            return "THIN"
        return "OUTLINE"

    def _record_annotation(self, kind: str, bbox: Sequence[float] | None = None, **meta):
        """记录结构化标注与表格元数据，供 2.0 自动审图或布局检查使用。"""
        entry = {"kind": kind}
        if bbox is not None:
            entry["bbox"] = [float(v) for v in bbox]
        entry.update(meta)
        self._annotations.append(entry)

    def _fit_font_pt(
        self,
        text: str,
        max_w: float,
        base_pt: float,
        min_pt: float = 5.6,
        fill_ratio: float = 0.90,
    ) -> float:
        """按目标框宽自适应缩放字号，避免标题栏/表格文字溢出格线。"""
        est = self._est_text_width_mm(text, base_pt)
        if est > max_w * fill_ratio and est > 1e-6:
            return max(min_pt, round(base_pt * (max_w * fill_ratio / est), 2))
        return base_pt

    def _draw_dxf_rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        lw_mm: float,
        layer: str,
        fill: bool = False,
        facecolor: str = "white",
        zorder: float | None = None,
    ) -> None:
        """同时在画布与 DXF 图层绘制轴对齐矩形。"""
        kw: dict = {
            "fill": fill,
            "facecolor": facecolor,
            "edgecolor": "black",
            "linewidth": _mm_lw(lw_mm),
        }
        if zorder is not None:
            kw["zorder"] = zorder
        self.ax.add_patch(Rectangle((x, y), w, h, **kw))
        self._emit_dxf(
            "lwpolyline",
            points=[(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
            closed=True,
            layer=layer,
        )

    def _draw_sheet_frame(
        self,
        tb_w_pred: float | None = None,
        tb_h_pred: float | None = None,
    ) -> None:
        """绘制外图幅边界、内图框及 GB/T 14689-2008 对中符号。"""
        x0, y0, x1, y1 = self.inner_rect
        lw_thick = _mm_lw(0.70)
        with self._dxf_layer("FRAME"):
            self._draw_dxf_rect(0.0, 0.0, self.width, self.height, lw_mm=0.25, layer="FRAME")
            self._draw_dxf_rect(x0, y0, x1 - x0, y1 - y0, lw_mm=0.70, layer="FRAME")
            cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
            if tb_w_pred is not None and tb_h_pred is not None:
                tb_left_pred = x1 - tb_w_pred
                tb_top_pred = y0 + tb_h_pred
                bot_end = y0 if (cx >= tb_left_pred - 0.5 and y0 <= tb_top_pred) else (y0 + 5.0)
                right_end = x1 if (cy <= tb_top_pred + 0.5) else (x1 - 5.0)
            else:
                bot_end = y0 + 5.0
                right_end = x1 - 5.0
            for px, py, qx, qy in [
                (cx, 0.0, cx, bot_end),
                (cx, self.height, cx, y1 - 5.0),
                (0.0, cy, x0 + 5.0, cy),
                (self.width, cy, right_end, cy),
            ]:
                self.ax.plot([px, qx], [py, qy], color="black", linewidth=lw_thick)
                self._emit_dxf("line", p1=(px, py), p2=(qx, qy), layer="FRAME")

    # ------------------------------------------------------------------
    # 1. 图框与国标标题栏
    # ------------------------------------------------------------------
    def draw_border_and_title_block(
        self,
        title: str = "零件图",
        material: str = "45钢",
        scale_text: str = "1:1",
        drawing_no: str = "JX-01",
        quantity: str = "1",
        unit_name: str = "机械工程制图",
        designer: str = "手绘参考",
        date_text: str = "",
        projection_first_angle: bool = True,
        style: str = "compact",
        sheet_info: str = "共1张 第1张",
        mass_text: str = "",
        zone_rect: Sequence[float] | None = None,
    ) -> tuple[float, float, float, float]:
        """
        绘制 GB/T 标准装订图框与右下角标题栏，返回标题栏包围盒 (xmin, ymin, xmax, ymax)。
        - style="compact"（默认）：140×36mm 紧凑教学/通用标题栏；
        - style="gb180"：180×56mm 符合 GB/T 10609.1 的完整企业/国标标题栏；
        - style="exam_strip"：140×10mm 零件图精简条形栏（件号/名称/数量/材料）；
        - zone_rect: 可选子图区域 (zx0, zy0, zx1, zy1)，传入时仅在该子图区域内绘制标题栏（用于一图多件）。
        """
        lw_thick = _mm_lw(0.70)
        lw_thin = _mm_lw(0.25)

        st = (style or "compact").lower().strip()
        if st == "exam_strip":
            tb_w_pred, tb_h_pred = 140.0, 10.0
        elif st == "gb180":
            tb_w_pred, tb_h_pred = 180.0, 56.0
        else:
            tb_w_pred, tb_h_pred = 140.0, 36.0

        if zone_rect is None:
            x0, y0, x1, y1 = self.inner_rect
            self._draw_sheet_frame(tb_w_pred=tb_w_pred, tb_h_pred=tb_h_pred)
        else:
            x0, y0, x1, y1 = [float(v) for v in zone_rect]

        if st == "exam_strip":
            tb_w = min(140.0, max(90.0, x1 - x0))
            tb_h = 10.0
            tx0 = x1 - tb_w
            ty0 = y0
            with self._dxf_layer("TITLEBLOCK"):
                self._draw_dxf_rect(tx0, ty0, tb_w, tb_h, lw_mm=0.70, layer="TITLEBLOCK", fill=True, zorder=5)
                base_widths = [14.0, 14.0, 14.0, 44.0, 14.0, 10.0, 14.0, 16.0]
                s_w = tb_w / sum(base_widths)
                widths = [w * s_w for w in base_widths]
                cells = ["件号", drawing_no, "名称", title, "数量", quantity, "材料", material]
                vx = tx0
                ym = ty0 + tb_h * 0.5
                for idx, (cw, val) in enumerate(zip(widths, cells)):
                    if idx > 0:
                        self.ax.plot([vx, vx], [ty0, ty0 + tb_h], color="black", linewidth=lw_thin, zorder=6)
                        self._emit_dxf("line", p1=(vx, ty0), p2=(vx, ty0 + tb_h), layer="TITLEBLOCK")
                    pt = self._fit_font_pt(val, cw, 8.5 if idx % 2 == 0 else 9.0, min_pt=6.2)
                    self._text(vx + cw * 0.5, ym, val, size_pt=pt, weight=("bold" if idx == 3 else "normal"), zorder=7)
                    vx += cw
            tb_bbox = (tx0, ty0, x1, ty0 + tb_h)
            self._last_tb_bbox = tb_bbox
            return tb_bbox

        if st == "gb180":
            tb_w = 180.0
            tb_h = 56.0
            tx0 = x1 - tb_w
            ty0 = y0
            with self._dxf_layer("TITLEBLOCK"):
                self._draw_dxf_rect(tx0, ty0, tb_w, tb_h, lw_mm=0.70, layer="TITLEBLOCK", fill=True, zorder=5)
                row_h = 7.0  # 8 行共 56mm
                # 主要竖线分界：左区 82mm (0..82)、中区 48mm (82..130)、右区 50mm (130..180)
                c_l1 = tx0 + 10.0
                c_l2 = tx0 + 20.0
                c_l3 = tx0 + 36.0
                c_l4 = tx0 + 48.0
                c_l5 = tx0 + 66.0
                c_m0 = tx0 + 82.0
                c_m1 = tx0 + 96.0
                c_m2 = tx0 + 114.0
                c_r0 = tx0 + 130.0
                c_r1 = tx0 + 146.0
                c_r2 = tx0 + 163.0

                for r in range(1, 8):
                    ry = ty0 + r * row_h
                    if r == 2:
                        self.ax.plot([tx0, c_r0], [ry, ry], color="black", linewidth=lw_thin, zorder=6)
                        self._emit_dxf("line", p1=(tx0, ry), p2=(c_r0, ry), layer="TITLEBLOCK")
                    elif r in (4, 6):
                        self.ax.plot([tx0, x1], [ry, ry], color="black", linewidth=lw_thin, zorder=6)
                        self._emit_dxf("line", p1=(tx0, ry), p2=(x1, ry), layer="TITLEBLOCK")
                    elif r in (1, 3, 5, 7):
                        self.ax.plot([tx0, c_m0], [ry, ry], color="black", linewidth=lw_thin, zorder=6)
                        self._emit_dxf("line", p1=(tx0, ry), p2=(c_m0, ry), layer="TITLEBLOCK")
                self.ax.plot([c_m0, c_r0], [ty0 + 2 * row_h, ty0 + 2 * row_h], color="black", linewidth=lw_thin, zorder=6)
                self._emit_dxf("line", p1=(c_m0, ty0 + 2 * row_h), p2=(c_r0, ty0 + 2 * row_h), layer="TITLEBLOCK")
                self.ax.plot([c_r0, x1], [ty0 + 2 * row_h, ty0 + 2 * row_h], color="black", linewidth=lw_thin, zorder=6)
                self._emit_dxf("line", p1=(c_r0, ty0 + 2 * row_h), p2=(x1, ty0 + 2 * row_h), layer="TITLEBLOCK")

                vlines = [
                    (c_l1, ty0, ty0 + tb_h, lw_thin),
                    (c_l2, ty0, ty0 + tb_h, lw_thin),
                    (c_l3, ty0, ty0 + tb_h, lw_thin),
                    (c_l4, ty0, ty0 + tb_h, lw_thin),
                    (c_l5, ty0, ty0 + tb_h, lw_thin),
                    (c_m0, ty0, ty0 + tb_h, lw_thick),
                    (c_m1, ty0 + 2 * row_h, ty0 + 4 * row_h, lw_thin),
                    (c_m2, ty0 + 2 * row_h, ty0 + 4 * row_h, lw_thin),
                    (c_r0, ty0, ty0 + tb_h, lw_thick),
                    (c_r1, ty0, ty0 + 2 * row_h, lw_thin),
                    (c_r2, ty0, ty0 + 2 * row_h, lw_thin),
                ]
                for vx, vy0, vy1, lw in vlines:
                    self.ax.plot([vx, vx], [vy0, vy1], color="black", linewidth=lw, zorder=6)
                    self._emit_dxf("line", p1=(vx, vy0), p2=(vx, vy1), layer="TITLEBLOCK")

                left_table = [
                    ("标准化", "", "", "批准", "", ""),
                    ("制图", designer, date_text, "工艺", "", ""),
                    ("设计", "", "", "审核", "", ""),
                    ("更改", "单号", "签名", "年", "月", "日"),
                    ("标记", "处数", "分区", "签字", "年", "月"),
                ]
                xs_b = [tx0, c_l1, c_l2, c_l3, c_l4, c_l5, c_m0]
                for idx, row_vals in enumerate(left_table):
                    ym = ty0 + (idx + 0.5) * row_h
                    for ci, val in enumerate(row_vals):
                        if val:
                            pt = self._fit_font_pt(val, xs_b[ci + 1] - xs_b[ci], 7.4, min_pt=5.6)
                            self._text((xs_b[ci] + xs_b[ci + 1]) * 0.5, ym, val, size_pt=pt, zorder=7)

                self._text((c_m0 + c_r0) * 0.5, ty0 + 7.0 * row_h, "材料标记", size_pt=7.5, zorder=7)
                self._text((c_m0 + c_r0) * 0.5, ty0 + 5.0 * row_h, material, size_pt=9.0, zorder=7)
                self._text((c_m0 + c_m1) * 0.5, ty0 + 3.5 * row_h, "比例", size_pt=7.2, zorder=7)
                self._text((c_m1 + c_m2) * 0.5, ty0 + 3.5 * row_h, "质量", size_pt=7.2, zorder=7)
                self._text((c_m2 + c_r0) * 0.5, ty0 + 3.5 * row_h, "数量", size_pt=7.2, zorder=7)
                self._text((c_m0 + c_m1) * 0.5, ty0 + 2.5 * row_h, scale_text, size_pt=8.0, zorder=7)
                self._text((c_m1 + c_m2) * 0.5, ty0 + 2.5 * row_h, mass_text, size_pt=8.0, zorder=7)
                self._text((c_m2 + c_r0) * 0.5, ty0 + 2.5 * row_h, quantity, size_pt=8.0, zorder=7)
                self._text((c_m0 + c_r0) * 0.5, ty0 + 1.0 * row_h, sheet_info, size_pt=7.6, zorder=7)

                unit_w = x1 - c_r0
                unit_pt = self._fit_font_pt(unit_name, unit_w, 9.2, min_pt=6.4)
                self._text((c_r0 + x1) * 0.5, ty0 + 7.0 * row_h, unit_name, size_pt=unit_pt, zorder=7)

                title_pt = self._fit_font_pt(title, unit_w, 12.0, min_pt=7.0)
                self._text((c_r0 + x1) * 0.5, ty0 + 5.0 * row_h, title, size_pt=title_pt, weight="bold", zorder=7)
                self._text((c_r0 + x1) * 0.5, ty0 + 3.0 * row_h, drawing_no, size_pt=9.5, zorder=7)
                self._draw_projection_symbol((c_r0 + c_r2) * 0.5, ty0 + 1.0 * row_h, first_angle=projection_first_angle, height=5.4)
                self._text((c_r2 + x1) * 0.5, ty0 + 1.0 * row_h, "阶段", size_pt=7.5, zorder=7)
            tb_bbox = (tx0, ty0, x1, ty0 + tb_h)
            self._last_tb_bbox = tb_bbox
            return tb_bbox

        # 默认 compact 样式：标题栏总宽 140mm，高 36mm
        tb_w = 140.0
        tb_h = 36.0
        tx0 = x1 - tb_w
        ty0 = y0
        with self._dxf_layer("TITLEBLOCK"):
            self._draw_dxf_rect(tx0, ty0, tb_w, tb_h, lw_mm=0.70, layer="TITLEBLOCK", fill=True, zorder=5)

            row_h = 9.0
            col1 = tx0 + 16.0
            col2 = tx0 + 34.0
            col3 = tx0 + 52.0
            col4 = tx0 + 75.0
            col5 = tx0 + 98.0

            for r in range(1, 4):
                ry = ty0 + r * row_h
                line_end = col3 if r == 3 else x1
                self.ax.plot([tx0, line_end], [ry, ry], color="black", linewidth=lw_thin, zorder=6)
                self._emit_dxf("line", p1=(tx0, ry), p2=(line_end, ry), layer="TITLEBLOCK")

            for vx, vy_start, vy_end, lw in [
                (col1, ty0, ty0 + tb_h, lw_thin),
                (col2, ty0, ty0 + tb_h, lw_thin),
                (col3, ty0, ty0 + tb_h, lw_thick),
                (col4, ty0, ty0 + 2 * row_h, lw_thin),
                (col5, ty0, ty0 + tb_h, lw_thick),
            ]:
                self.ax.plot([vx, vx], [vy_start, vy_end], color="black", linewidth=lw, zorder=6)
                self._emit_dxf("line", p1=(vx, vy_start), p2=(vx, vy_end), layer="TITLEBLOCK")

            left_rows = [
                ("审核", "", ""),
                ("制图", designer, date_text),
                ("描图", "", ""),
                ("标记", "处数", "日期"),
            ]
            for idx, (a, b, c) in enumerate(left_rows):
                ym = ty0 + (idx + 0.5) * row_h
                self._text((tx0 + col1) * 0.5, ym, a, size_pt=8.5, zorder=7)
                self._text((col1 + col2) * 0.5, ym, b, size_pt=8.0, zorder=7)
                self._text((col2 + col3) * 0.5, ym, c, size_pt=7.5, zorder=7)

            self._text((col3 + col4) * 0.5, ty0 + 1.5 * row_h, f"比例 {scale_text}", size_pt=8.5, zorder=7)
            self._text((col4 + col5) * 0.5, ty0 + 1.5 * row_h, f"数量 {quantity}", size_pt=8.5, zorder=7)
            self._text((col3 + col4) * 0.5, ty0 + 0.5 * row_h, "材料", size_pt=8.5, zorder=7)
            self._text((col4 + col5) * 0.5, ty0 + 0.5 * row_h, material, size_pt=9.0, zorder=7)

            title_pt = self._fit_font_pt(title, x1 - col5, 12.0, min_pt=7.2)
            unit_pt = self._fit_font_pt(unit_name, col5 - col3, 9.5, min_pt=6.8)
            self._text((col3 + col5) * 0.5, ty0 + 3.0 * row_h, unit_name, size_pt=unit_pt, zorder=7)
            self._text((col5 + x1) * 0.5, ty0 + 3.0 * row_h, title, size_pt=title_pt, weight="bold", zorder=7)
            self._text((col5 + x1) * 0.5, ty0 + 1.5 * row_h, drawing_no, size_pt=9.5, zorder=7)
            self._draw_projection_symbol((col5 + x1) * 0.5, ty0 + 0.5 * row_h, first_angle=projection_first_angle, height=5.4)

        tb_bbox = (tx0, ty0, x1, ty0 + tb_h)
        self._last_tb_bbox = tb_bbox
        return tb_bbox

    def draw_multi_zone_frames(
        self,
        rows: int = 2,
        cols: int = 1,
        parts: Sequence[dict] | None = None,
        custom_zones: Sequence[Sequence[float]] | None = None,
    ) -> list[dict]:
        """
        绘制一图多件（1×2 / 2×2 / 2×3 等）标准分区图框与各子区条形标题栏。
        返回每个子区的 {"zone_rect", "tb_bbox", "part"} 列表（顺序：自上而下、从左到右）。
        """
        x0, y0, x1, y1 = self.inner_rect
        lw_thick = _mm_lw(0.70)
        self._draw_sheet_frame()

        zones: list[tuple[float, float, float, float]] = []
        if custom_zones is not None:
            for z in custom_zones:
                zr = (float(z[0]), float(z[1]), float(z[2]), float(z[3]))
                zones.append(zr)
                with self._dxf_layer("FRAME"):
                    self._draw_dxf_rect(zr[0], zr[1], zr[2] - zr[0], zr[3] - zr[1], lw_mm=0.70, layer="FRAME", zorder=4)
        else:
            zw = (x1 - x0) / max(1, int(cols))
            zh = (y1 - y0) / max(1, int(rows))
            with self._dxf_layer("FRAME"):
                for c in range(1, int(cols)):
                    vx = x0 + c * zw
                    self.ax.plot([vx, vx], [y0, y1], color="black", linewidth=lw_thick, zorder=4)
                    self._emit_dxf("line", p1=(vx, y0), p2=(vx, y1), layer="FRAME")
                for r in range(1, int(rows)):
                    hy = y1 - r * zh
                    self.ax.plot([x0, x1], [hy, hy], color="black", linewidth=lw_thick, zorder=4)
                    self._emit_dxf("line", p1=(x0, hy), p2=(x1, hy), layer="FRAME")
            for r in range(int(rows)):
                zy1 = y1 - r * zh
                zy0 = zy1 - zh
                for c in range(int(cols)):
                    zx0 = x0 + c * zw
                    zx1 = zx0 + zw
                    zones.append((zx0, zy0, zx1, zy1))

        part_list = list(parts or [])
        results: list[dict] = []
        for idx, zrect in enumerate(zones):
            pinfo = dict(part_list[idx]) if idx < len(part_list) else {}
            tb_bbox = self.draw_border_and_title_block(
                title=str(pinfo.get("title", f"零件{idx + 1}")),
                material=str(pinfo.get("material", "45")),
                drawing_no=str(pinfo.get("drawing_no", str(idx + 1))),
                quantity=str(pinfo.get("quantity", "1")),
                style=str(pinfo.get("style", "exam_strip")),
                zone_rect=zrect,
            )
            if pinfo.get("general_roughness") is not None:
                gr = pinfo["general_roughness"]
                if isinstance(gr, dict):
                    self.add_general_roughness(tb_bbox=tb_bbox, **gr)
                else:
                    self.add_general_roughness(ra_text=str(gr), tb_bbox=tb_bbox)
            results.append({"zone_rect": zrect, "tb_bbox": tb_bbox, "part": pinfo})
        return results

    def _draw_projection_symbol(self, cx: float, cy: float, first_angle: bool = True, height: float = 5.4):
        """绘制 GB/T 14689 / GB/T 17451 标准第一角（或第三角）投影特征符号。"""
        h = height
        r_big = h * 0.5
        r_small = h * 0.25
        cone_len = h * 1.15
        gap = h * 0.55
        total_w = cone_len + gap + 2.0 * r_big
        x_start = cx - total_w * 0.5

        if first_angle:
            # GB/T 14689 / GB/T 17451 / ISO 5456-2 第一角投影：左侧圆台（左小右大）+ 右侧同心圆
            x_cone_l = x_start
            x_cone_r = x_start + cone_len
            x_circle = x_cone_r + gap + r_big
            pts = [
                (x_cone_l, cy - r_small),
                (x_cone_l, cy + r_small),
                (x_cone_r, cy + r_big),
                (x_cone_r, cy - r_big),
            ]
        else:
            # 第三角：左侧同心圆 + 右侧等腰梯形圆台（左小右大）
            x_circle = x_start + r_big
            x_cone_l = x_circle + r_big + gap
            x_cone_r = x_cone_l + cone_len
            pts = [
                (x_cone_l, cy - r_small),
                (x_cone_l, cy + r_small),
                (x_cone_r, cy + r_big),
                (x_cone_r, cy - r_big),
            ]

        self.draw_polyline(pts, closed=True, kind="thin", lw_mm=0.28, zorder=8)
        self.draw_circle((x_circle, cy), r_big, kind="thin", lw_mm=0.28, zorder=8)
        self.draw_circle((x_circle, cy), r_small, kind="thin", lw_mm=0.28, zorder=8)
        # 细点画中心线
        self.draw_line((x_start - 1.2, cy), (x_start + total_w + 1.2, cy), kind="center", lw_mm=0.18, zorder=7)
        self.draw_line((x_circle, cy - r_big - 1.0), (x_circle, cy + r_big + 1.0), kind="center", lw_mm=0.18, zorder=7)

    # ------------------------------------------------------------------
    # 2. 基础矢量几何绘制
    # ------------------------------------------------------------------
    def _text(
        self,
        x: float,
        y: float,
        text: str,
        size_pt: float = 9.5,
        ha: str = "center",
        va: str = "center",
        rotation: float = 0.0,
        color: str = "black",
        weight: str = "normal",
        zorder: int = 8,
        clear_bg: bool = False,
    ):
        fp = self.font
        if weight == "bold":
            fp = self.font.copy()
            fp.set_weight("bold")
        kwargs = {}
        if clear_bg:
            kwargs["bbox"] = dict(facecolor="white", edgecolor="none", pad=0.45)
        self._emit_dxf(
            "text",
            x=float(x),
            y=float(y),
            text=str(text),
            height_mm=float(size_pt) * 0.3528,
            ha=ha,
            va=va,
            rotation=float(rotation),
            layer=self._dxf_layer_override or "TEXT",
        )
        return self.ax.text(
            x,
            y,
            text,
            fontproperties=fp,
            fontsize=size_pt,
            ha=ha,
            va=va,
            rotation=rotation,
            rotation_mode="anchor",
            color=color,
            zorder=zorder,
            **kwargs,
        )

    def draw_line(
        self,
        p1: Sequence[float],
        p2: Sequence[float],
        kind: str = "visible",
        color: str | None = None,
        lw_mm: float | None = None,
        zorder: int = 3,
    ):
        """绘制国标图线：visible(粗实线) / thin(细实线) / hidden(虚线) / center(细点画中心线) / phantom(双点画线) / thick_center(粗点画线)。"""
        c, w, ls = _LINE_STYLES.get(kind, _LINE_STYLES["visible"])
        self.ax.plot(
            [p1[0], p2[0]],
            [p1[1], p2[1]],
            color=color or c,
            linewidth=_mm_lw(lw_mm if lw_mm is not None else w),
            linestyle=ls,
            solid_capstyle="round",
            zorder=zorder,
        )
        self._emit_dxf(
            "line",
            p1=(float(p1[0]), float(p1[1])),
            p2=(float(p2[0]), float(p2[1])),
            layer=self._resolve_dxf_layer(kind, lw_mm),
        )

    def draw_polyline(
        self,
        points: Sequence[Sequence[float]],
        closed: bool = False,
        kind: str = "visible",
        color: str | None = None,
        lw_mm: float | None = None,
        zorder: int = 3,
        fill_white: bool = False,
    ):
        pts = [(float(p[0]), float(p[1])) for p in points]
        if fill_white and len(pts) >= 3:
            self.ax.add_patch(Polygon(pts, closed=True, facecolor="white", edgecolor="none", zorder=zorder - 0.1))
        self._emit_dxf(
            "lwpolyline",
            points=pts,
            closed=bool(closed),
            layer=self._resolve_dxf_layer(kind, lw_mm),
        )
        if closed and len(pts) >= 2:
            pts.append(pts[0])
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        c, w, ls = _LINE_STYLES.get(kind, _LINE_STYLES["visible"])
        self.ax.plot(
            xs,
            ys,
            color=color or c,
            linewidth=_mm_lw(lw_mm if lw_mm is not None else w),
            linestyle=ls,
            solid_joinstyle="round",
            zorder=zorder,
        )

    def draw_circle(
        self,
        center: Sequence[float],
        radius: float,
        kind: str = "visible",
        color: str | None = None,
        lw_mm: float | None = None,
        zorder: int = 3,
    ):
        c, w, ls = _LINE_STYLES.get(kind, _LINE_STYLES["visible"])
        self.ax.add_patch(
            Circle(
                (center[0], center[1]),
                radius,
                fill=False,
                edgecolor=color or c,
                linewidth=_mm_lw(lw_mm if lw_mm is not None else w),
                linestyle=ls,
                zorder=zorder,
            )
        )
        self._emit_dxf(
            "circle",
            center=(float(center[0]), float(center[1])),
            radius=float(radius),
            layer=self._resolve_dxf_layer(kind, lw_mm),
        )

    def draw_arc(
        self,
        center: Sequence[float],
        radius: float,
        theta1_deg: float,
        theta2_deg: float,
        kind: str = "visible",
        color: str | None = None,
        lw_mm: float | None = None,
        zorder: int = 3,
    ):
        c, w, ls = _LINE_STYLES.get(kind, _LINE_STYLES["visible"])
        self.ax.add_patch(
            Arc(
                (center[0], center[1]),
                2.0 * radius,
                2.0 * radius,
                angle=0.0,
                theta1=theta1_deg,
                theta2=theta2_deg,
                edgecolor=color or c,
                linewidth=_mm_lw(lw_mm if lw_mm is not None else w),
                linestyle=ls,
                zorder=zorder,
            )
        )
        self._emit_dxf(
            "arc",
            center=(float(center[0]), float(center[1])),
            radius=float(radius),
            start_angle=float(theta1_deg),
            end_angle=float(theta2_deg),
            layer=self._resolve_dxf_layer(kind, lw_mm),
        )

    def draw_centerline(self, p1: Sequence[float], p2: Sequence[float], extend: float = 3.0):
        """绘制两头自动出头 extend mm 的中心点画线。"""
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        L = math.hypot(dx, dy)
        if L < 1e-6:
            return
        ux, uy = dx / L, dy / L
        self.draw_line(
            (p1[0] - ux * extend, p1[1] - uy * extend),
            (p2[0] + ux * extend, p2[1] + uy * extend),
            kind="center",
            zorder=2,
        )

    def draw_cross_centerlines(self, center: Sequence[float], radius: float, extend: float = 3.0):
        cx, cy = center[0], center[1]
        r = radius + extend
        self.draw_line((cx - r, cy), (cx + r, cy), kind="center", zorder=2)
        self.draw_line((cx, cy - r), (cx, cy + r), kind="center", zorder=2)

    def draw_hatch_loops(
        self,
        loops: Sequence[Sequence[Sequence[float]]],
        spacing: float = 2.5,
        angle_deg: float = 45.0,
        zorder: float = 2.0,
        lw_mm: float = 0.22,
    ):
        """支持带内孔岛屿的多环偶奇扫描线精确剖面填充（45°/135° 国标细实线）。"""
        norm_loops = [[(float(p[0]), float(p[1])) for p in lp] for lp in loops if len(lp) >= 3]
        if not norm_loops:
            return
        all_pts = [p for lp in norm_loops for p in lp]
        xs = [p[0] for p in all_pts]
        ys = [p[1] for p in all_pts]
        cx, cy = (min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5
        rad = math.radians(angle_deg)
        ux, uy = math.cos(rad), math.sin(rad)
        nx, ny = -uy, ux

        uv_loops = [
            [((px - cx) * ux + (py - cy) * uy, (px - cx) * nx + (py - cy) * ny) for px, py in lp]
            for lp in norm_loops
        ]
        v_min = min(p[1] for lp in uv_loops for p in lp)
        v_max = max(p[1] for lp in uv_loops for p in lp)
        k_start = math.floor(v_min / spacing) - 1
        k_end = math.ceil(v_max / spacing) + 1
        lw_pt = _mm_lw(lw_mm)

        for k in range(k_start, k_end + 1):
            v_line = k * spacing
            if v_line < v_min - 1e-6 or v_line > v_max + 1e-6:
                continue
            inter_u: list[float] = []
            for uv in uv_loops:
                n = len(uv)
                for i in range(n):
                    u1, v1 = uv[i]
                    u2, v2 = uv[(i + 1) % n]
                    if (v1 <= v_line < v2) or (v2 <= v_line < v1):
                        t = (v_line - v1) / (v2 - v1)
                        inter_u.append(u1 + t * (u2 - u1))
            inter_u.sort()
            for j in range(0, len(inter_u) - 1, 2):
                ua, ub = inter_u[j], inter_u[j + 1]
                if ub - ua < 0.08:
                    continue
                ax_p = cx + ua * ux + v_line * nx
                ay_p = cy + ua * uy + v_line * ny
                bx_p = cx + ub * ux + v_line * nx
                by_p = cy + ub * uy + v_line * ny
                self.ax.plot([ax_p, bx_p], [ay_p, by_p], color="black", linewidth=lw_pt, solid_capstyle="butt", zorder=zorder)
                self._emit_dxf("line", p1=(ax_p, ay_p), p2=(bx_p, by_p), layer=self._dxf_layer_override or "HATCH")

    def draw_hatch_polygon(
        self,
        points: Sequence[Sequence[float]],
        spacing: float = 2.5,
        angle_deg: float = 45.0,
        zorder: float = 2.0,
        lw_mm: float = 0.22,
    ):
        """在多边形内精确几何求交裁剪绘制 45° 国标细实线剖面线（杜绝 PDF 中残留未裁剪超长线）。"""
        self.draw_hatch_loops([points], spacing=spacing, angle_deg=angle_deg, zorder=zorder, lw_mm=lw_mm)

    def draw_thin_black_section(self, points: Sequence[Sequence[float]], zorder: float = 6.2):
        """按 GB/T 4457.5 绘制狭小剖面面积涂黑填充（如薄垫片、密封圈、薄壁板剖面）。"""
        pts = [(float(p[0]), float(p[1])) for p in points]
        if len(pts) < 3:
            return
        self.ax.add_patch(Polygon(pts, closed=True, facecolor="black", edgecolor="black", linewidth=_mm_lw(0.25), zorder=zorder))
        self._emit_dxf("solid_poly", points=pts, layer=self._dxf_layer_override or "HATCH")

    def draw_cross_hatch_polygon(
        self,
        points: Sequence[Sequence[float]],
        spacing: float = 0.85,
        zorder: float = 6.5,
        lw_mm: float = 0.18,
    ):
        """绘制 45°/-45° 交叉网格剖面线（用于毡圈、密封圈、木质/非金属件）。"""
        self.draw_hatch_polygon(points, spacing=spacing, angle_deg=45.0, zorder=zorder, lw_mm=lw_mm)
        self.draw_hatch_polygon(points, spacing=spacing, angle_deg=-45.0, zorder=zorder, lw_mm=lw_mm)

    def draw_wavy_break(
        self,
        points_or_p1: Sequence,
        p2: Sequence[float] | None = None,
        amplitude: float = 0.75,
        waves: int = 3,
        lw_mm: float = 0.25,
        zorder: float = 4.5,
    ):
        """绘制细实线局部剖波浪分界线：支持传入点列，或传入 (p1, p2) 自动生成波浪线。"""
        if p2 is not None:
            x1, y1 = float(points_or_p1[0]), float(points_or_p1[1])
            x2, y2 = float(p2[0]), float(p2[1])
            dx, dy = x2 - x1, y2 - y1
            L = math.hypot(dx, dy)
            if L < 1e-6:
                return
            nx, ny = -dy / L, dx / L
            steps = max(24, waves * 12)
            pts = []
            for i in range(steps + 1):
                t = i / steps
                off = amplitude * math.sin(t * waves * 2.0 * math.pi)
                pts.append((x1 + dx * t + nx * off, y1 + dy * t + ny * off))
        else:
            pts = [(float(p[0]), float(p[1])) for p in points_or_p1]
        if len(pts) >= 2:
            self.draw_polyline(pts, closed=False, kind="thin", lw_mm=lw_mm, zorder=zorder)

    def draw_double_fold_break(
        self,
        p1: Sequence[float],
        p2: Sequence[float],
        fold_w: float = 2.4,
        fold_h: float = 3.2,
        lw_mm: float = 0.25,
        zorder: float = 4.5,
    ):
        """绘制国标细实线双折线（GB/T 4457.4），用于较长直线边界的断开表示。"""
        x1, y1 = float(p1[0]), float(p1[1])
        x2, y2 = float(p2[0]), float(p2[1])
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy)
        if L < 1e-6:
            return
        ux, uy = dx / L, dy / L
        nx, ny = -uy, ux
        mid = 0.5 * L
        hw = min(fold_w * 0.5, L * 0.18)
        pts = [
            (x1, y1),
            (x1 + ux * (mid - hw), y1 + uy * (mid - hw)),
            (x1 + ux * (mid - hw * 0.35) + nx * (fold_h * 0.5), y1 + uy * (mid - hw * 0.35) + ny * (fold_h * 0.5)),
            (x1 + ux * (mid + hw * 0.35) - nx * (fold_h * 0.5), y1 + uy * (mid + hw * 0.35) - ny * (fold_h * 0.5)),
            (x1 + ux * (mid + hw), y1 + uy * (mid + hw)),
            (x2, y2),
        ]
        self.draw_polyline(pts, closed=False, kind="thin", lw_mm=lw_mm, zorder=zorder)

    def draw_depth_symbol(self, cx: float, y_base: float, h: float = 2.6, zorder: float = 9.0):
        """用纯矢量细实线绘制国标孔深符号（顶部短横线 + 居中垂线 + 底部开放 V 形箭头）。"""
        w_top = 2.1 * (h / 2.6)
        y_top = y_base + h
        self.draw_line((cx - w_top * 0.5, y_top), (cx + w_top * 0.5, y_top), kind="thin", lw_mm=0.25, zorder=zorder)
        self.draw_line((cx, y_top), (cx, y_base), kind="thin", lw_mm=0.25, zorder=zorder)
        ah = 0.95 * (h / 2.6)
        aw = 0.72 * (h / 2.6)
        self.draw_line((cx - aw, y_base + ah), (cx, y_base), kind="thin", lw_mm=0.25, zorder=zorder)
        self.draw_line((cx + aw, y_base + ah), (cx, y_base), kind="thin", lw_mm=0.25, zorder=zorder)

    def draw_counterbore_symbol(self, cx: float, y_base: float, h: float = 2.4, zorder: float = 9.0):
        """用纯矢量细实线绘制 GB/T 16675.2 柱形沉孔（锪平孔）符号 ⌴。"""
        hw = 1.25 * (h / 2.4)
        y_top = y_base + h * 0.78
        self.draw_polyline(
            [(cx - hw, y_top), (cx - hw, y_base), (cx + hw, y_base), (cx + hw, y_top)],
            closed=False,
            kind="thin",
            lw_mm=0.25,
            zorder=zorder,
        )

    def draw_countersink_symbol(self, cx: float, y_base: float, h: float = 2.4, zorder: float = 9.0):
        """用纯矢量细实线绘制 GB/T 16675.2 锥形沉孔（埋头孔）符号 ⌵（90° V 形）。"""
        hw = 1.15 * (h / 2.4)
        y_top = y_base + hw
        self.draw_polyline(
            [(cx - hw, y_top), (cx, y_base), (cx + hw, y_top)],
            closed=False,
            kind="thin",
            lw_mm=0.25,
            zorder=zorder,
        )

    def draw_arc_len_symbol(self, cx: float, y_base: float, h: float = 2.4, zorder: float = 9.0):
        """用纯矢量细实线绘制国标弧长上方 ⌢ 半圆弧符号。"""
        hw = 1.3 * (h / 2.4)
        self.draw_arc((cx, y_base + 0.1 * h), hw, 15.0, 165.0, kind="thin", lw_mm=0.25, zorder=zorder)

    def draw_taper_symbol(self, x_left: float, y_mid: float, apex_dir: str = "left", h: float = 2.4, zorder: float = 9.0) -> float:
        """按 GB/T 15754-2025 绘制精确 30° 锥度等腰三角形符号（▷/◁）与水平基线，返回占用宽度（mm）。"""
        length = h / (2.0 * math.tan(math.radians(15.0)))
        half_h = 0.5 * h
        if apex_dir == "left":
            pts = [(x_left, y_mid), (x_left + length, y_mid + half_h), (x_left + length, y_mid - half_h)]
        else:
            pts = [(x_left + length, y_mid), (x_left, y_mid + half_h), (x_left, y_mid - half_h)]
        self.draw_polyline(pts, closed=True, kind="thin", lw_mm=0.25, zorder=zorder)
        self.draw_line((x_left - 0.5, y_mid), (x_left + length + 0.6, y_mid), kind="thin", lw_mm=0.22, zorder=zorder)
        return length + 0.8

    def draw_slope_symbol(
        self,
        x_left: float,
        y_base: float,
        slope_dir: str = "right",
        h: float = 2.4,
        zorder: float = 9.0,
        invert_y: bool = False,
    ) -> float:
        """按 GB/T 4458.4-2003 绘制无垂直封闭边的 30° 开口斜度符号（∠），invert_y=True 时水平边在上方，返回占用宽度（mm）。"""
        w = h / math.tan(math.radians(30.0))
        if not invert_y:
            if slope_dir == "right":
                pts = [(x_left, y_base + h), (x_left + w, y_base), (x_left, y_base)]
            else:
                pts = [(x_left + w, y_base + h), (x_left, y_base), (x_left + w, y_base)]
        else:
            if slope_dir == "right":
                pts = [(x_left, y_base), (x_left + w, y_base + h), (x_left, y_base + h)]
            else:
                pts = [(x_left + w, y_base), (x_left, y_base + h), (x_left + w, y_base + h)]
        self.draw_polyline(pts, closed=False, kind="thin", lw_mm=0.25, zorder=zorder)
        return w + 0.6

    def draw_symmetry_mark(
        self,
        pt: Sequence[float],
        angle_deg: float = 0.0,
        length: float = 4.5,
        gap: float = 1.4,
        zorder: float = 6.0,
    ):
        """按 GB/T 4458.1-2002 在半视图对称中心线两端绘制双平行细实线对称符号（=）。"""
        px, py = float(pt[0]), float(pt[1])
        rad = math.radians(angle_deg)
        tx, ty = math.cos(rad), math.sin(rad)
        nx, ny = -ty, tx
        hl = 0.5 * length
        hg = 0.5 * gap
        for sgn in (-1.0, 1.0):
            cx, cy = px + sgn * hg * nx, py + sgn * hg * ny
            self.draw_line((cx - hl * tx, cy - hl * ty), (cx + hl * tx, cy + hl * ty), kind="thin", lw_mm=0.22, zorder=zorder)

    def draw_spline_symbol(
        self,
        x_left: float,
        y_base: float,
        h: float = 2.4,
        kind: str = "rectangular",
        zorder: float = 9.0,
    ) -> float:
        """按 GB/T 4459.3-2000 用纯矢量细实线绘制花键图形符号（默认矩形花键 ⎍），返回占用宽度（mm）。"""
        if kind != "rectangular":
            # 预留：其他齿形也保证不报错
            w = 1.75 * h
            self.draw_line((x_left, y_base), (x_left + w, y_base), kind="thin", lw_mm=0.25, zorder=zorder)
            return w + 0.6
        s_w = 0.45 * h
        t_w = 0.85 * h
        pts = [
            (x_left, y_base),
            (x_left + s_w, y_base),
            (x_left + s_w, y_base + h),
            (x_left + s_w + t_w, y_base + h),
            (x_left + s_w + t_w, y_base),
            (x_left + s_w + t_w + s_w, y_base),
        ]
        self.draw_polyline(pts, closed=False, kind="thin", lw_mm=0.25, zorder=zorder)
        return 1.75 * h + 0.6

    def add_spline_callout(
        self,
        target_pt: Sequence[float],
        elbow_pt: Sequence[float],
        spec: str,
        std_code: str = "GB/T 1144-2001",
        side: str = "auto",
        size_pt: float = 8.4,
        end_style: str = "arrow",
        kind: str = "rectangular",
    ) -> tuple[float, float, float, float]:
        """
        按 GB/T 4459.3-2000 绘制矩形花键引线代号标注：
        横线上方绘纯矢量矩形花键图形符号 + 规格代号（如 8×42×48×8，不含冗余 EQS），
        横线下方居中注写标准代号（如 GB/T 1144-2001）。
        """
        tx, ty = float(target_pt[0]), float(target_pt[1])
        ex, ey = float(elbow_pt[0]), float(elbow_pt[1])
        if side == "auto":
            side = "left" if ex < tx else "right"

        spec_clean = re.sub(r"\s*\bEQS\b", "", str(spec or "").strip(), flags=re.I).strip()
        std_str = str(std_code or "").strip()
        sym_h = max(2.1, size_pt * 0.27)
        sym_w = 1.75 * sym_h + 0.6
        sym_gap = 0.8
        w_top = sym_w + sym_gap + self._est_text_width_mm(spec_clean, size_pt)
        w_bot = self._est_text_width_mm(std_str, size_pt) if std_str else 0.0
        shelf_len = max(18.0, max(w_top, w_bot) + 4.4)
        sx = (ex - shelf_len) if side == "left" else ex
        x_end = ex if side == "left" else (ex + shelf_len)

        with self._dxf_layer("TEXT"):
            self.draw_line((tx, ty), (ex, ey), kind="thin", zorder=5)
            self.draw_line((sx, ey), (x_end, ey), kind="thin", zorder=5)
            if end_style == "arrow":
                self._draw_arrow((tx, ty), (tx - ex, ty - ey))
            else:
                r_dot = 0.55
                self.ax.add_patch(Circle((tx, ty), r_dot, facecolor="black", edgecolor="black", zorder=7))
                pts_dot = [(tx + r_dot * math.cos(2 * math.pi * i / 12), ty + r_dot * math.sin(2 * math.pi * i / 12)) for i in range(12)]
                self._emit_dxf("solid_poly", points=pts_dot, layer="TEXT")

            top_start_x = 0.5 * (sx + x_end) - 0.5 * w_top
            sw = self.draw_spline_symbol(top_start_x, ey + 0.95, h=sym_h, kind=kind, zorder=9)
            self._text(top_start_x + sw + sym_gap - 0.6, ey + 0.85, spec_clean, size_pt=size_pt, ha="left", va="bottom", zorder=9)
            if std_str:
                self._text(0.5 * (sx + x_end), ey - 0.85, std_str, size_pt=size_pt, ha="center", va="top", zorder=9)

        bbox = (min(tx, sx), ey - (4.5 if std_str else 0.5), max(tx, x_end), ey + 6.5)
        self._record_annotation("spline_callout", bbox=bbox, spec=spec_clean, std=std_str)
        return bbox

    def add_center_hole_callout(
        self,
        tip_pt: Sequence[float],
        spec: str = "B3.15/10",
        std_code: str = "GB/T 145-2020",
        count: int = 2,
        side: str = "right",
        leader_dx: float = 14.0,
        leader_dy: float = 7.0,
        ra_text: str | None = None,
        size_pt: float = 8.0,
    ) -> tuple[float, float, float, float]:
        """
        按 GB/T 4459.5 / GB/T 145-2020 绘制轴端中心孔简化引线标注（如 2×B3.15/10 // GB/T 145-2020）。
        - tip_pt: 轴端面中心点（60° 张口指示符号顶点指向该中心孔）。
        - side: 'right' 或 'left'，控制引线向右或向左折出。
        """
        tx, ty = float(tip_pt[0]), float(tip_pt[1])
        sgn = -1.0 if str(side).lower().strip() == "left" else 1.0
        # 在端面中心绘制指向中心孔的 60° 指示折线
        ang_half = math.radians(30.0)
        arm = 2.6
        p_top = (tx + sgn * arm * math.cos(ang_half), ty + arm * math.sin(ang_half))
        p_bot = (tx + sgn * arm * math.cos(ang_half), ty - arm * math.sin(ang_half))
        self.draw_polyline([p_top, (tx, ty), p_bot], closed=False, kind="thin", lw_mm=0.25, zorder=6)

        ex = tx + sgn * abs(float(leader_dx))
        ey = ty + float(leader_dy)
        top_str = f"{int(count)}×{spec}" if int(count) > 1 and not str(spec).startswith(f"{int(count)}×") else str(spec)
        bot_str = str(std_code or "").strip()
        w_top = self._est_text_width_mm(top_str, size_pt)
        w_bot = self._est_text_width_mm(bot_str, size_pt) if bot_str else 0.0
        shelf_len = max(18.0, max(w_top, w_bot) + 4.0)
        sx = (ex - shelf_len) if sgn < 0 else ex
        x_end = ex if sgn < 0 else (ex + shelf_len)

        with self._dxf_layer("TEXT"):
            self.draw_line((tx, ty), (ex, ey), kind="thin", zorder=5)
            self.draw_line((sx, ey), (x_end, ey), kind="thin", zorder=5)
            cx_txt = 0.5 * (sx + x_end)
            self._text(cx_txt, ey + 0.85, top_str, size_pt=size_pt, ha="center", va="bottom", zorder=9)
            if bot_str:
                self._text(cx_txt, ey - 0.85, bot_str, size_pt=size_pt, ha="center", va="top", zorder=9)
            if ra_text:
                ra_x = (sx - 10.0) if sgn < 0 else (x_end + 1.5)
                self.add_roughness((ra_x, ey), ra_text, angle_deg=0.0, scale=0.92, size_pt=7.6)

        bbox = (min(tx, sx), ey - (4.5 if bot_str else 0.5), max(tx, x_end), ey + 6.5)
        self._record_annotation("center_hole_callout", bbox=bbox, spec=top_str, std=bot_str)
        return bbox

    # ------------------------------------------------------------------
    # 3. DXF 底图载入（可裁剪视图、凸度还原、椭圆/填充与弧段裁剪）
    # ------------------------------------------------------------------
    def draw_dxf_underlay(
        self,
        dxf_path: str,
        target_origin: Sequence[float] = (0.0, 0.0),
        scale: float = 1.0,
        clip_box: Sequence[float] | None = None,
        layer_styles: dict[str, str] | None = None,
        source_origin: Sequence[float] | None = None,
    ) -> tuple[float, float, float, float]:
        """
        将 DXF 模型空间图元渲染到当前国标图幅上。
        完整支持 LINE、LWPOLYLINE（含 bulge 凸度圆弧）、CIRCLE、ARC（精确弧段裁剪）、ELLIPSE、SPLINE 与 HATCH。
        """
        doc = ezdxf.readfile(str(Path(dxf_path).resolve()))
        msp = doc.modelspace()

        def infer_kind(layer_name: str, ltype_name: str) -> str:
            if layer_styles and layer_name in layer_styles:
                return layer_styles[layer_name]
            key = (layer_name + " " + ltype_name).upper()
            if any(k in key for k in ("CENTER", "AXIS", "中心", "轴线")):
                return "center"
            if any(k in key for k in ("HIDDEN", "DASH", "虚线")):
                return "hidden"
            if any(k in key for k in ("HATCH", "DIM", "THIN", "细", "剖面")):
                return "thin"
            return "visible"

        if source_origin is not None:
            sx0, sy0 = source_origin[0], source_origin[1]
        elif clip_box is not None:
            sx0, sy0 = clip_box[0], clip_box[1]
        else:
            sx0, sy0 = 0.0, 0.0

        tx0, ty0 = target_origin[0], target_origin[1]

        def map_pt(x: float, y: float) -> tuple[float, float]:
            return (tx0 + (x - sx0) * scale, ty0 + (y - sy0) * scale)

        def in_clip(x: float, y: float) -> bool:
            if clip_box is None:
                return True
            return (clip_box[0] - 0.5) <= x <= (clip_box[2] + 0.5) and (clip_box[1] - 0.5) <= y <= (clip_box[3] + 0.5)

        def clip_seg(p1: tuple[float, float], p2: tuple[float, float]) -> tuple[tuple[float, float], tuple[float, float]] | None:
            if clip_box is None:
                return (p1, p2)
            expanded = (clip_box[0] - 0.5, clip_box[1] - 0.5, clip_box[2] + 0.5, clip_box[3] + 0.5)
            return clip_segment_to_rect(p1, p2, expanded, eps=-1e-6)

        out_xs, out_ys = [], []

        def record(px: float, py: float):
            out_xs.append(px)
            out_ys.append(py)

        def render_clipped_poly(pts: list[tuple[float, float]], closed: bool, kind: str):
            if len(pts) < 2:
                return
            if clip_box is None or all(in_clip(p[0], p[1]) for p in pts):
                mapped = [map_pt(p[0], p[1]) for p in pts]
                self.draw_polyline(mapped, closed=closed, kind=kind)
                for mp in mapped:
                    record(*mp)
                return
            n = len(pts)
            cnt = n if closed else n - 1
            for i in range(cnt):
                seg = clip_seg(pts[i], pts[(i + 1) % n])
                if seg is not None:
                    mp1, mp2 = map_pt(*seg[0]), map_pt(*seg[1])
                    self.draw_line(mp1, mp2, kind=kind)
                    record(*mp1)
                    record(*mp2)

        for ent in iter_flat_entities(msp):
            etype = ent.dxftype()

            layer = getattr(ent.dxf, "layer", "0")
            ltype = getattr(ent.dxf, "linetype", "")
            kind = infer_kind(layer, ltype)

            if etype == "LINE":
                x1, y1 = float(ent.dxf.start.x), float(ent.dxf.start.y)
                x2, y2 = float(ent.dxf.end.x), float(ent.dxf.end.y)
                seg = clip_seg((x1, y1), (x2, y2))
                if seg is not None:
                    p1, p2 = map_pt(*seg[0]), map_pt(*seg[1])
                    self.draw_line(p1, p2, kind=kind)
                    record(*p1)
                    record(*p2)

            elif etype in ("LWPOLYLINE", "POLYLINE"):
                has_bulge = False
                try:
                    if etype == "LWPOLYLINE":
                        raw_pts = list(ent.get_points("xyb"))
                        has_bulge = any(abs(float(p[2])) > 1e-6 for p in raw_pts)
                        if has_bulge:
                            from ezdxf.path import make_path
                            pts = [(float(v.x), float(v.y)) for v in make_path(ent).flattening(0.06)]
                        else:
                            pts = [(float(p[0]), float(p[1])) for p in raw_pts]
                    else:
                        pts = [(float(p.x), float(p.y)) for p in ent.points()]
                except Exception:
                    pts = []
                closed = bool(getattr(ent, "closed", False) or getattr(ent, "is_closed", False)) and not has_bulge
                render_clipped_poly(pts, closed=closed, kind=kind)

            elif etype == "CIRCLE":
                cx, cy, r = float(ent.dxf.center.x), float(ent.dxf.center.y), float(ent.dxf.radius)
                if clip_box is None or (in_clip(cx - r, cy - r) and in_clip(cx + r, cy + r)):
                    mc = map_pt(cx, cy)
                    mr = r * scale
                    self.draw_circle(mc, mr, kind=kind)
                    record(mc[0] - mr, mc[1] - mr)
                    record(mc[0] + mr, mc[1] + mr)
                else:
                    pts = [(cx + r * math.cos(2 * math.pi * i / 72.0), cy + r * math.sin(2 * math.pi * i / 72.0)) for i in range(72)]
                    render_clipped_poly(pts, closed=True, kind=kind)

            elif etype == "ARC":
                cx, cy, r = float(ent.dxf.center.x), float(ent.dxf.center.y), float(ent.dxf.radius)
                a0, a1 = float(ent.dxf.start_angle), float(ent.dxf.end_angle)
                span = (a1 - a0) % 360.0
                if span < 1e-4:
                    span = 360.0
                steps = max(12, int(math.ceil(span / 5.0)))
                arc_pts = [
                    (cx + r * math.cos(math.radians(a0 + span * k / steps)), cy + r * math.sin(math.radians(a0 + span * k / steps)))
                    for k in range(steps + 1)
                ]
                if clip_box is None or all(in_clip(p[0], p[1]) for p in arc_pts):
                    mc = map_pt(cx, cy)
                    mr = r * scale
                    self.draw_arc(mc, mr, a0, a1, kind=kind)
                    for px, py in arc_pts:
                        record(*map_pt(px, py))
                else:
                    render_clipped_poly(arc_pts, closed=False, kind=kind)

            elif etype == "ELLIPSE":
                try:
                    from ezdxf.path import make_path
                    pts = [(float(v.x), float(v.y)) for v in make_path(ent).flattening(0.06)]
                except Exception:
                    pts = []
                render_clipped_poly(pts, closed=False, kind=kind)

            elif etype == "SPLINE":
                try:
                    pts = [(float(p.x), float(p.y)) for p in ent.flattening(0.25)]
                except Exception:
                    pts = []
                render_clipped_poly(pts, closed=False, kind=kind)

            elif etype == "HATCH":
                try:
                    from ezdxf.path import from_hatch
                    loops = []
                    for hp in from_hatch(ent):
                        lp = [(float(v.x), float(v.y)) for v in hp.flattening(0.15)]
                        if len(lp) >= 3:
                            loops.append(lp)
                except Exception:
                    loops = []
                if loops:
                    valid_loops = [
                        [map_pt(px, py) for px, py in lp]
                        for lp in loops
                        if clip_box is None or any(in_clip(px, py) for px, py in lp)
                    ]
                    if valid_loops:
                        if int(getattr(ent.dxf, "solid_fill", 0)) == 1:
                            for lp in valid_loops:
                                self.draw_thin_black_section(lp, zorder=2.5)
                        else:
                            pat_ang = float(getattr(ent.dxf, "pattern_angle", 45.0)) or 45.0
                            self.draw_hatch_loops(valid_loops, spacing=2.5 * max(0.6, scale), angle_deg=pat_ang, zorder=2.0)
                        for lp in valid_loops:
                            for px, py in lp:
                                record(px, py)

        if not out_xs:
            return (tx0, ty0, tx0, ty0)
        return (min(out_xs), min(out_ys), max(out_xs), max(out_ys))

    # ------------------------------------------------------------------
    # 4. 国标标注：尺寸、公差、粗糙度、矢量形位公差、基准、剖切与技术要求
    # ------------------------------------------------------------------
    def _draw_arrow(self, tip: Sequence[float], direction: Sequence[float], length: float = 3.2, half_w: float = 0.55):
        """绘制标准国标实心窄箭头（长度约 3.2mm，锥度约 1:3）。"""
        dx, dy = direction[0], direction[1]
        norm = math.hypot(dx, dy)
        if norm < 1e-9:
            return
        ux, uy = dx / norm, dy / norm
        nx, ny = -uy, ux
        base_x = tip[0] - ux * length
        base_y = tip[1] - uy * length
        pts = [
            (float(tip[0]), float(tip[1])),
            (float(base_x + nx * half_w), float(base_y + ny * half_w)),
            (float(base_x - nx * half_w), float(base_y - ny * half_w)),
        ]
        tri = Polygon(pts, closed=True, facecolor="black", edgecolor="black", linewidth=0.2, zorder=7)
        self.ax.add_patch(tri)
        self._emit_dxf("solid_poly", points=pts, layer=self._dxf_layer_override or "DIM")

    def _est_text_width_mm(self, text: str, size_pt: float) -> float:
        """粗略估算仿宋字符串渲染宽度（毫米），用于框格与横线自适应。"""
        w = 0.0
        unit = size_pt * 0.3528
        for ch in text:
            if ch in ("⌴", "⌵", "↓", "↧", "⌢", "▷", "◁"):
                w += max(2.4, unit * 0.95)
            elif ch in ("Φ", "φ", "×"):
                w += unit * 0.80
            elif ord(ch) > 127 and ch not in ("Ⅰ", "Ⅱ", "Ⅲ", "Ⅳ", "Ⅴ", "Ⅵ"):
                w += unit * 0.98
            elif ch in (".", "-", "+", "1", " ", "(", ")", "Ⅰ"):
                w += unit * 0.42
            else:
                w += unit * 0.58
        return w

    @staticmethod
    def _has_iso_tol_zone(label: str) -> bool:
        """判断尺寸文本末尾是否包含 ISO 标准公差带代号（如 Φ42H7、12JS9），排除 R57/SR14/C1.5 等前缀。"""
        return bool(
            re.search(
                r"\d\s*(?:JS|js|ZA|ZB|ZC|CD|EF|FG|za|zb|zc|cd|ef|fg|[A-HJ-NP-Za-hj-np-z])\d{1,2}(?![A-Za-z0-9])",
                str(label or ""),
            )
        )

    def _compute_tol_x_offsets(self, up_str: str, lo_str: str, tol_pt: float) -> tuple[float, float, float]:
        """
        按 GB/T 4458.5-2003 第 4.3 条计算上下偏差水平偏移量与总宽度：
        - 若一方为 '0' 而另一方带 '+'/'-' 符号，则 '0' 自动右移符号宽度，实现与另一偏差个位数垂直对齐；
        - 若双方均含小数点且带符号差异，按小数点/个位数对齐。
        返回 (dx_up, dx_lo, w_tol)。
        """
        sign_w = self._est_text_width_mm("+", tol_pt)
        has_s_up = up_str.startswith(("+", "-"))
        has_s_lo = lo_str.startswith(("+", "-"))
        dx_up = 0.0
        dx_lo = 0.0
        if up_str == "0" and has_s_lo:
            dx_up = sign_w
        elif lo_str == "0" and has_s_up:
            dx_lo = sign_w
        elif not has_s_up and has_s_lo:
            dx_up = sign_w
        elif not has_s_lo and has_s_up:
            dx_lo = sign_w
        w_tol = max(dx_up + self._est_text_width_mm(up_str, tol_pt), dx_lo + self._est_text_width_mm(lo_str, tol_pt))
        return dx_up, dx_lo, w_tol

    def _measure_tol_block(
        self,
        main_str: str,
        tol_upper: str | None,
        tol_lower: str | None,
        size_pt: float,
        tol_parens: bool | None = None,
        gap_main: float = 0.55,
        gap_par: float = 0.25,
        paren_ratio: float = 1.32,
        main_width: float | None = None,
        envelope: bool = False,
    ) -> dict:
        """统一计算带极限偏差（及可选圆括号/包容要求 Ⓔ）尺寸块的各部分宽度与偏移量。"""
        base_main, main_mods = self._split_gdt_modifier(main_str)
        if envelope and "E" not in main_mods:
            main_mods.append("E")
        up_str = tol_upper if (tol_upper is not None and tol_upper != "") else "0"
        lo_str = tol_lower if (tol_lower is not None and tol_lower != "") else "0"
        use_parens = tol_parens if tol_parens is not None else self._has_iso_tol_zone(base_main)
        tol_pt = size_pt * 0.68
        paren_pt = size_pt * paren_ratio
        w_main = float(main_width) if main_width is not None else self._est_text_width_mm(base_main, size_pt)
        dx_up, dx_lo, w_tol = self._compute_tol_x_offsets(up_str, lo_str, tol_pt)
        w_par = self._est_text_width_mm("(", paren_pt) if use_parens else 0.0
        eff_gap_par = gap_par if use_parens else 0.0
        mod_r = min(1.55, size_pt * 0.175)
        mod_w = (len(main_mods) * (mod_r * 2.0 + 0.6) + 0.6) if main_mods else 0.0
        tol_block_w = gap_main + (w_par + eff_gap_par if use_parens else 0.0) + w_tol + (eff_gap_par + w_par if use_parens else 0.0)
        return {
            "base_main": base_main,
            "main_mods": main_mods,
            "mod_r": mod_r,
            "mod_w": mod_w,
            "up_str": up_str,
            "lo_str": lo_str,
            "use_parens": use_parens,
            "tol_pt": tol_pt,
            "paren_pt": paren_pt,
            "w_main": w_main,
            "dx_up": dx_up,
            "dx_lo": dx_lo,
            "w_tol": w_tol,
            "w_par": w_par,
            "gap_main": gap_main,
            "gap_par": eff_gap_par,
            "tol_block_w": tol_block_w,
            "total_w": w_main + tol_block_w + mod_w,
        }

    def _render_tol_block(
        self,
        base_x: float,
        base_y: float,
        main_str: str,
        spec: dict,
        *,
        rotation: float = 0.0,
        size_pt: float = 9.0,
        draw_bg: bool = True,
        pad_x: float = 0.7,
        pad_y: float = 0.45,
        render_main: bool = True,
        align: str = "center",
        up_shift_ratio: float = 0.25,
        par_mid_ratio: float = 0.21,
    ) -> None:
        """在任意方向基线上绘制白底遮罩及主尺寸 + 圆括号 + 上下极限偏差块（含矢量 Ⓔ 修正符）。"""
        total_w = spec["total_w"]
        rad_along = math.radians(rotation)
        rad_perp = math.radians(rotation + 90.0)
        ax_u, ay_u = math.cos(rad_along), math.sin(rad_along)
        tx_u, ty_u = math.cos(rad_perp), math.sin(rad_perp)

        x_start = -total_w * 0.5 if align == "center" else 0.0
        x_end = total_w * 0.5 if align == "center" else total_w
        if draw_bg:
            bg_h = size_pt * 0.50 + 0.8
            corners_local = [
                (x_start - pad_x, -pad_y),
                (x_end + pad_x, -pad_y),
                (x_end + pad_x, bg_h + pad_y),
                (x_start - pad_x, bg_h + pad_y),
            ]
            bg_pts = [(base_x + lx * ax_u + ly * tx_u, base_y + lx * ay_u + ly * ty_u) for lx, ly in corners_local]
            self.ax.add_patch(Polygon(bg_pts, closed=True, facecolor="white", edgecolor="none", zorder=8))

        def place(lx: float, ly: float, s: str, pt: float, va: str = "bottom"):
            px = base_x + lx * ax_u + ly * tx_u
            py = base_y + lx * ay_u + ly * ty_u
            self._text(px, py, s, size_pt=pt, ha="left", va=va, rotation=rotation, zorder=9)

        disp_main = spec.get("base_main", main_str)
        cur = x_start
        if render_main:
            place(cur, 0.0, disp_main, size_pt)
        cur += spec["w_main"] + spec["gap_main"]
        par_mid = size_pt * par_mid_ratio
        if spec["use_parens"]:
            place(cur, par_mid, "(", spec["paren_pt"], va="center")
            cur += spec["w_par"] + spec["gap_par"]
        place(cur + spec["dx_up"], size_pt * up_shift_ratio, spec["up_str"], spec["tol_pt"])
        place(cur + spec["dx_lo"], 0.0, spec["lo_str"], spec["tol_pt"])
        cur += spec["w_tol"]
        if spec["use_parens"]:
            place(cur + spec["gap_par"], par_mid, ")", spec["paren_pt"], va="center")
            cur += spec["gap_par"] + spec["w_par"]
        main_mods = spec.get("main_mods") or []
        if main_mods:
            mod_r = float(spec.get("mod_r", 1.45))
            cur += 0.8 + mod_r
            ly_mod = size_pt * 0.21
            for m_ch in main_mods:
                mx_p = base_x + cur * ax_u + ly_mod * tx_u
                my_p = base_y + cur * ay_u + ly_mod * ty_u
                self._draw_circled_modifier(mx_p, my_p, m_ch, radius=mod_r, rotation=rotation)
                cur += mod_r * 2.0 + 0.6

    def _draw_shelf_dim_text(
        self,
        p_start: Sequence[float],
        shelf_dir: float,
        val_str: str,
        size_pt: float,
        tol_upper: str | None = None,
        tol_lower: str | None = None,
        tol_parens: bool | None = None,
        shelf_len: float | None = None,
    ) -> None:
        """绘制直径/半径水平引出横线及其上方的公差或居中文本。"""
        has_tol = (tol_upper is not None and tol_upper != "") or (tol_lower is not None and tol_lower != "")
        spec = (
            self._measure_tol_block(val_str, tol_upper, tol_lower, size_pt, tol_parens=tol_parens)
            if has_tol
            else None
        )
        text_w = spec["total_w"] if spec else self._est_text_width_mm(val_str, size_pt)
        eff_shelf = max(float(shelf_len or 0.0), text_w + 3.5, 10.0)
        p_shelf = (p_start[0] + shelf_dir * eff_shelf, p_start[1])
        self.draw_line(p_start, p_shelf, kind="thin", zorder=5)
        mx = 0.5 * (p_start[0] + p_shelf[0])
        if spec:
            self._render_tol_block(mx, p_start[1] + 0.9, val_str, spec, size_pt=size_pt)
        else:
            self._text(mx, p_start[1] + 1.8, val_str, size_pt=size_pt, ha="center", va="center", zorder=9, clear_bg=True)

    def _draw_leader_legs(
        self,
        targets: Sequence[Sequence[float]],
        elbow_pt: Sequence[float],
        end_style: str = "arrow",
    ) -> None:
        """绘制从多个目标点到共用拐点的引出斜线与末端箭头或涂黑圆点。"""
        ex, ey = float(elbow_pt[0]), float(elbow_pt[1])
        for pt in targets:
            tx_p, ty_p = float(pt[0]), float(pt[1])
            self.draw_line((tx_p, ty_p), (ex, ey), kind="thin", zorder=5)
            if end_style == "arrow":
                self._draw_arrow((tx_p, ty_p), (tx_p - ex, ty_p - ey))
            else:
                r_dot = 0.55
                self.ax.add_patch(Circle((tx_p, ty_p), r_dot, facecolor="black", edgecolor="black", zorder=7))
                pts_dot = [(tx_p + r_dot * math.cos(2 * math.pi * i / 12), ty_p + r_dot * math.sin(2 * math.pi * i / 12)) for i in range(12)]
                self._emit_dxf("solid_poly", points=pts_dot, layer="DIM")

    def _tokenize_mixed_text(self, text: str) -> list[tuple[str, str]]:
        """将包含 ⌴/⌵/↓/↧/⌢ 的标注字符串拆分为纯文本与矢量符号序列，避免仿宋缺字方框。"""
        sym_map = {"⌴": "counterbore", "⌵": "countersink", "↓": "depth", "↧": "depth", "⌢": "arc_len"}
        tokens: list[tuple[str, str]] = []
        buf = ""
        for ch in text:
            if ch in sym_map:
                if buf:
                    tokens.append(("text", buf))
                    buf = ""
                tokens.append(("sym", sym_map[ch]))
            else:
                buf += ch
        if buf:
            tokens.append(("text", buf))
        return tokens

    def _measure_mixed_tokens(self, text: str, size_pt: float) -> float:
        sym_w = max(2.2, size_pt * 0.28)
        gap = 0.45
        tokens = self._tokenize_mixed_text(text)
        total = 0.0
        for idx, (kind, val) in enumerate(tokens):
            if idx > 0:
                total += gap
            total += self._est_text_width_mm(val, size_pt) if kind == "text" else sym_w
        return total

    def _render_mixed_tokens(
        self,
        cx: float,
        y_base: float,
        text: str,
        size_pt: float = 8.6,
        ha: str = "center",
        zorder: float = 9.0,
    ) -> float:
        """在同一水平基线上混合渲染仿宋文字与矢量国标符号（⌴/⌵/↓/⌢），返回总宽（mm）。"""
        tokens = self._tokenize_mixed_text(text)
        if not any(k == "sym" for k, _ in tokens):
            self._text(cx, y_base, text, size_pt=size_pt, ha=ha, va="bottom", zorder=zorder)
            return self._est_text_width_mm(text, size_pt)

        sym_w = max(2.2, size_pt * 0.28)
        sym_h = max(2.1, size_pt * 0.27)
        gap = 0.45
        total_w = self._measure_mixed_tokens(text, size_pt)
        if ha == "center":
            cur_x = cx - total_w * 0.5
        elif ha == "right":
            cur_x = cx - total_w
        else:
            cur_x = cx

        for idx, (kind, val) in enumerate(tokens):
            if idx > 0:
                cur_x += gap
            if kind == "text":
                self._text(cur_x, y_base, val, size_pt=size_pt, ha="left", va="bottom", zorder=zorder)
                cur_x += self._est_text_width_mm(val, size_pt)
            else:
                sx = cur_x + sym_w * 0.5
                if val == "counterbore":
                    self.draw_counterbore_symbol(sx, y_base + 0.15, h=sym_h, zorder=zorder)
                elif val == "countersink":
                    self.draw_countersink_symbol(sx, y_base + 0.15, h=sym_h, zorder=zorder)
                elif val == "depth":
                    self.draw_depth_symbol(sx, y_base + 0.12, h=sym_h, zorder=zorder)
                elif val == "arc_len":
                    self.draw_arc_len_symbol(sx, y_base + 0.15, h=sym_h, zorder=zorder)
                cur_x += sym_w
        return total_w

    def add_linear_dim(
        self,
        p1: Sequence[float],
        p2: Sequence[float],
        offset: float,
        text: str | None = None,
        orientation: str = "auto",
        tol_upper: str | None = None,
        tol_lower: str | None = None,
        tol_parens: bool | None = None,
        prefix: str = "",
        suffix: str = "",
        text_shift: Sequence[float] = (0.0, 0.0),
        size_pt: float = 9.0,
        boxed: bool = False,
        narrow_text_side: str = "auto",
        view_scale: float | None = None,
        datum_letter: str | None = None,
        datum_side: str = "end",
        single_arrow_side: str | None = None,
        envelope: bool = False,
    ):
        """
        添加国标线性尺寸标注（支持水平/竖直/对齐，及上下偏差个位数对齐、比例反算、理论正确尺寸方框与极窄尺寸自动外引）。
        符合 GB/T 4458.4-2003 与 GB/T 4458.5-2003。
        """
        x1, y1 = float(p1[0]), float(p1[1])
        x2, y2 = float(p2[0]), float(p2[1])
        eff_scale = float(view_scale if view_scale is not None else self.view_scale)
        if eff_scale <= 0:
            eff_scale = 1.0

        if orientation == "auto":
            if abs(y2 - y1) >= abs(x2 - x1) * 2.5 and abs(x2 - x1) < 1e-4:
                orientation = "vertical"
            elif abs(x2 - x1) >= abs(y2 - y1) * 2.5 and abs(y2 - y1) < 1e-4:
                orientation = "horizontal"
            else:
                orientation = "horizontal" if abs(x2 - x1) >= abs(y2 - y1) else "vertical"

        if orientation == "horizontal":
            ref_y = y1 if abs(y1 - y2) < 1e-6 else (max(y1, y2) if offset >= 0 else min(y1, y2))
            dim_y = ref_y + offset
            d1, d2 = (x1, dim_y), (x2, dim_y)
            val = abs(x2 - x1) / eff_scale
            ux, uy = (1.0, 0.0) if x2 >= x1 else (-1.0, 0.0)
            rot = 0.0
        elif orientation == "vertical":
            ref_x = x1 if abs(x1 - x2) < 1e-6 else (max(x1, x2) if offset >= 0 else min(x1, x2))
            dim_x = ref_x + offset
            d1, d2 = (dim_x, y1), (dim_x, y2)
            val = abs(y2 - y1) / eff_scale
            ux, uy = (0.0, 1.0) if y2 >= y1 else (0.0, -1.0)
            rot = 90.0
        else:
            dx, dy = x2 - x1, y2 - y1
            paper_val = math.hypot(dx, dy)
            if paper_val < 1e-6:
                return
            val = paper_val / eff_scale
            ux, uy = dx / paper_val, dy / paper_val
            nx, ny = -uy, ux
            d1 = (x1 + nx * offset, y1 + ny * offset)
            d2 = (x2 + nx * offset, y2 + ny * offset)
            rot = math.degrees(math.atan2(dy, dx))
            if rot > 90.0:
                rot -= 180.0
            elif rot <= -90.0:
                rot += 180.0

        # 尺寸界线：留 0.8mm 间隙，超出尺寸线 2.5mm
        gap = 0.8
        ext_over = 2.5
        label = text if text is not None else f"{val:.2f}".rstrip("0").rstrip(".")
        full_label = f"{prefix}{label}{suffix}"
        if envelope and "Ⓔ" not in full_label:
            full_label = f"{full_label}Ⓔ"
        has_tol = (tol_upper is not None and tol_upper != "") or (tol_lower is not None and tol_lower != "")
        rad_along = math.radians(rot)
        rad_t = math.radians(rot + 90.0)
        ax_u, ay_u = math.cos(rad_along), math.sin(rad_along)
        tx_u, ty_u = math.cos(rad_t), math.sin(rad_t)

        if has_tol:
            tol_spec = self._measure_tol_block(
                full_label,
                tol_upper,
                tol_lower,
                size_pt,
                tol_parens=tol_parens,
                gap_main=0.85,
                gap_par=0.35,
                envelope=envelope,
            )
            est_total_w = tol_spec["total_w"]
        else:
            tol_spec = None
            est_total_w = self._measure_text_with_circled_mods(full_label, size_pt)

        # 生成原生 DXF DIMENSION 实体（同时保留自定义视觉修饰）
        dxf_override = ""
        if tol_spec:
            par_l, par_r = ("(", ")") if tol_spec["use_parens"] else ("", "")
            dxf_override = f"{full_label} {par_l}{tol_spec['up_str']}/{tol_spec['lo_str']}{par_r}"
        elif text is not None or prefix or suffix:
            dxf_override = full_label
        self._emit_dxf(
            "dim_linear",
            p1=(x1, y1),
            p2=(x2, y2),
            dim_pt=(0.5 * (d1[0] + d2[0]), 0.5 * (d1[1] + d2[1])),
            orientation=orientation,
            angle=rot if orientation == "aligned" else (0.0 if orientation == "horizontal" else 90.0),
            text_override=dxf_override if dxf_override else ("" if abs(eff_scale - 1.0) < 1e-6 else full_label),
            layer="DIM",
        )

        # 抑制低级线段重复写入 DXF（因已生成真实 DXF DIMENSION 实体）
        sa_side = (single_arrow_side or "").lower().strip()
        if sa_side not in ("start", "end"):
            sa_side = ""

        with self._suppress_dxf():
            ext_pairs = []
            if sa_side != "end":
                ext_pairs.append(((x1, y1), d1))
            if sa_side != "start":
                ext_pairs.append(((x2, y2), d2))
            for src, dst in ext_pairs:
                vx, vy = dst[0] - src[0], dst[1] - src[1]
                L = math.hypot(vx, vy)
                if L > 1e-4:
                    ex, ey = vx / L, vy / L
                    s_pt = (src[0] + ex * gap, src[1] + ey * gap) if L > gap + 0.5 else src
                    e_pt = (dst[0] + ex * ext_over, dst[1] + ey * ext_over)
                    self.draw_line(s_pt, e_pt, kind="thin", zorder=4)

            span = math.hypot(d2[0] - d1[0], d2[1] - d1[1])
            shift_along = float(text_shift[0]) * ux + float(text_shift[1]) * uy
            mx = (d1[0] + d2[0]) * 0.5 + float(text_shift[0])
            my = (d1[1] + d2[1]) * 0.5 + float(text_shift[1])
            arrow_len = 3.2
            explicit_outside = (
                abs(shift_along) > 0.5 * max(0.0, span - est_total_w) + 1.2
                or narrow_text_side in ("left", "right")
            )

            if sa_side == "start":
                s_min = min(0.0, (mx - d1[0]) * ux + (my - d1[1]) * uy - 0.5 * est_total_w - 1.0)
                s_max = max(span + 4.0, (mx - d1[0]) * ux + (my - d1[1]) * uy + 0.5 * est_total_w + 1.0)
                self.draw_line((d1[0] + ux * s_min, d1[1] + uy * s_min), (d1[0] + ux * s_max, d1[1] + uy * s_max), kind="thin", zorder=5)
                self._draw_arrow(d1, (-ux, -uy))
            elif sa_side == "end":
                s_min = min(-4.0, (mx - d1[0]) * ux + (my - d1[1]) * uy - 0.5 * est_total_w - 1.0)
                s_max = max(span, (mx - d1[0]) * ux + (my - d1[1]) * uy + 0.5 * est_total_w + 1.0)
                self.draw_line((d1[0] + ux * s_min, d1[1] + uy * s_min), (d1[0] + ux * s_max, d1[1] + uy * s_max), kind="thin", zorder=5)
                self._draw_arrow(d2, (ux, uy))
            elif (not explicit_outside) and span >= max(7.5, est_total_w + 2.0 * arrow_len + 0.8):
                # 态 1：宽跨距内标（内向箭头 + 文字居中）
                self.draw_line(d1, d2, kind="thin", zorder=5)
                self._draw_arrow(d1, (-ux, -uy))
                self._draw_arrow(d2, (ux, uy))
            elif (
                (not explicit_outside)
                and narrow_text_side != "outside"
                and span >= est_total_w + 1.3
            ):
                # 态 2：中窄跨距（文字放在界线内，箭头外置向内指）
                tail = 4.5
                p_tail_a = (d1[0] - ux * tail, d1[1] - uy * tail)
                p_tail_b = (d2[0] + ux * tail, d2[1] + uy * tail)
                self.draw_line(p_tail_a, p_tail_b, kind="thin", zorder=5)
                self._draw_arrow(d1, (ux, uy))
                self._draw_arrow(d2, (-ux, -uy))
            else:
                # 态 3：极窄跨距或显式外移（箭头外置/内向 + 自动延伸尺寸线承托文字）
                if explicit_outside and span >= max(9.0, 2.0 * arrow_len + 2.6):
                    self._draw_arrow(d1, (-ux, -uy))
                    self._draw_arrow(d2, (ux, uy))
                    base_s0, base_s1 = 0.0, span
                else:
                    self._draw_arrow(d1, (ux, uy))
                    self._draw_arrow(d2, (-ux, -uy))
                    base_s0, base_s1 = -4.2, span + 4.2

                if abs(shift_along) < 1e-5 and narrow_text_side != "center":
                    side_sgn = -1.0 if narrow_text_side == "left" else 1.0
                    # 在 rotated=90° 竖排时，ax_u 恒为 (0, 1) 与 ux 同向（y2>=y1）或反向（y2<y1）
                    step_d = arrow_len + 1.4 + 0.5 * est_total_w
                    if side_sgn > 0:
                        base_pt = d2 if (ux * ax_u + uy * ay_u) >= 0 else d1
                        mx = base_pt[0] + ax_u * step_d + float(text_shift[0])
                        my = base_pt[1] + ay_u * step_d + float(text_shift[1])
                    else:
                        base_pt = d1 if (ux * ax_u + uy * ay_u) >= 0 else d2
                        mx = base_pt[0] - ax_u * step_d + float(text_shift[0])
                        my = base_pt[1] - ay_u * step_d + float(text_shift[1])

                proj_c = (mx - d1[0]) * ux + (my - d1[1]) * uy
                s_min = min(base_s0, proj_c - 0.5 * est_total_w - 1.0)
                s_max = max(base_s1, proj_c + 0.5 * est_total_w + 1.0)
                self.draw_line(
                    (d1[0] + ux * s_min, d1[1] + uy * s_min),
                    (d1[0] + ux * s_max, d1[1] + uy * s_max),
                    kind="thin",
                    zorder=5,
                )

            if tol_spec:
                self._render_tol_block(
                    mx + 1.1 * tx_u,
                    my + 1.1 * ty_u,
                    full_label,
                    tol_spec,
                    rotation=rot,
                    size_pt=size_pt,
                    pad_x=0.8,
                    pad_y=0.5,
                    up_shift_ratio=0.29,
                    par_mid_ratio=0.23,
                )
            else:
                lift = 2.0 if boxed else 1.6
                if any(ch in full_label for ch in ("Ⓜ", "Ⓛ", "Ⓔ", "Ⓟ", "Ⓡ")) and not boxed:
                    self._render_text_with_circled_mods(
                        mx + lift * tx_u,
                        my + lift * ty_u,
                        full_label,
                        size_pt=size_pt,
                        ha="center",
                        va="center",
                        rotation=rot,
                        zorder=9.0,
                        clear_bg=True,
                    )
                else:
                    self._draw_boxed_text(mx + lift * tx_u, my + lift * ty_u, full_label, size_pt=size_pt, rotation=rot, boxed=boxed)

        # 可选在尺寸界线上平贴基准三角形（GB/T 1182-2018）
        if datum_letter:
            anchor_pt = d1 if datum_side == "start" else d2
            if orientation == "horizontal":
                is_left = (d1[0] <= d2[0]) if datum_side == "start" else (d2[0] < d1[0])
                d_dir = "left" if is_left else "right"
                if is_left:
                    self.draw_line(anchor_pt, (anchor_pt[0] - 2.6, anchor_pt[1]), kind="thin", zorder=4)
                else:
                    self.draw_line(anchor_pt, (anchor_pt[0] + 2.6, anchor_pt[1]), kind="thin", zorder=4)
            else:
                is_bot = (d1[1] <= d2[1]) if datum_side == "start" else (d2[1] < d1[1])
                d_dir = "down" if is_bot else "up"
            self.add_datum_symbol(anchor_pt, datum_letter, direction=d_dir, stem_len=5.0, base_flush=True)

    def _draw_boxed_text(
        self,
        tx: float,
        ty: float,
        label: str,
        size_pt: float = 9.0,
        rotation: float = 0.0,
        boxed: bool = True,
    ):
        """绘制普通或带 GB/T 1182-2018 理论正确尺寸细实线白底矩形框的居中文字。"""
        if boxed:
            est_w = self._est_text_width_mm(label, size_pt)
            bw = est_w + 2.2
            bh = size_pt * 0.42 + 1.4
            rad_along = math.radians(rotation)
            rad_t = math.radians(rotation + 90.0)
            ax_u, ay_u = math.cos(rad_along), math.sin(rad_along)
            tx_u, ty_u = math.cos(rad_t), math.sin(rad_t)
            box_local = [
                (-bw * 0.5, -bh * 0.5),
                (bw * 0.5, -bh * 0.5),
                (bw * 0.5, bh * 0.5),
                (-bw * 0.5, bh * 0.5),
            ]
            box_pts = [(tx + lx * ax_u + ly * tx_u, ty + lx * ay_u + ly * ty_u) for lx, ly in box_local]
            self.draw_polyline(box_pts, closed=True, kind="thin", lw_mm=0.25, zorder=8.5, fill_white=True)
        self._text(tx, ty, label, size_pt=size_pt, ha="center", va="center", rotation=rotation, zorder=9, clear_bg=not boxed)

    def add_diameter_dim(
        self,
        center: Sequence[float],
        radius: float,
        angle_deg: float = 45.0,
        text: str | None = None,
        tol_upper: str | None = None,
        tol_lower: str | None = None,
        tol_parens: bool | None = None,
        leader_len: float = 9.0,
        size_pt: float = 9.0,
        view_scale: float | None = None,
        single_arrow: bool = False,
        boxed: bool = False,
    ):
        """过圆心斜向引出直径标注，自动带 Φ（支持比例换算、白底断开、理论正确尺寸方框、零偏差个位对齐及半视图 single_arrow=True 单箭头）。"""
        cx, cy = float(center[0]), float(center[1])
        eff_scale = float(view_scale if view_scale is not None else self.view_scale)
        if eff_scale <= 0:
            eff_scale = 1.0
        rad = math.radians(angle_deg)
        ux, uy = math.cos(rad), math.sin(rad)

        if single_arrow:
            back_ext = min(float(radius) * 0.35, 5.0)
            p_in = (cx - ux * back_ext, cy - uy * back_ext)
        else:
            p_in = (cx - ux * radius, cy - uy * radius)
        p_out = (cx + ux * radius, cy + uy * radius)
        p_end = (p_out[0] + ux * leader_len, p_out[1] + uy * leader_len)
        shelf_dir = 1.0 if ux >= 0 else -1.0

        val_str = text if text is not None else f"{2.0 * radius / eff_scale:.2f}".rstrip("0").rstrip(".")
        if "Φ" not in val_str and "φ" not in val_str:
            val_str = f"Φ{val_str}"

        has_tol = (tol_upper is not None and tol_upper != "") or (tol_lower is not None and tol_lower != "")
        use_parens = (tol_parens if tol_parens is not None else self._has_iso_tol_zone(val_str)) if has_tol else False
        extra_w = 10.0 if has_tol else 0.0
        shelf_len = max(12.0, self._est_text_width_mm(val_str, size_pt) + 4.0 + extra_w)
        p_shelf = (p_end[0] + shelf_dir * shelf_len, p_end[1])

        dxf_override = val_str if (text is not None or has_tol or abs(eff_scale - 1.0) >= 1e-6) else ""
        if has_tol:
            up_s = tol_upper or "0"
            lo_s = tol_lower or "0"
            par_l, par_r = ("(", ")") if use_parens else ("", "")
            dxf_override = f"{val_str} {par_l}{up_s}/{lo_s}{par_r}"
        self._emit_dxf(
            "dim_diameter",
            center=(cx, cy),
            mpoint=p_end,
            radius=float(radius),
            text_override=dxf_override,
            layer="DIM",
        )

        with self._suppress_dxf():
            self.draw_line(p_in, p_end, kind="thin", zorder=5)
            self.draw_line(p_end, p_shelf, kind="thin", zorder=5)
            if not single_arrow:
                self._draw_arrow(p_in, (-ux, -uy))
            self._draw_arrow(p_out, (ux, uy))

            mx = (p_end[0] + p_shelf[0]) * 0.5
            if has_tol:
                spec = self._measure_tol_block(val_str, tol_upper, tol_lower, size_pt, tol_parens=tol_parens)
                self._render_tol_block(mx, p_end[1] + 0.9, val_str, spec, size_pt=size_pt)
            else:
                self._draw_boxed_text(mx, p_end[1] + (2.1 if boxed else 1.8), val_str, size_pt=size_pt, rotation=0.0, boxed=boxed)

    def add_angular_dim(
        self,
        vertex: Sequence[float],
        r_arc: float,
        ang1_deg: float,
        ang2_deg: float,
        text: str,
        text_pos: Sequence[float] | None = None,
        leader_shelf: Sequence[Sequence[float]] | None = None,
        text_deg: float | None = None,
        text_r_offset: float = 2.5,
        size_pt: float = 8.4,
        draw_ext_lines: bool = False,
        ext_r_start: float = 0.0,
        boxed: bool = False,
    ):
        """绘制细实线角度尺寸圆弧、两端箭头与白底角度数字（支持尺寸界线、窄角外置箭头与引出横线）。"""
        vx, vy = float(vertex[0]), float(vertex[1])
        t1 = min(ang1_deg, ang2_deg)
        t2 = max(ang1_deg, ang2_deg)
        r1, r2 = math.radians(t1), math.radians(t2)
        rm = math.radians(0.5 * (t1 + t2))
        self._emit_dxf(
            "dim_angular",
            vertex=(vx, vy),
            p1=(vx + r_arc * math.cos(r1), vy + r_arc * math.sin(r1)),
            p2=(vx + r_arc * math.cos(r2), vy + r_arc * math.sin(r2)),
            arc_pt=(vx + r_arc * math.cos(rm), vy + r_arc * math.sin(rm)),
            text_override=str(text),
            layer="DIM",
        )

        with self._suppress_dxf():
            if draw_ext_lines:
                r_s = max(0.0, float(ext_r_start))
                r_e = r_arc + 2.5
                for ang in (t1, t2):
                    rad = math.radians(ang)
                    self.draw_line(
                        (vx + r_s * math.cos(rad), vy + r_s * math.sin(rad)),
                        (vx + r_e * math.cos(rad), vy + r_e * math.sin(rad)),
                        kind="thin",
                        zorder=4,
                    )

            arc_len = r_arc * math.radians(max(0.0, t2 - t1))
            is_narrow = arc_len < 7.5
            if is_narrow:
                ext_ang = math.degrees(4.5 / max(r_arc, 1.0))
                arc_t1, arc_t2 = t1 - ext_ang, t2 + ext_ang
            else:
                arc_t1, arc_t2 = t1, t2

            self.ax.add_patch(
                Arc(
                    (vx, vy),
                    2.0 * r_arc,
                    2.0 * r_arc,
                    angle=0.0,
                    theta1=arc_t1,
                    theta2=arc_t2,
                    edgecolor="black",
                    linewidth=_mm_lw(0.25),
                    zorder=5,
                )
            )
            for idx, ang in enumerate((t1, t2)):
                rad = math.radians(ang)
                px = vx + r_arc * math.cos(rad)
                py = vy + r_arc * math.sin(rad)
                tx_v, ty_v = -math.sin(rad), math.cos(rad)
                if not is_narrow:
                    if idx == 0:
                        self._draw_arrow((px, py), (-tx_v, -ty_v), length=2.9, half_w=0.5)
                    else:
                        self._draw_arrow((px, py), (tx_v, ty_v), length=2.9, half_w=0.5)
                else:
                    if idx == 0:
                        self._draw_arrow((px, py), (tx_v, ty_v), length=2.9, half_w=0.5)
                    else:
                        self._draw_arrow((px, py), (-tx_v, -ty_v), length=2.9, half_w=0.5)

            if leader_shelf is not None:
                p_elbow, p_end = leader_shelf[0], leader_shelf[1]
                mid_ang = math.radians(text_deg if text_deg is not None else 0.5 * (t1 + t2))
                p_arc = (vx + r_arc * math.cos(mid_ang), vy + r_arc * math.sin(mid_ang))
                self.draw_line(p_arc, p_elbow, kind="thin", zorder=5)
                self.draw_line(p_elbow, p_end, kind="thin", zorder=5)
                mx = 0.5 * (p_elbow[0] + p_end[0])
                my = p_end[1] + (2.3 if boxed else 2.0)
                self._draw_boxed_text(mx, my, text, size_pt=size_pt, rotation=0.0, boxed=boxed)
            elif text_pos is not None:
                self._draw_boxed_text(text_pos[0], text_pos[1], text, size_pt=size_pt, rotation=0.0, boxed=boxed)
            else:
                t_ang = text_deg if text_deg is not None else 0.5 * (t1 + t2)
                trad = math.radians(t_ang)
                tr = r_arc + text_r_offset
                tx = vx + tr * math.cos(trad)
                ty = vy + tr * math.sin(trad)
                self._draw_boxed_text(tx, ty, text, size_pt=size_pt, rotation=0.0, boxed=boxed)

    def add_vertical_diameter_dim(
        self,
        x: float,
        y_bot: float,
        y_top: float,
        text: str | None = None,
        tol_upper: str | None = None,
        tol_lower: str | None = None,
        tol_parens: bool | None = None,
        ext_offset: float = 0.0,
        text_y_center: float | None = None,
        datum_letter: str | None = None,
        datum_drop: float = 8.0,
        datum_side: str = "auto",
        size_pt: float = 8.6,
        view_scale: float | None = None,
        boxed: bool = False,
        single_arrow_side: str | None = None,
        envelope: bool = False,
    ):
        """
        在阶梯轴内部或延长线上绘制标准竖直直径尺寸标注（支持比例换算、理论正确尺寸方框、单箭头超中心线、零偏差个位数对齐、包容要求 Ⓔ，及贴合尺寸界线的上下可配轴线基准符号）。
        """
        eff_scale = float(view_scale if view_scale is not None else self.view_scale)
        if eff_scale <= 0:
            eff_scale = 1.0
        dim_text = text if text is not None else ("Φ" + f"{abs(y_top - y_bot) / eff_scale:.2f}".rstrip("0").rstrip("."))
        if envelope and "Ⓔ" not in dim_text:
            dim_text = f"{dim_text}Ⓔ"
        if ext_offset != 0.0:
            dx_dim = x + ext_offset
            dim_x = dx_dim
        else:
            dim_x = x

        has_tol = tol_upper is not None or tol_lower is not None
        base_txt_dxf, _ = self._split_gdt_modifier(dim_text)
        use_parens = (tol_parens if tol_parens is not None else self._has_iso_tol_zone(base_txt_dxf)) if has_tol else False
        dxf_override = dim_text
        if has_tol:
            up_s = tol_upper or "0"
            lo_s = tol_lower or "0"
            par_l, par_r = ("(", ")") if use_parens else ("", "")
            dxf_override = f"{dim_text} {par_l}{up_s}/{lo_s}{par_r}"
        self._emit_dxf(
            "dim_linear",
            p1=(x, y_bot),
            p2=(x, y_top),
            dim_pt=(dim_x, 0.5 * (y_bot + y_top)),
            orientation="vertical",
            angle=90.0,
            text_override=dxf_override,
            layer="DIM",
        )

        sa_side = (single_arrow_side or "").lower().strip()
        if sa_side not in ("top", "bottom"):
            sa_side = ""

        y_lo, y_hi = min(y_bot, y_top), max(y_bot, y_top)
        span = y_hi - y_lo
        explicit_ty = text_y_center is not None
        if text_y_center is None:
            text_y_center = 0.5 * (y_lo + y_hi)

        d_side = (datum_side or "auto").lower().strip()
        if d_side not in ("top", "bottom"):
            d_side = "top" if text_y_center < y_lo else "bottom"

        def _measure_vd_width(pt_val: float) -> tuple[dict | None, float]:
            if has_tol:
                sp_obj = self._measure_tol_block(
                    dim_text,
                    tol_upper,
                    tol_lower,
                    pt_val,
                    tol_parens=tol_parens,
                    gap_main=0.75,
                    gap_par=0.30,
                    paren_ratio=1.30,
                    envelope=envelope,
                )
                return sp_obj, float(sp_obj["total_w"])
            return None, float(self._measure_text_with_circled_mods(dim_text, pt_val))

        eff_pt = float(size_pt)
        spec, est_total_w = _measure_vd_width(eff_pt)

        # 双边直径自适应：优先轴内微缩字号居中，次选外置向内指箭头，极窄自动外移且防跨轮廓压线
        out_arrows = False
        if not sa_side:
            inside_intent = (not explicit_ty) or (y_lo + 0.15 * span <= text_y_center <= y_hi - 0.15 * span)
            if inside_intent:
                if est_total_w + 5.2 > span >= 17.5:
                    cand_pt = eff_pt
                    while cand_pt > 6.35 and est_total_w + 4.8 > span:
                        cand_pt = round(cand_pt - 0.3, 2)
                        spec, est_total_w = _measure_vd_width(cand_pt)
                    eff_pt = cand_pt
                if est_total_w + 4.8 > span:
                    if est_total_w + 1.2 <= span:
                        # 内部放得下文字但放不下双箭头：改用外置向内指箭头，文字稳稳居中于轴内
                        out_arrows = True
                    else:
                        out_arrows = span < 7.5
                        pad_out = 4.6 if out_arrows else 2.2
                        if d_side == "top" and datum_letter:
                            text_y_center = y_lo - pad_out - 0.5 * est_total_w
                        elif d_side == "bottom" and datum_letter:
                            text_y_center = y_hi + pad_out + 0.5 * est_total_w
                        else:
                            text_y_center = y_lo - pad_out - 0.5 * est_total_w
            else:
                out_arrows = span < 7.5
                pad_out = 4.5 if out_arrows else 2.0
                if text_y_center < y_lo + 0.25 * span and text_y_center + 0.5 * est_total_w > y_lo - 1.6:
                    text_y_center = y_lo - pad_out - 0.5 * est_total_w
                elif text_y_center > y_hi - 0.25 * span and text_y_center - 0.5 * est_total_w < y_hi + 1.6:
                    text_y_center = y_hi + pad_out + 0.5 * est_total_w

        with self._suppress_dxf():
            if ext_offset != 0.0:
                gap = 0.8 if ext_offset > 0 else -0.8
                over = 2.5 if ext_offset > 0 else -2.5
                if sa_side != "bottom":
                    self.draw_line((x + gap, y_hi), (dim_x + over, y_hi), kind="thin", zorder=4)
                if sa_side != "top":
                    self.draw_line((x + gap, y_lo), (dim_x + over, y_lo), kind="thin", zorder=4)
            elif datum_letter:
                # 内部直径挂接基准时，在指定基准侧尺寸箭头处补一段横向短尺寸界线供涂黑基准三角形底边平贴
                y_datum_line = y_hi if d_side == "top" else y_lo
                self.draw_line((dim_x - 2.4, y_datum_line), (dim_x + 2.4, y_datum_line), kind="thin", zorder=4)

            if sa_side == "top":
                y_line_bot = y_lo - 4.0
                y_line_top = y_hi
            elif sa_side == "bottom":
                y_line_bot = y_lo
                y_line_top = y_hi + 4.0
            elif out_arrows:
                # 若基准贴在同一端箭头处且改用外置向内箭头，基准侧留足箭头外尾与基准三角空间，不互相压盖
                y_line_bot = y_lo - (6.8 if (datum_letter and d_side == "bottom") else 4.2)
                y_line_top = y_hi + (6.8 if (datum_letter and d_side == "top") else 4.2)
            else:
                y_line_bot = y_lo
                y_line_top = y_hi

            y_draw_bot = min(y_line_bot, text_y_center - 0.5 * est_total_w - 1.0)
            y_draw_top = max(y_line_top, text_y_center + 0.5 * est_total_w + 1.0)
            self.draw_line((dim_x, y_draw_bot), (dim_x, y_draw_top), kind="thin", zorder=5)

            if sa_side == "top":
                self._draw_arrow((dim_x, y_hi), (0.0, 1.0))
            elif sa_side == "bottom":
                self._draw_arrow((dim_x, y_lo), (0.0, -1.0))
            elif out_arrows:
                # 若基准恰贴某端，按 GB/T 1182-2018 用基准三角形替代同端外置箭头，避免与基准三角底边重合
                if not (datum_letter and d_side == "top"):
                    self._draw_arrow((dim_x, y_hi), (0.0, -1.0))
                if not (datum_letter and d_side == "bottom"):
                    self._draw_arrow((dim_x, y_lo), (0.0, 1.0))
            else:
                self._draw_arrow((dim_x, y_hi), (0.0, 1.0))
                self._draw_arrow((dim_x, y_lo), (0.0, -1.0))

            if has_tol and spec is not None:
                self._render_tol_block(
                    dim_x - 1.1,
                    text_y_center,
                    dim_text,
                    spec,
                    rotation=90.0,
                    size_pt=eff_pt,
                    pad_x=0.8,
                    pad_y=0.5,
                    up_shift_ratio=0.28,
                    par_mid_ratio=0.22,
                )
            elif any(ch in dim_text for ch in ("Ⓜ", "Ⓛ", "Ⓔ", "Ⓟ", "Ⓡ")) and not boxed:
                self._render_text_with_circled_mods(
                    dim_x - 1.8,
                    text_y_center,
                    dim_text,
                    size_pt=eff_pt,
                    ha="center",
                    va="center",
                    rotation=90.0,
                    zorder=9.0,
                    clear_bg=True,
                )
            else:
                self._draw_boxed_text(dim_x - (2.1 if boxed else 1.8), text_y_center, dim_text, size_pt=eff_pt, rotation=90.0, boxed=boxed)

        # GB/T 1182-2018：基准三角形底边直接平贴在尺寸界线上（非悬空延长线）
        if datum_letter:
            if d_side == "top":
                self.add_datum_symbol((dim_x, y_hi), datum_letter, direction="up", stem_len=max(4.5, datum_drop - 2.6), base_flush=True)
            else:
                self.add_datum_symbol((dim_x, y_lo), datum_letter, direction="down", stem_len=max(4.5, datum_drop - 2.6), base_flush=True)

    def add_radius_dim(
        self,
        center: Sequence[float],
        radius: float,
        angle_deg: float = 45.0,
        text: str | None = None,
        outside: bool = True,
        leader_len: float = 8.0,
        size_pt: float = 9.0,
        tol_upper: str | None = None,
        tol_lower: str | None = None,
        tol_parens: bool | None = None,
        shelf_len: float | None = None,
        view_scale: float | None = None,
        broken_center: bool = False,
        broken_len: float = 18.0,
        jog_len: float = 4.0,
    ):
        """半径标注，自动带 R（支持比例换算、SR8/2×R10 识别、零偏差个位对齐、水平折线横线及 GB/T 4458.4 大半径折线标注 broken_center=True）。"""
        cx, cy = float(center[0]), float(center[1])
        eff_scale = float(view_scale if view_scale is not None else self.view_scale)
        if eff_scale <= 0:
            eff_scale = 1.0
        rad = math.radians(angle_deg)
        ux, uy = math.cos(rad), math.sin(rad)
        p_arc = (cx + ux * radius, cy + uy * radius)

        val_str = text if text is not None else f"{radius / eff_scale:.2f}".rstrip("0").rstrip(".")
        if not re.search(r"(?:^|[×xX\sS])R(?=\d)", val_str, re.I):
            val_str = f"R{val_str}"

        has_tol = (tol_upper is not None and tol_upper != "") or (tol_lower is not None and tol_lower != "")
        use_parens = (tol_parens if tol_parens is not None else self._has_iso_tol_zone(val_str)) if has_tol else False
        use_shelf = has_tol or (shelf_len is not None)

        if broken_center:
            # 按 GB/T 4458.4-2003 图 25 绘制大半径折线（Z 形折弯）：在 DXF 中直接输出到 DIM 图层，避免原生 dim_radius 引线飞出图框
            seg1 = max(8.0, float(broken_len) * 0.52)
            seg2 = max(6.0, float(broken_len) * 0.42)
            p_j1 = (p_arc[0] - ux * seg1, p_arc[1] - uy * seg1)
            nx, ny = -uy, ux
            p_j2 = (p_j1[0] + nx * float(jog_len), p_j1[1] + ny * float(jog_len))
            p_j3 = (p_j2[0] - ux * seg2, p_j2[1] - uy * seg2)
            with self._dxf_layer("DIM"):
                self.draw_polyline([p_arc, p_j1, p_j2, p_j3], closed=False, kind="thin", zorder=5)
                self._draw_arrow(p_arc, (ux, uy))
                if use_shelf:
                    self._draw_shelf_dim_text(
                        p_j3,
                        1.0 if -ux >= 0 else -1.0,
                        val_str,
                        size_pt,
                        tol_upper=tol_upper,
                        tol_lower=tol_lower,
                        tol_parens=tol_parens,
                        shelf_len=shelf_len,
                    )
                else:
                    rot = math.degrees(math.atan2(uy, ux))
                    if rot > 90.0:
                        rot -= 180.0
                    elif rot <= -90.0:
                        rot += 180.0
                    rad_t = math.radians(rot + 90.0)
                    mx = 0.5 * (p_arc[0] + p_j1[0]) + 1.9 * math.cos(rad_t)
                    my = 0.5 * (p_arc[1] + p_j1[1]) + 1.9 * math.sin(rad_t)
                    self._text(mx, my, val_str, size_pt=size_pt, ha="center", va="center", rotation=rot, zorder=9, clear_bg=True)
            return

        dxf_override = val_str if (text is not None or has_tol or abs(eff_scale - 1.0) >= 1e-6) else ""
        if has_tol:
            par_l, par_r = ("(", ")") if use_parens else ("", "")
            dxf_override = f"{val_str} {par_l}{tol_upper or '0'}/{tol_lower or '0'}{par_r}"
        self._emit_dxf(
            "dim_radius",
            center=(cx, cy),
            mpoint=p_arc,
            radius=float(radius),
            text_override=dxf_override,
            layer="DIM",
        )

        with self._suppress_dxf():
            if outside:
                p_end = (p_arc[0] + ux * leader_len, p_arc[1] + uy * leader_len)
                self.draw_line(p_arc, p_end, kind="thin", zorder=5)
                self._draw_arrow(p_arc, (-ux, -uy))
            else:
                p_end = p_arc
                self.draw_line((cx, cy), p_arc, kind="thin", zorder=5)
                self._draw_arrow(p_arc, (ux, uy))

            if use_shelf:
                self._draw_shelf_dim_text(
                    p_end,
                    1.0 if ux >= 0 else -1.0,
                    val_str,
                    size_pt,
                    tol_upper=tol_upper,
                    tol_lower=tol_lower,
                    tol_parens=tol_parens,
                    shelf_len=shelf_len,
                )
            else:
                if outside:
                    tx, ty = p_end[0] + (1.5 if ux >= 0 else -1.5), p_end[1] + 1.2
                    ha = "left" if ux >= 0 else "right"
                else:
                    tx, ty = (cx + p_arc[0]) * 0.5, (cy + p_arc[1]) * 0.5 + 1.8
                    ha = "center"
                self._text(tx, ty, val_str, size_pt=size_pt, ha=ha, va="center", zorder=9, clear_bg=True)

    def add_leader_note(
        self,
        target_pt: Sequence[float],
        elbow_pt: Sequence[float],
        text: str,
        shelf_len: float | None = None,
        arrow: bool = True,
        size_pt: float = 8.8,
        end_style: str | None = None,
        extra_target_pts: Sequence[Sequence[float]] | None = None,
    ):
        """
        带箭头（或黑点）的折线引出标注，自动将 ⌴/⌵/↓/⌢ 转为纯矢量国标符号混排，支持多箭头共享折线。
        """
        x0, y0 = float(target_pt[0]), float(target_pt[1])
        x1, y1 = float(elbow_pt[0]), float(elbow_pt[1])
        dx = 1.0 if x1 >= x0 else -1.0
        eff_shelf = float(shelf_len) if shelf_len is not None else max(14.0, self._measure_mixed_tokens(text, size_pt) + 3.5)
        x2, y2 = x1 + dx * eff_shelf, y1
        self.draw_line((x1, y1), (x2, y2), kind="thin", zorder=5)
        eff_style = end_style if end_style is not None else ("arrow" if arrow else "dot")
        targets = [(x0, y0)] + [(float(p[0]), float(p[1])) for p in (extra_target_pts or [])]
        self._draw_leader_legs(targets, (x1, y1), end_style=eff_style)
        self._render_mixed_tokens((x1 + x2) * 0.5, y1 + 0.85, text, size_pt=size_pt, ha="center", zorder=9)

    def add_hole_callout(
        self,
        target_pt: Sequence[float],
        elbow_pt: Sequence[float],
        top_text: str,
        bottom_text: str | None = None,
        ra_text: str | None = None,
        side: str = "auto",
        size_pt: float = 8.6,
        end_style: str = "arrow",
        tol_upper: str | None = None,
        tol_lower: str | None = None,
        tol_parens: bool | None = None,
        extra_target_pts: Sequence[Sequence[float]] | None = None,
        ra_side: str = "right",
    ) -> tuple[float, float, float, float]:
        """
        通用国标孔/沉孔/盲孔/螺纹孔矢量混排引线标注：
        支持单行（如 '20×Φ4↓6'、'4×M6-6H EQS'）与双行（如 top='2×Φ8', bottom='⌵Φ12×90°'），
        支持顶行附带上下极限偏差（如 2×Φ8(+0.015/0)）、多箭头 extra_target_pts 与 ra_side='right'/'left'，
        自动以纯矢量线绘制 ⌴ / ⌵ / ↓，彻底杜绝仿宋字体缺字方框。
        """
        tx, ty = float(target_pt[0]), float(target_pt[1])
        ex, ey = float(elbow_pt[0]), float(elbow_pt[1])
        if side == "auto":
            side = "left" if ex < tx else "right"

        w_top_main = self._measure_mixed_tokens(top_text, size_pt)
        has_tol = (tol_upper is not None and tol_upper != "") or (tol_lower is not None and tol_lower != "")
        tol_spec = (
            self._measure_tol_block(
                top_text,
                tol_upper,
                tol_lower,
                size_pt,
                tol_parens=tol_parens,
                gap_main=1.20,
                gap_par=0.30,
                paren_ratio=1.30,
                main_width=w_top_main,
            )
            if has_tol
            else None
        )
        w_top = tol_spec["total_w"] if tol_spec else w_top_main
        w_bot = self._measure_mixed_tokens(bottom_text, size_pt) if bottom_text else 0.0
        text_w = max(w_top, w_bot)
        ra_scale = 0.94
        ra_left = 0.0
        ra_total = 0.0
        if ra_text:
            raw_ra = str(ra_text).strip()
            ra_disp = self._format_roughness_label(raw_ra, param="Ra")
            tan30 = math.tan(math.radians(30.0))
            h1_ra = 3.2 * ra_scale
            h2_ra = 6.4 * ra_scale
            ra_left = h1_ra * tan30
            ra_shelf = max(7.5 * ra_scale, self._est_text_width_mm(ra_disp, 7.8 * ra_scale) + 1.8 * ra_scale)
            ra_total = ra_left + h2_ra * tan30 + ra_shelf

        shelf_len = max(text_w + (ra_total + 3.2 if ra_text else 0.0) + 4.8, 18.0)
        sx = (ex - shelf_len) if side == "left" else ex
        x_end = ex if side == "left" else (ex + shelf_len)

        targets = [(tx, ty)] + [(float(p[0]), float(p[1])) for p in (extra_target_pts or [])]
        self._draw_leader_legs(targets, (ex, ey), end_style=end_style)
        self.draw_line((sx, ey), (x_end, ey), kind="thin", zorder=5)

        eff_ra_side = (ra_side or "right").lower().strip()
        if ra_text and eff_ra_side == "left":
            self.add_roughness((sx + 2.0 + ra_left, ey), ra_text, angle_deg=0.0, scale=ra_scale, size_pt=7.8)
            cx_text = sx + 2.0 + ra_total + 2.6 + 0.5 * text_w
        else:
            cx_text = sx + 2.2 + 0.5 * text_w
            if ra_text:
                self.add_roughness((sx + 2.2 + text_w + 2.6 + ra_left, ey), ra_text, angle_deg=0.0, scale=ra_scale, size_pt=7.8)

        if tol_spec:
            x_left_top = cx_text - w_top * 0.5
            self._render_mixed_tokens(x_left_top, ey + 0.9, top_text, size_pt=size_pt, ha="left", zorder=9)
            self._render_tol_block(
                x_left_top,
                ey + 0.9,
                top_text,
                tol_spec,
                size_pt=size_pt,
                draw_bg=False,
                render_main=False,
                align="left",
            )
        else:
            self._render_mixed_tokens(cx_text, ey + 0.9, top_text, size_pt=size_pt, ha="center", zorder=9)
        if bottom_text:
            self._render_mixed_tokens(cx_text, ey - 3.9, bottom_text, size_pt=size_pt, ha="center", zorder=9)

        bbox = (sx, ey - (4.4 if bottom_text else 0.5), x_end, ey + 7.5)
        self._record_annotation("hole_callout", bbox=bbox, top=top_text, bottom=bottom_text or "")
        return bbox

    def _draw_symbol_callout(
        self,
        target_pt: Sequence[float],
        elbow_pt: Sequence[float],
        ratio_text: str,
        size_pt: float,
        min_sym_w: float,
        draw_sym_fn,
    ) -> tuple[float, float, float, float]:
        """锥度/斜度等带前置矢量符号的引出基准标注公共框架。"""
        tx, ty = float(target_pt[0]), float(target_pt[1])
        ex, ey = float(elbow_pt[0]), float(elbow_pt[1])
        side = "left" if ex < tx else "right"
        w_ratio = self._est_text_width_mm(ratio_text, size_pt)
        shelf_len = max(18.0, min_sym_w + w_ratio + 5.0)
        sx = (ex - shelf_len) if side == "left" else ex
        x_end = ex if side == "left" else (ex + shelf_len)

        self.draw_line((tx, ty), (ex, ey), kind="thin", zorder=5)
        self.draw_line((sx, ey), (x_end, ey), kind="thin", zorder=5)
        self._draw_arrow((tx, ty), (tx - ex, ty - ey))

        x_cur = sx + 2.2
        sw = draw_sym_fn(x_cur, ey)
        self._text(x_cur + sw + 0.6, ey + 0.9, ratio_text, size_pt=size_pt, ha="left", va="bottom", zorder=9)
        return (sx, ey - 0.5, x_end, ey + 5.0)

    def add_taper_callout(
        self,
        target_pt: Sequence[float],
        elbow_pt: Sequence[float],
        ratio_text: str = "1:20.02",
        apex_dir: str = "left",
        size_pt: float = 8.6,
    ) -> tuple[float, float, float, float]:
        """按 GB/T 15754-2025 绘制带精确 30° 等腰三角锥度符号的基准引线标注（如 ⊳ 1:20.02）。"""
        sym_w = 2.4 / (2.0 * math.tan(math.radians(15.0))) + 0.8
        return self._draw_symbol_callout(
            target_pt,
            elbow_pt,
            ratio_text,
            size_pt,
            sym_w,
            lambda x_c, y_e: self.draw_taper_symbol(x_c, y_e + 2.2, apex_dir=apex_dir, h=2.4, zorder=9),
        )

    def add_slope_callout(
        self,
        target_pt: Sequence[float],
        elbow_pt: Sequence[float],
        ratio_text: str = "1:10",
        slope_dir: str = "right",
        size_pt: float = 8.6,
        invert_y: bool = False,
    ) -> tuple[float, float, float, float]:
        """按 GB/T 4458.4-2003 绘制带 30° 开口斜度符号的基准引线标注（如 ∠ 1:10）。"""
        return self._draw_symbol_callout(
            target_pt,
            elbow_pt,
            ratio_text,
            size_pt,
            4.8,
            lambda x_c, y_e: self.draw_slope_symbol(x_c, y_e + 1.0, slope_dir=slope_dir, h=2.4, zorder=9, invert_y=invert_y),
        )

    def add_equal_pitch_dim(
        self,
        p_first: Sequence[float],
        p_last: Sequence[float],
        count: int,
        pitch: float,
        offset: float,
        p_second: Sequence[float] | None = None,
        orientation: str = "horizontal",
        size_pt: float = 8.8,
    ):
        """
        按 GB/T 4458.4-2003 绘制等距成组要素简化尺寸链（如 20×9=180），
        可选传入 p_second 在同侧/内层同步标注首节距（如 9）。
        """
        total_val = count * pitch
        total_str = f"{int(count)}×{pitch:g}={total_val:g}"
        self.add_linear_dim(p_first, p_last, offset=offset, text=total_str, orientation=orientation, size_pt=size_pt)
        if p_second is not None:
            inner_off = offset * 0.55 if abs(offset) > 8.0 else (offset - 6.0 if offset > 0 else offset + 6.0)
            self.add_linear_dim(p_first, p_second, offset=inner_off, text=f"{pitch:g}", orientation=orientation, size_pt=size_pt * 0.95)

    def add_arc_length_dim(
        self,
        center: Sequence[float],
        radius: float,
        ang1_deg: float,
        ang2_deg: float,
        text: str | None = None,
        r_offset: float = 7.0,
        size_pt: float = 8.6,
        view_scale: float | None = None,
    ):
        """按 GB/T 4458.4-2003 绘制圆弧弧长标注（尺寸界线平行于角平分线 + 同心尺寸弧精确交点 + 数字上方矢量 ⌢ 符号）。"""
        cx, cy = float(center[0]), float(center[1])
        eff_scale = float(view_scale if view_scale is not None else self.view_scale)
        if eff_scale <= 0:
            eff_scale = 1.0
        t1, t2 = min(ang1_deg, ang2_deg), max(ang1_deg, ang2_deg)
        mid_deg = 0.5 * (t1 + t2)
        rm = math.radians(mid_deg)
        r_dim = radius + r_offset

        p1_src = (cx + radius * math.cos(math.radians(t1)), cy + radius * math.sin(math.radians(t1)))
        p2_src = (cx + radius * math.cos(math.radians(t2)), cy + radius * math.sin(math.radians(t2)))
        nx, ny = math.cos(rm), math.sin(rm)

        # 计算平行于角平分线的尺寸界线与半径 r_dim 同心圆弧的精确交点角
        half_rad = math.radians(0.5 * (t2 - t1))
        y_perp = radius * math.sin(half_rad)
        if y_perp < r_dim - 1e-6:
            half_dim_deg = math.degrees(math.asin(y_perp / r_dim))
            t1_dim = mid_deg - half_dim_deg
            t2_dim = mid_deg + half_dim_deg
        else:
            t1_dim, t2_dim = t1, t2

        d1_arc = (cx + r_dim * math.cos(math.radians(t1_dim)), cy + r_dim * math.sin(math.radians(t1_dim)))
        d2_arc = (cx + r_dim * math.cos(math.radians(t2_dim)), cy + r_dim * math.sin(math.radians(t2_dim)))
        self.draw_line(p1_src, (d1_arc[0] + nx * 2.2, d1_arc[1] + ny * 2.2), kind="thin", zorder=4)
        self.draw_line(p2_src, (d2_arc[0] + nx * 2.2, d2_arc[1] + ny * 2.2), kind="thin", zorder=4)

        arc_len_dim = r_dim * math.radians(max(0.0, t2_dim - t1_dim))
        is_narrow = arc_len_dim < 7.5
        if is_narrow:
            ext_ang = math.degrees(4.5 / max(r_dim, 1.0))
            self.draw_arc((cx, cy), r_dim, t1_dim - ext_ang, t2_dim + ext_ang, kind="thin", zorder=5)
        else:
            self.draw_arc((cx, cy), r_dim, t1_dim, t2_dim, kind="thin", zorder=5)

        for idx, ang in enumerate((t1_dim, t2_dim)):
            rad = math.radians(ang)
            px, py = cx + r_dim * math.cos(rad), cy + r_dim * math.sin(rad)
            tx_v, ty_v = -math.sin(rad), math.cos(rad)
            if not is_narrow:
                dir_v = (-tx_v, -ty_v) if idx == 0 else (tx_v, ty_v)
            else:
                dir_v = (tx_v, ty_v) if idx == 0 else (-tx_v, -ty_v)
            self._draw_arrow((px, py), dir_v, length=2.9, half_w=0.5)

        arc_val = (radius * math.radians(t2 - t1)) / eff_scale
        lbl = text if text is not None else f"{arc_val:.2f}".rstrip("0").rstrip(".")
        tx = cx + (r_dim + 3.1) * nx
        ty = cy + (r_dim + 3.1) * ny
        self._text(tx, ty, lbl, size_pt=size_pt, ha="center", va="center", zorder=9, clear_bg=True)
        self.draw_arc_len_symbol(tx, ty + size_pt * 0.25 + 0.55, h=2.2, zorder=9)

    _ROUGHNESS_PARAM_RE = re.compile(
        r"(?:^|[\s/\"'])(?:Ra|Rz|Ry|Rsm|Rmr|Rp|Rv|Rt)(?=\s|\d|\(|$)",
        re.I,
    )

    @classmethod
    def _format_roughness_label(cls, raw: str, param: str = "Ra", is_code: bool = False) -> str:
        """规范化表面结构要求文本，统一参数代号与数值间单空格（如 Ra0.8 -> Ra 0.8），避免重复拼接参数名。"""
        txt = (raw or "").strip()
        if not txt or is_code or not param:
            return txt
        if cls._ROUGHNESS_PARAM_RE.search(txt):
            return re.sub(
                r"\b(Ra|Rz|Ry|Rsm|Rmr|Rp|Rv|Rt)(?=\d)",
                r"\1 ",
                txt,
                flags=re.I,
            )
        return f"{param} {txt}"

    def add_roughness(
        self,
        pt: Sequence[float],
        ra_text: str,
        angle_deg: float = 0.0,
        leader_pt: Sequence[float] | None = None,
        prefix: str = "",
        param: str = "Ra",
        method: str = "remove",
        scale: float = 1.0,
        size_pt: float = 8.0,
        is_code: bool = False,
        style: str = "auto",
        extra_leader_pts: Sequence[Sequence[float]] | None = None,
        process_note: str | None = None,
        second_text: str | None = None,
        lay: str | None = None,
        allowance: str | None = None,
        all_around: bool = False,
    ) -> float:
        """
        绘制符合现行国标 GB/T 131-2006 / ISO 1302 的表面结构完整图形符号。
        五位置与扩展要素规范：
        - 位置 a（横线正下方）：单一表面结构要求（如 Ra 3.2、U Ra 3.2、0.08-0.8/Rz8 max 3.2）；
        - 位置 b（位置 a 正下方）：second_text，第二表面结构要求（如双向极限下限 L Ra 1.6）；
        - 位置 c（横线正上方）：process_note，加工方法、表面处理或涂层说明（如 '车'、'镀前'）；
        - 位置 d（符号右侧底部）：lay，表面纹理方向符号（'='、'⊥'、'×'、'M'、'C'、'R'、'P'）；
        - 位置 e（符号左侧底部）：allowance，加工余量数值（单位 mm，如 '3'）；
        - all_around=True：在长臂与水平横线拐点处绘制全周表面相同要求小圆圈；
        - style="folded" 仅作兼容选项；默认 style="auto" 遇底面/右侧面自动转为带箭头指引线正立引出。
        返回该符号及延伸横线占据的总水平宽度（mm）。
        """
        val_label = self._format_roughness_label(ra_text, param=param, is_code=is_code)
        full_label = f"{prefix}{val_label}".strip()
        sec_label = self._format_roughness_label(second_text or "", param=param, is_code=is_code)
        p_note = (process_note or "").strip()
        lay_str = (lay or "").strip()
        allow_str = (allowance or "").strip()
        has_shelf = bool(full_label or sec_label or p_note or all_around)

        h1 = 3.2 * scale
        h2 = (8.2 if sec_label else (7.3 if lay_str else 6.4)) * scale
        tan30 = math.tan(math.radians(30.0))
        txt_pt = size_pt * scale
        all_pad = (1.6 * scale) if all_around else 0.0
        shelf_w = (
            max(
                7.5 * scale + all_pad,
                (self._est_text_width_mm(full_label, txt_pt) + 1.8 * scale + all_pad) if full_label else 0.0,
                (self._est_text_width_mm(sec_label, txt_pt) + 1.8 * scale + all_pad) if sec_label else 0.0,
                (self._est_text_width_mm(p_note, txt_pt * 0.90) + 1.8 * scale + all_pad) if p_note else 0.0,
            )
            if has_shelf
            else 0.0
        )
        sym_total_w = h2 * tan30 + shelf_w

        ang_norm = angle_deg % 360.0

        def _draw_v_core(origin: tuple[float, float], v_ang: float) -> tuple[tuple[float, float], tuple[float, float]]:
            rad_v = math.radians(v_ang)
            ca_v, sa_v = math.cos(rad_v), math.sin(rad_v)
            rot = lambda lx, ly: (origin[0] + lx * ca_v - ly * sa_v, origin[1] + lx * sa_v + ly * ca_v)
            lw_v = 0.25 * max(1.0, scale * 0.85)
            p_short = rot(-h1 * tan30, h1)
            p_long = rot(h2 * tan30, h2)
            self.draw_line(p_short, origin, kind="thin", lw_mm=lw_v, zorder=7)
            self.draw_line(origin, p_long, kind="thin", lw_mm=lw_v, zorder=7)
            if method == "remove":
                self.draw_line(p_short, rot(h1 * tan30, h1), kind="thin", lw_mm=lw_v, zorder=7)
            elif method == "prohibit":
                # 60° V 形两臂与 h1 顶线精确内切圆：圆心 (0, 2/3*h1)，半径 h1/3
                self.draw_circle(rot(0.0, h1 * (2.0 / 3.0)), h1 / 3.0, kind="thin", lw_mm=0.25, zorder=7)
            if all_around:
                self.draw_circle(p_long, 1.05 * scale, kind="thin", lw_mm=0.25, zorder=8)
            if lay_str:
                dx_lay, dy_lay = rot(h1 * tan30 + 1.4 * scale, 0.50 * scale)
                lay_rot = v_ang if -90 < ((v_ang + 180) % 360 - 180) <= 90 else v_ang + 180.0
                self._text(dx_lay, dy_lay, lay_str, size_pt=txt_pt * 0.85, ha="left", va="bottom", rotation=lay_rot, zorder=9)
            if allow_str:
                ex_al, ey_al = rot(-h1 * tan30 - 1.2 * scale, 0.50 * scale)
                al_rot = v_ang if -90 < ((v_ang + 180) % 360 - 180) <= 90 else v_ang + 180.0
                self._text(ex_al, ey_al, allow_str, size_pt=txt_pt * 0.85, ha="right", va="bottom", rotation=al_rot, zorder=9)
            return p_long, rot(h2 * tan30 + shelf_w, h2)

        def _draw_ra_labels(x_mid: float, y_base: float, rot_deg: float, rot_fn=None) -> None:
            # GB/T 131-2006：位置 c（工艺/涂层）在横线正上方；位置 a（第一要求）与位置 b（第二要求）在横线正下方
            if p_note:
                nx_p, ny_p = rot_fn(x_mid, y_base + 0.55 * scale) if rot_fn else (x_mid, y_base + 0.55 * scale)
                self._text(nx_p, ny_p, p_note, size_pt=txt_pt * 0.90, ha="center", va="bottom", rotation=rot_deg, zorder=9)
            if full_label:
                tx, ty = rot_fn(x_mid, y_base - 0.50 * scale) if rot_fn else (x_mid, y_base - 0.50 * scale)
                self._text(tx, ty, full_label, size_pt=txt_pt, ha="center", va="top", rotation=rot_deg, zorder=9)
            if sec_label:
                line_step = max(txt_pt * 0.3528 * 1.22, 3.3 * scale)
                bx_s, by_s = (
                    rot_fn(x_mid, y_base - 0.50 * scale - line_step)
                    if rot_fn
                    else (x_mid, y_base - 0.50 * scale - line_step)
                )
                self._text(bx_s, by_s, sec_label, size_pt=txt_pt, ha="center", va="top", rotation=rot_deg, zorder=9)

        # GB/T 131-2006 图 10/12：底面/右面贴面 V 形尖 + 水平折线正立注写
        if style == "folded" and leader_pt is None and (90.1 < ang_norm < 359.9):
            sym_origin = (float(pt[0]), float(pt[1]))
            p_long, _ = _draw_v_core(sym_origin, ang_norm)
            shelf_dir = -1.0 if p_long[0] < sym_origin[0] - 0.5 else 1.0
            p_shelf_end = (p_long[0] + shelf_dir * shelf_w, p_long[1])
            self.draw_line(p_long, p_shelf_end, kind="thin", lw_mm=0.25 * max(1.0, scale * 0.85), zorder=7)
            _draw_ra_labels(0.5 * (p_long[0] + p_shelf_end[0]) + shelf_dir * (0.5 * all_pad), p_long[1], 0.0)
            return sym_total_w + h1 * tan30

        auto_leader_pt = None
        if leader_pt is None and (90.1 < ang_norm < 359.9):
            surf_pt = (float(pt[0]), float(pt[1]))
            rad0 = math.radians(ang_norm)
            nx_out, ny_out = -math.sin(rad0), math.cos(rad0)
            dx_off = nx_out * 8.5 + (5.5 if abs(nx_out) < 0.25 else 0.0)
            dy_off = ny_out * 8.5 + (5.5 if abs(ny_out) < 0.25 else 0.0)
            pt = (surf_pt[0] + dx_off, surf_pt[1] + dy_off)
            auto_leader_pt = surf_pt

        eff_leader = leader_pt if leader_pt is not None else auto_leader_pt
        if eff_leader is not None:
            lx, ly = float(eff_leader[0]), float(eff_leader[1])
            ex, ey = float(pt[0]), float(pt[1])
            for ld_pt in [(lx, ly)] + [(float(p[0]), float(p[1])) for p in (extra_leader_pts or [])]:
                self.draw_line(ld_pt, (ex, ey), kind="thin", zorder=5)
                self._draw_arrow(ld_pt, (ld_pt[0] - ex, ld_pt[1] - ey))
            if ex >= lx:
                tip_offset = 3.0 * scale
                p_end = (ex + tip_offset + (sym_total_w + 1.2 * scale if has_shelf else 0.0), ey)
                sym_origin = (ex + tip_offset, ey)
            else:
                tip_offset = (sym_total_w + 1.5 * scale) if has_shelf else (h2 * tan30 + 1.5 * scale)
                p_end = (ex - tip_offset - h1 * tan30 - 1.2 * scale, ey)
                sym_origin = (ex - tip_offset, ey)
            self.draw_line((ex, ey), p_end, kind="thin", zorder=5)
            ang = 0.0
        else:
            sym_origin = (float(pt[0]), float(pt[1]))
            ang = ang_norm

        p_long, p_shelf_end = _draw_v_core(sym_origin, ang)
        if has_shelf:
            self.draw_line(p_long, p_shelf_end, kind="thin", lw_mm=0.25 * max(1.0, scale * 0.85), zorder=7)

        rad = math.radians(ang)
        ca, sa = math.cos(rad), math.sin(rad)
        rot_pt = lambda lx, ly: (sym_origin[0] + lx * ca - ly * sa, sym_origin[1] + lx * sa + ly * ca)
        text_rot = ang if -90 < ((ang + 180) % 360 - 180) <= 90 else ang + 180.0
        x_label_mid = h2 * tan30 + all_pad + (shelf_w - all_pad) * 0.5
        _draw_ra_labels(x_label_mid, h2, text_rot, rot_fn=rot_pt)

        return sym_total_w + h1 * tan30

    def add_general_roughness(
        self,
        ra_text: str = "6.3",
        pos: Sequence[float] | None = None,
        param: str = "Ra",
        scale: float = 1.4,
        method: str = "remove",
        code_defs: Sequence[tuple[str, ...]] | None = None,
        tb_bbox: Sequence[float] | None = None,
        alt_symbols: Sequence[tuple[str, ...]] | None = None,
    ):
        """
        按 GB/T 131-2006 第 12.1 / 12.2.1 条绘制“大多数表面具有相同表面结构”的集中简化注法：
        - 默认自动锚定在最近绘制的标题栏顶边上方 6.5mm 处（彻底避免落入 gb180 标题栏内）；
        - method="remove"（默认）：▽Ra 6.3 (√)；
        - method="prohibit"：铸件/毛坯其余不加工 ◯√ (√)；
        - alt_symbols：可选在圆括号内列举其余具体表面结构要求，如 [("Rz 1.6", "remove"), ("Rz 6.3", "remove")]；
        - code_defs：可选简化代号对照表，支持 2 元组 (代号, 目标值) 或 3 元组 (代号, 目标值, method)，
          目标值也可传双行元组 (位置a文本, 位置b文本) 如 ("U Rz 1.6", "L Ra 3.2")。
        """
        if pos is None:
            ref_tb = tb_bbox if tb_bbox is not None else self._last_tb_bbox
            if ref_tb is not None:
                pos = (float(ref_tb[2]) - 42.0 * (scale / 1.4), float(ref_tb[3]) + 6.5)
            else:
                _, y0, x1, _ = self.inner_rect
                pos = (x1 - 54.0, y0 + 44.0)

        px, py = float(pos[0]), float(pos[1])
        raw = (ra_text or "").strip()
        if method == "remove" and not raw:
            raise ValueError(
                "GB/T 131-2006 禁止绘制无参数值的去除材料总粗糙度空框 '▽ (√)'；"
                "若铸/锻件其余不加工请设 method='prohibit'，否则请提供 ra_text（如 '12.5'）"
            )
        eff_param = param if raw else ""
        self.add_roughness((px, py), raw, angle_deg=0.0, param=eff_param, method=method, scale=scale, size_pt=8.2)

        val_label = self._format_roughness_label(raw, param=eff_param)
        h2 = 6.4 * scale
        tan30 = math.tan(math.radians(30.0))
        shelf_w = max(7.5 * scale, self._est_text_width_mm(val_label, 8.2 * scale) + 1.8 * scale) if val_label else 0.0
        x_after = px + h2 * tan30 + shelf_w + (2.4 if val_label else 2.2) * scale

        paren_pt = 11.8 * scale
        self._text(x_after, py + h2 * 0.48, "(", size_pt=paren_pt, ha="left", va="center", zorder=9)
        basic_scale = scale * 0.85
        cur_in_x = x_after + self._est_text_width_mm("(", paren_pt) + 2.6 * scale
        if alt_symbols:
            for item_alt in alt_symbols:
                alt_txt = str(item_alt[0] or "").strip()
                alt_method = str(item_alt[1] or "remove") if len(item_alt) >= 2 else "remove"
                alt_param = str(item_alt[2] or "Ra") if len(item_alt) >= 3 else "Ra"
                w_used = self.add_roughness(
                    (cur_in_x, py + 0.30 * scale),
                    alt_txt,
                    angle_deg=0.0,
                    param=alt_param if alt_txt else "",
                    method=alt_method,
                    scale=basic_scale,
                    size_pt=7.8,
                )
                cur_in_x += w_used + 2.0 * scale
            x_right_par = cur_in_x - 0.6 * scale
        else:
            self.add_roughness((cur_in_x, py + 0.50 * scale), "", angle_deg=0.0, param="", method="any", scale=basic_scale, size_pt=8.0)
            x_right_par = cur_in_x + (6.4 * basic_scale) * tan30 + 1.6 * scale
        self._text(x_right_par, py + h2 * 0.48, ")", size_pt=paren_pt, ha="left", va="center", zorder=9)

        if code_defs:
            sc = scale * 0.85
            h1_c = 3.2 * sc
            eq_pt = 9.5 * scale
            eq_w = self._est_text_width_mm("=", eq_pt)
            cur_y = py + h2 + 4.8 * scale
            for item in code_defs:
                if len(item) >= 3:
                    code_sym, target_val, sym_method = item[0], item[1], str(item[2] or "remove")
                else:
                    code_sym, target_val = item[0], item[1]
                    sym_method = "remove"
                sym_s = str(code_sym or "").strip()
                if isinstance(target_val, (tuple, list)):
                    rhs_a = str(target_val[0] or "").strip()
                    rhs_b = str(target_val[1] or "").strip() if len(target_val) > 1 else ""
                else:
                    rhs_a = str(target_val or "").strip()
                    rhs_b = ""
                h2_c = (8.2 if rhs_b else 6.4) * sc
                self.add_roughness(
                    (px, cur_y),
                    sym_s,
                    angle_deg=0.0,
                    param="",
                    method=sym_method,
                    scale=sc,
                    size_pt=8.0,
                    is_code=bool(sym_s),
                )
                left_shelf_w = max(7.5 * sc, self._est_text_width_mm(sym_s, 8.0 * sc) + 1.8 * sc) if sym_s else 0.0
                x_left_right = px + 6.4 * sc * tan30 + left_shelf_w
                eq_x = x_left_right + 1.6 * sc
                self._text(eq_x, cur_y + 2.6 * scale, "=", size_pt=eq_pt, ha="left", va="center", zorder=9)
                rhs_x = eq_x + eq_w + h1_c * tan30 + 1.6 * sc
                self.add_roughness(
                    (rhs_x, cur_y),
                    rhs_a,
                    angle_deg=0.0,
                    param="Ra",
                    method=sym_method,
                    scale=sc,
                    size_pt=8.0,
                    second_text=rhs_b or None,
                )
                cur_y += h2_c + 3.8

    def _draw_gdt_glyph(self, cx: float, cy: float, size: float, symbol: str, rotation_deg: float = 0.0):
        """纯矢量绘制形位公差几何符号（同步写入 DXF 细实线），支持竖排逆时针旋转 90°，确保 100% 跨平台零方框乱码。"""
        s = symbol.lower().strip()
        r = size * 0.36
        lw_mm = 0.28
        rad = math.radians(rotation_deg)
        cos_a, sin_a = math.cos(rad), math.sin(rad)

        def rot(lx: float, ly: float) -> tuple[float, float]:
            return (cx + lx * cos_a - ly * sin_a, cy + lx * sin_a + ly * cos_a)

        def dline(lx0: float, ly0: float, lx1: float, ly1: float):
            self.draw_line(rot(lx0, ly0), rot(lx1, ly1), kind="thin", lw_mm=lw_mm, zorder=8)

        with self._dxf_layer("TEXT"):
            if s in ("concentricity", "同轴度", "◎"):
                self.draw_circle((cx, cy), r, kind="thin", lw_mm=lw_mm, zorder=8)
                self.draw_circle((cx, cy), r * 0.52, kind="thin", lw_mm=lw_mm, zorder=8)
            elif s in ("runout", "圆跳动", "↗"):
                x0, y0 = -r * 0.8, -r * 0.8
                x1, y1 = r * 0.8, r * 0.8
                p0, p1 = rot(x0, y0), rot(x1, y1)
                self.draw_line(p0, p1, kind="thin", lw_mm=lw_mm, zorder=8)
                self._draw_arrow(p1, (p1[0] - p0[0], p1[1] - p0[1]), length=2.0, half_w=0.45)
            elif s in ("total_runout", "全跳动", "↗↗", "⌰"):
                for dx in (-r * 0.48, r * 0.48):
                    x0, y0 = -r * 0.65 + dx, -r * 0.75
                    x1, y1 = r * 0.45 + dx, r * 0.75
                    p0, p1 = rot(x0, y0), rot(x1, y1)
                    self.draw_line(p0, p1, kind="thin", lw_mm=lw_mm, zorder=8)
                    self._draw_arrow(p1, (p1[0] - p0[0], p1[1] - p0[1]), length=1.7, half_w=0.38)
                dline(-r * 1.13, -r * 0.75, -r * 0.17, -r * 0.75)
            elif s in ("perpendicularity", "垂直度", "⊥"):
                dline(-r, -r * 0.8, r, -r * 0.8)
                dline(0.0, -r * 0.8, 0.0, r * 0.9)
            elif s in ("parallelism", "平行度", "//"):
                dline(-r * 0.7, -r * 0.8, -r * 0.1, r * 0.8)
                dline(r * 0.1, -r * 0.8, r * 0.7, r * 0.8)
            elif s in ("circularity", "圆度", "○"):
                self.draw_circle((cx, cy), r * 0.88, kind="thin", lw_mm=lw_mm, zorder=8)
            elif s in ("cylindricity", "圆柱度", "⌭", "/○/"):
                self.draw_circle((cx, cy), r * 0.68, kind="thin", lw_mm=lw_mm, zorder=8)
                dline(-r * 1.05, -r * 0.9, -r * 0.45, r * 0.9)
                dline(r * 0.45, -r * 0.9, r * 1.05, r * 0.9)
            elif s in ("symmetry", "对称度", "≡", "⌯"):
                for dy, half in [(0.0, r), (r * 0.62, r * 0.62), (-r * 0.62, r * 0.62)]:
                    dline(-half, dy, half, dy)
            elif s in ("flatness", "平面度", "▱"):
                pts = [rot(-r, -r * 0.5), rot(r * 0.4, -r * 0.5), rot(r, r * 0.5), rot(-r * 0.4, r * 0.5)]
                self.draw_polyline(pts, closed=True, kind="thin", lw_mm=lw_mm, zorder=8)
            elif s in ("straightness", "直线度", "—"):
                dline(-r, 0.0, r, 0.0)
            elif s in ("position", "位置度", "⌖"):
                self.draw_circle((cx, cy), r * 0.65, kind="thin", lw_mm=lw_mm, zorder=8)
                dline(-r, 0.0, r, 0.0)
                dline(0.0, -r, 0.0, r)
            elif s in ("profile_line", "线轮廓度", "⌒"):
                ac = rot(0.0, -r * 0.35)
                self.draw_arc(ac, r * 0.95, rotation_deg, 180.0 + rotation_deg, kind="thin", lw_mm=lw_mm, zorder=8)
            elif s in ("profile_surface", "面轮廓度", "⌓"):
                ac = rot(0.0, -r * 0.35)
                self.draw_arc(ac, r * 0.95, rotation_deg, 180.0 + rotation_deg, kind="thin", lw_mm=lw_mm, zorder=8)
                dline(-r * 0.95, -r * 0.35, r * 0.95, -r * 0.35)
            elif s in ("angularity", "倾斜度", "∠"):
                dline(-r * 0.85, -r * 0.7, r * 0.85, -r * 0.7)
                dline(-r * 0.85, -r * 0.7, r * 0.55, r * 0.85)
            else:
                self._text(cx, cy, symbol, size_pt=9.0, rotation=rotation_deg, zorder=8)

    def _draw_gdt_leader(
        self,
        bx: float,
        by: float,
        total_w: float,
        total_h: float,
        arrow_pt: Sequence[float] | None,
        elbow_pt: Sequence[float] | None,
        leader_mode: str = "auto",
        vertical: bool = False,
        row_h: float = 6.5,
    ):
        """
        按 GB/T 1182-2018 绘制形位公差框格指引线：
        - 水平框格（vertical=False）强制从左端面或右端面对应行中点水平引出至少一条短横线再折向箭头，严禁从框顶或框底引出；
        - 竖排框格（vertical=True）强制从底端或顶端中点竖直引出后再折弯，严禁从左右长侧边引出。
        """
        if arrow_pt is None:
            return
        ax_pt, ay_pt = float(arrow_pt[0]), float(arrow_pt[1])
        ex_pt = float(elbow_pt[0]) if elbow_pt is not None else None
        ey_pt = float(elbow_pt[1]) if elbow_pt is not None else None

        if not vertical:
            turn_x = ex_pt if ex_pt is not None else ax_pt
            start_x = bx if turn_x <= bx + 0.5 * total_w else (bx + total_w)
            # 多行水平框锚定至最靠近目标点的对应行侧壁中点，避免落入行间分隔缝
            if total_h > row_h + 0.5:
                start_y = (by + total_h - 0.5 * row_h) if ay_pt >= by + 0.5 * total_h else (by + 0.5 * row_h)
            else:
                start_y = by + 0.5 * total_h

            if ex_pt is not None and ey_pt is not None:
                is_diag_leg = abs(ax_pt - ex_pt) > 0.6 and abs(ay_pt - ey_pt) > 0.6
                if is_diag_leg:
                    if abs(ey_pt - start_y) <= 0.35:
                        self.draw_line((start_x, ey_pt), (ex_pt, ey_pt), kind="thin", zorder=6)
                    else:
                        mid_x = 0.5 * (start_x + ex_pt)
                        self.draw_line((start_x, start_y), (mid_x, start_y), kind="thin", zorder=6)
                        self.draw_line((mid_x, start_y), (mid_x, ey_pt), kind="thin", zorder=6)
                        self.draw_line((mid_x, ey_pt), (ex_pt, ey_pt), kind="thin", zorder=6)
                    self.draw_line((ex_pt, ey_pt), (ax_pt, ay_pt), kind="thin", zorder=6)
                    self._draw_arrow((ax_pt, ay_pt), (ax_pt - ex_pt, ay_pt - ey_pt))
                    return

                if abs(ay_pt - start_y) <= 0.45 and abs(ey_pt - start_y) <= 0.45:
                    self.draw_line((start_x, start_y), (ax_pt, start_y), kind="thin", zorder=6)
                    self._draw_arrow((ax_pt, start_y), (ax_pt - start_x, 0.0))
                    return

                if abs(ax_pt - ex_pt) <= 0.45:
                    # 标准 L 形：从侧壁水平引出至 ax_pt，再竖直折向 arrow_pt
                    self.draw_line((start_x, start_y), (ax_pt, start_y), kind="thin", zorder=6)
                    self.draw_line((ax_pt, start_y), (ax_pt, ay_pt), kind="thin", zorder=6)
                    self._draw_arrow((ax_pt, ay_pt), (0.0, ay_pt - start_y))
                    return

                # 通用正交拐折：保证离开框格的第一段为水平短横线
                self.draw_line((start_x, start_y), (ex_pt, start_y), kind="thin", zorder=6)
                if abs(ay_pt - start_y) > 0.3:
                    self.draw_line((ex_pt, start_y), (ex_pt, ay_pt), kind="thin", zorder=6)
                if abs(ax_pt - ex_pt) > 0.3:
                    self.draw_line((ex_pt, ay_pt), (ax_pt, ay_pt), kind="thin", zorder=6)
                    self._draw_arrow((ax_pt, ay_pt), (ax_pt - ex_pt, 0.0))
                else:
                    self._draw_arrow((ax_pt, ay_pt), (0.0, ay_pt - start_y))
                return

            if abs(ay_pt - start_y) <= 0.45:
                self.draw_line((start_x, start_y), (ax_pt, start_y), kind="thin", zorder=6)
                self._draw_arrow((ax_pt, start_y), (ax_pt - start_x, 0.0))
            elif abs(ax_pt - start_x) >= 1.5:
                self.draw_line((start_x, start_y), (ax_pt, start_y), kind="thin", zorder=6)
                self.draw_line((ax_pt, start_y), (ax_pt, ay_pt), kind="thin", zorder=6)
                self._draw_arrow((ax_pt, ay_pt), (0.0, ay_pt - start_y))
            else:
                # 兜底：保证至少向外延伸 4.2mm 水平短横线后再折弯
                sgn_out = -1.0 if start_x <= bx + 0.5 * total_w else 1.0
                stub_x = start_x + sgn_out * 4.2
                self.draw_line((start_x, start_y), (stub_x, start_y), kind="thin", zorder=6)
                self.draw_line((stub_x, start_y), (stub_x, ay_pt), kind="thin", zorder=6)
                self.draw_line((stub_x, ay_pt), (ax_pt, ay_pt), kind="thin", zorder=6)
                self._draw_arrow((ax_pt, ay_pt), (ax_pt - stub_x, 0.0))
            return

        # 竖排框格（vertical=True）：仅允许从底端或顶端中点引出
        turn_y = ey_pt if ey_pt is not None else ay_pt
        start_y = by if turn_y <= by + 0.5 * total_h else (by + total_h)
        if total_w > row_h + 0.5:
            start_x = (bx + total_w - 0.5 * row_h) if ax_pt >= bx + 0.5 * total_w else (bx + 0.5 * row_h)
        else:
            start_x = bx + 0.5 * total_w

        if ex_pt is not None and ey_pt is not None:
            is_diag_leg = abs(ax_pt - ex_pt) > 0.6 and abs(ay_pt - ey_pt) > 0.6
            if is_diag_leg:
                if abs(ex_pt - start_x) <= 0.35:
                    self.draw_line((ex_pt, start_y), (ex_pt, ey_pt), kind="thin", zorder=6)
                else:
                    mid_y = 0.5 * (start_y + ey_pt)
                    self.draw_line((start_x, start_y), (start_x, mid_y), kind="thin", zorder=6)
                    self.draw_line((start_x, mid_y), (ex_pt, mid_y), kind="thin", zorder=6)
                    self.draw_line((ex_pt, mid_y), (ex_pt, ey_pt), kind="thin", zorder=6)
                self.draw_line((ex_pt, ey_pt), (ax_pt, ay_pt), kind="thin", zorder=6)
                self._draw_arrow((ax_pt, ay_pt), (ax_pt - ex_pt, ay_pt - ey_pt))
                return
            if abs(ax_pt - start_x) <= 0.45:
                self.draw_line((start_x, start_y), (start_x, ay_pt), kind="thin", zorder=6)
                self._draw_arrow((start_x, ay_pt), (0.0, ay_pt - start_y))
                return
            self.draw_line((start_x, start_y), (start_x, ey_pt), kind="thin", zorder=6)
            self.draw_line((start_x, ey_pt), (ax_pt, ay_pt), kind="thin", zorder=6)
            self._draw_arrow((ax_pt, ay_pt), (ax_pt - start_x, ay_pt - ey_pt))
            return

        if abs(ax_pt - start_x) <= 0.45:
            self.draw_line((start_x, start_y), (start_x, ay_pt), kind="thin", zorder=6)
            self._draw_arrow((start_x, ay_pt), (0.0, ay_pt - start_y))
        elif abs(ay_pt - start_y) >= 1.5:
            self.draw_line((start_x, start_y), (start_x, ay_pt), kind="thin", zorder=6)
            self.draw_line((start_x, ay_pt), (ax_pt, ay_pt), kind="thin", zorder=6)
            self._draw_arrow((ax_pt, ay_pt), (ax_pt - start_x, 0.0))
        else:
            sgn_out = -1.0 if start_y <= by + 0.5 * total_h else 1.0
            stub_y = start_y + sgn_out * 4.0
            self.draw_line((start_x, start_y), (start_x, stub_y), kind="thin", zorder=6)
            self.draw_line((start_x, stub_y), (ax_pt, stub_y), kind="thin", zorder=6)
            self.draw_line((ax_pt, stub_y), (ax_pt, ay_pt), kind="thin", zorder=6)
            self._draw_arrow((ax_pt, ay_pt), (0.0, ay_pt - stub_y))

    @staticmethod
    def _split_gdt_modifier(text: str, explicit_mod: str | None = None) -> tuple[str, list[str]]:
        """分离形位公差/尺寸文本与其中的 Ⓜ/Ⓛ/Ⓔ/Ⓟ/Ⓡ 修正符（返回 (基础文字, 修正符列表)）。"""
        raw = str(text or "").strip()
        mod_map = {"Ⓜ": "M", "Ⓛ": "L", "Ⓔ": "E", "Ⓟ": "P", "Ⓡ": "R"}
        mods: list[str] = []
        cleaned_chars: list[str] = []
        for ch in raw:
            if ch in mod_map:
                m_ch = mod_map[ch]
                if m_ch not in mods:
                    mods.append(m_ch)
            else:
                cleaned_chars.append(ch)
        clean_txt = "".join(cleaned_chars).strip()
        if explicit_mod:
            for ch in str(explicit_mod).strip().upper():
                m_ch = mod_map.get(ch, ch)
                if m_ch in ("M", "L", "E", "P", "R") and m_ch not in mods:
                    mods.append(m_ch)
        return clean_txt, mods

    def _draw_circled_modifier(self, cx: float, cy: float, letter: str, radius: float = 1.65, rotation: float = 0.0):
        """用纯矢量圆圈与字形绘制 GD&T 修正符（Ⓜ/Ⓛ/Ⓔ/Ⓟ/Ⓡ），支持任意角度旋转，避免仿宋字体缺字乱码。"""
        rad = math.radians(rotation + 90.0)
        dx_off = -0.08 * math.cos(rad)
        dy_off = -0.08 * math.sin(rad)
        with self._dxf_layer("TEXT"):
            self.draw_circle((cx, cy), radius, kind="thin", lw_mm=0.22, zorder=9)
            self._text(cx + dx_off, cy + dy_off, str(letter).upper()[:1], size_pt=5.2, ha="center", va="center", rotation=rotation, zorder=9)

    def _measure_text_with_circled_mods(self, text: str, size_pt: float = 8.6) -> float:
        """估算包含矢量圆圈修正符（Ⓜ/Ⓛ/Ⓔ/Ⓟ/Ⓡ）的文本总长度（mm）。"""
        base_txt, mods = self._split_gdt_modifier(text)
        w = self._est_text_width_mm(base_txt, size_pt) if base_txt else 0.0
        if mods:
            mod_r = min(1.55, size_pt * 0.175)
            w += 0.9 + len(mods) * (mod_r * 2.0 + 0.5)
        return w

    def _render_text_with_circled_mods(
        self,
        x: float,
        y: float,
        text: str,
        size_pt: float = 8.6,
        ha: str = "left",
        va: str = "center",
        rotation: float = 0.0,
        zorder: float = 9.0,
        clear_bg: bool = False,
    ) -> float:
        """绘制支持末尾/内嵌矢量圆圈修正符（Ⓜ/Ⓛ/Ⓔ/Ⓟ/Ⓡ）的文本，消除字体缺字方框。"""
        base_txt, mods = self._split_gdt_modifier(text)
        if not mods:
            self._text(x, y, text, size_pt=size_pt, ha=ha, va=va, rotation=rotation, zorder=zorder, clear_bg=clear_bg)
            return self._est_text_width_mm(text, size_pt)

        mod_r = min(1.55, size_pt * 0.175)
        w_base = self._est_text_width_mm(base_txt, size_pt) if base_txt else 0.0
        gap = 0.8 if base_txt else 0.0
        mods_w = len(mods) * (mod_r * 2.0) + max(0, len(mods) - 1) * 0.5
        total_w = w_base + gap + mods_w

        rad_along = math.radians(rotation)
        rad_perp = math.radians(rotation + 90.0)
        ax_u, ay_u = math.cos(rad_along), math.sin(rad_along)
        tx_u, ty_u = math.cos(rad_perp), math.sin(rad_perp)

        x_start = -total_w * 0.5 if ha == "center" else (-total_w if ha == "right" else 0.0)
        h_mm = size_pt * 0.42
        y_center_off = (h_mm * 0.5) if va == "bottom" else (-h_mm * 0.5 if va == "top" else 0.0)

        if clear_bg:
            pad_x, pad_y = 0.65, 0.45
            y0_bg, y1_bg = y_center_off - h_mm * 0.5 - pad_y, y_center_off + h_mm * 0.5 + pad_y
            bg_local = [(x_start - pad_x, y0_bg), (x_start + total_w + pad_x, y0_bg), (x_start + total_w + pad_x, y1_bg), (x_start - pad_x, y1_bg)]
            bg_pts = [(x + lx * ax_u + ly * tx_u, y + lx * ay_u + ly * ty_u) for lx, ly in bg_local]
            self.ax.add_patch(Polygon(bg_pts, closed=True, facecolor="white", edgecolor="none", zorder=zorder - 0.5))

        if base_txt:
            bx_p = x + x_start * ax_u
            by_p = y + x_start * ay_u
            self._text(bx_p, by_p, base_txt, size_pt=size_pt, ha="left", va=va, rotation=rotation, zorder=zorder)

        cur = x_start + w_base + gap + mod_r
        for m_ch in mods:
            mx_p = x + cur * ax_u + y_center_off * tx_u
            my_p = y + cur * ay_u + y_center_off * ty_u
            self._draw_circled_modifier(mx_p, my_p, m_ch, radius=mod_r, rotation=rotation)
            cur += mod_r * 2.0 + 0.5
        return total_w

    def add_gdt_frame(
        self,
        box_origin: Sequence[float],
        symbol: str,
        tol_text: str,
        datums: Sequence[str] | None = None,
        arrow_pt: Sequence[float] | None = None,
        elbow_pt: Sequence[float] | None = None,
        diameter_prefix: bool = False,
        row_h: float = 6.5,
        leader_mode: str = "auto",
        modifier: str | None = None,
        extra_arrow_pts: Sequence[Sequence[float]] | None = None,
        top_roughness: str | None = None,
        top_roughness_param: str = "Ra",
        top_roughness_method: str = "remove",
        top_note: str | None = None,
        top_roughness_process_note: str | None = None,
        vertical: bool = False,
        bottom_note: str | None = None,
    ) -> tuple[float, float, float, float]:
        """绘制标准国标形位公差多格框，支持水平/自下而上竖排（vertical=True）、矢量 Ⓜ/Ⓛ/Ⓔ/Ⓟ/Ⓡ（含组合 ⓂⓇ）、多箭头、尺寸线共线引线、框顶要素数量 top_note、框底注解 bottom_note（如 'NC'）及框顶粗糙度。"""
        return self.add_gdt_frames(
            box_origin=box_origin,
            rows=[{
                "symbol": symbol,
                "tol_text": tol_text,
                "datums": datums,
                "diameter_prefix": diameter_prefix,
                "modifier": modifier,
            }],
            arrow_pt=arrow_pt,
            elbow_pt=elbow_pt,
            row_h=row_h,
            leader_mode=leader_mode,
            extra_arrow_pts=extra_arrow_pts,
            top_roughness=top_roughness,
            top_roughness_param=top_roughness_param,
            top_roughness_method=top_roughness_method,
            top_note=top_note,
            top_roughness_process_note=top_roughness_process_note,
            vertical=vertical,
            bottom_note=bottom_note,
        )

    def add_gdt_frames(
        self,
        box_origin: Sequence[float],
        rows: Sequence[dict],
        arrow_pt: Sequence[float] | None = None,
        elbow_pt: Sequence[float] | None = None,
        row_h: float = 6.5,
        leader_mode: str = "auto",
        extra_arrow_pts: Sequence[Sequence[float]] | None = None,
        top_roughness: str | None = None,
        top_roughness_param: str = "Ra",
        top_roughness_method: str = "remove",
        top_note: str | None = None,
        top_roughness_process_note: str | None = None,
        vertical: bool = False,
        bottom_note: str | None = None,
    ) -> tuple[float, float, float, float]:
        """
        绘制单行或双/多行叠放复合形位公差框格（GB/T 1182-2018），支持水平（左→右）与垂直（vertical=True，下→上，逆时针90°）布局、矢量 Ⓜ/Ⓛ/Ⓔ/Ⓟ/Ⓡ、多箭头共享引线、框顶/框底注记及框顶粗糙度。
        """
        bx, by = float(box_origin[0]), float(box_origin[1])
        row_list = list(rows)
        if not row_list:
            return (bx, by, bx, by)

        mod_r = min(1.65, row_h * 0.27)
        row_specs = []
        max_len = 0.0
        for r in row_list:
            base_tol, tol_mods = self._split_gdt_modifier(str(r.get("tol_text", "")), r.get("modifier"))
            d_pref = bool(r.get("diameter_prefix", False))
            val_str = f"Φ{base_tol}" if (d_pref and not base_tol.startswith("Φ")) else base_tol
            mod_gap = (len(tol_mods) * (mod_r * 2.0 + 0.6) + 1.0) if tol_mods else 0.0
            w_sym = row_h
            w_tol = max(12.0, self._est_text_width_mm(val_str, 8.8) + 4.5 + mod_gap)
            d_parsed = [self._split_gdt_modifier(str(d)) for d in (r.get("datums") or [])]
            w_datums = [
                max(row_h, self._est_text_width_mm(d_txt, 8.8) + 3.2 + ((len(d_mods) * (mod_r * 2.0 + 0.6) + 0.8) if d_mods else 0.0))
                for d_txt, d_mods in d_parsed
            ]
            rw = w_sym + w_tol + sum(w_datums)
            max_len = max(max_len, rw)
            row_specs.append((str(r.get("symbol", "")), val_str, tol_mods, d_parsed, w_sym, w_tol, w_datums))

        # 框格防压引线自动避让与行中心精准对齐（在绘制任何矩形/文字之前计算最终 bx, by）
        total_w = row_h * len(row_specs) if vertical else max_len
        total_h = max_len if vertical else row_h * len(row_specs)
        if arrow_pt is not None:
            ax_t, ay_t = float(arrow_pt[0]), float(arrow_pt[1])
            ex_t = float(elbow_pt[0]) if elbow_pt is not None else ax_t
            ey_t = float(elbow_pt[1]) if elbow_pt is not None else ay_t
            if not vertical:
                min_stub = 4.2
                # 若引线垂直转折 X 落入框格水平覆盖区（含短横线余量），自动向右平移框格使引线从左侧面水平引出
                if bx - min_stub < ex_t < bx + total_w + min_stub:
                    cand_right = ex_t + min_stub
                    if cand_right + total_w <= self.inner_rect[2] - 2.0:
                        bx = cand_right
                    else:
                        bx = max(self.inner_rect[0] + 2.0, ex_t - min_stub - total_w)
                # 若存在斜向/法向肘点且与对应行中心接近，微调 by 使水平短横线绝对水平无斜拉
                if elbow_pt is not None and abs(ax_t - ex_t) > 0.6 and abs(ay_t - ey_t) > 0.6:
                    target_cy = (by + total_h - 0.5 * row_h) if (total_h > row_h + 0.5 and ay_t >= by + 0.5 * total_h) else (by + 0.5 * row_h)
                    if abs(ey_t - target_cy) <= 12.0:
                        by += ey_t - target_cy
            else:
                min_stub = 4.0
                if by - min_stub < ey_t < by + total_h + min_stub:
                    cand_down = ey_t - min_stub - total_h
                    if cand_down >= self.inner_rect[1] + 2.0:
                        by = cand_down
                    else:
                        by = min(self.inner_rect[3] - 2.0 - total_h, ey_t + min_stub)

        with self._dxf_layer("TEXT"):
            if not vertical:
                for idx, (sym, val_str, tol_mods, d_parsed, w_sym, w_tol, w_datums) in enumerate(row_specs):
                    ry = by + (len(row_specs) - 1 - idx) * row_h
                    rw = w_sym + w_tol + sum(w_datums)
                    if rw < max_len:
                        if w_datums:
                            w_datums[-1] += max_len - rw
                        else:
                            w_tol += max_len - rw
                    self._draw_dxf_rect(bx, ry, max_len, row_h, lw_mm=0.28, layer="TEXT", fill=True, zorder=7)
                    cur_x = bx + w_sym
                    self.draw_line((cur_x, ry), (cur_x, ry + row_h), kind="thin", lw_mm=0.28, zorder=8)
                    self._draw_gdt_glyph(bx + w_sym * 0.5, ry + row_h * 0.5, row_h, sym, rotation_deg=0.0)

                    def _draw_h_cell(cx_left: float, cell_w: float, txt: str, mod_chars: list[str], pad_l: float, _ry: float = ry) -> None:
                        if mod_chars:
                            tw = self._est_text_width_mm(txt, 8.8)
                            mods_total_w = len(mod_chars) * (mod_r * 2.0) + max(0, len(mod_chars) - 1) * 0.5
                            block_w = tw + 1.0 + mods_total_w
                            start_tx = cx_left + max(pad_l, 0.5 * (cell_w - block_w))
                            self._text(start_tx + tw * 0.5, _ry + row_h * 0.5, txt, size_pt=8.8, zorder=9)
                            mx_c = start_tx + tw + 1.0 + mod_r
                            for m_ch in mod_chars:
                                self._draw_circled_modifier(mx_c, _ry + row_h * 0.5, m_ch, radius=mod_r, rotation=0.0)
                                mx_c += mod_r * 2.0 + 0.5
                        else:
                            self._text(cx_left + cell_w * 0.5, _ry + row_h * 0.5, txt, size_pt=8.8, zorder=9)

                    _draw_h_cell(cur_x, w_tol, val_str, tol_mods, 1.8)
                    cur_x += w_tol
                    for (d_txt, d_mods), dw in zip(d_parsed, w_datums):
                        self.draw_line((cur_x, ry), (cur_x, ry + row_h), kind="thin", lw_mm=0.28, zorder=8)
                        _draw_h_cell(cur_x, dw, d_txt, d_mods, 1.4)
                        cur_x += dw
            else:
                for idx, (sym, val_str, tol_mods, d_parsed, w_sym, w_tol, w_datums) in enumerate(row_specs):
                    rx = bx + idx * row_h
                    rw = w_sym + w_tol + sum(w_datums)
                    if rw < max_len:
                        if w_datums:
                            w_datums[-1] += max_len - rw
                        else:
                            w_tol += max_len - rw
                    self._draw_dxf_rect(rx, by, row_h, max_len, lw_mm=0.28, layer="TEXT", fill=True, zorder=7)
                    cur_y = by + w_sym
                    self.draw_line((rx, cur_y), (rx + row_h, cur_y), kind="thin", lw_mm=0.28, zorder=8)
                    self._draw_gdt_glyph(rx + row_h * 0.5, by + w_sym * 0.5, row_h, sym, rotation_deg=90.0)

                    def _draw_v_cell(cy_bot: float, cell_h: float, txt: str, mod_chars: list[str], pad_b: float, _rx: float = rx) -> None:
                        if mod_chars:
                            tw = self._est_text_width_mm(txt, 8.8)
                            mods_total_w = len(mod_chars) * (mod_r * 2.0) + max(0, len(mod_chars) - 1) * 0.5
                            block_h = tw + 1.0 + mods_total_w
                            start_ty = cy_bot + max(pad_b, 0.5 * (cell_h - block_h))
                            self._text(_rx + row_h * 0.5, start_ty + tw * 0.5, txt, size_pt=8.8, rotation=90.0, zorder=9)
                            my_c = start_ty + tw + 1.0 + mod_r
                            for m_ch in mod_chars:
                                self._draw_circled_modifier(_rx + row_h * 0.5, my_c, m_ch, radius=mod_r, rotation=90.0)
                                my_c += mod_r * 2.0 + 0.5
                        else:
                            self._text(_rx + row_h * 0.5, cy_bot + cell_h * 0.5, txt, size_pt=8.8, rotation=90.0, zorder=9)

                    _draw_v_cell(cur_y, w_tol, val_str, tol_mods, 1.8)
                    cur_y += w_tol
                    for (d_txt, d_mods), dw in zip(d_parsed, w_datums):
                        self.draw_line((rx, cur_y), (rx + row_h, cur_y), kind="thin", lw_mm=0.28, zorder=8)
                        _draw_v_cell(cur_y, dw, d_txt, d_mods, 1.4)
                        cur_y += dw

            self._draw_gdt_leader(bx, by, total_w, total_h, arrow_pt, elbow_pt, leader_mode=leader_mode, vertical=vertical, row_h=row_h)
            for ex_pt in (extra_arrow_pts or []):
                self._draw_gdt_leader(bx, by, total_w, total_h, ex_pt, None, leader_mode=leader_mode, vertical=vertical, row_h=row_h)

        note_str = str(top_note or "").strip()
        if note_str:
            self._render_text_with_circled_mods(bx + 0.4, by + total_h + 1.0, note_str, size_pt=8.2, ha="left", va="bottom", rotation=0.0, zorder=9.0)
        b_note_str = str(bottom_note or "").strip()
        if b_note_str:
            self._render_text_with_circled_mods(bx + total_w * 0.5, by - 1.0, b_note_str, size_pt=8.2, ha="center", va="top", rotation=0.0, zorder=9.0)
        if top_roughness:
            r_x = bx + row_h * 0.55 + (self._measure_text_with_circled_mods(note_str, 8.2) + 2.5 if note_str else 0.0)
            self.add_roughness(
                (r_x, by + total_h),
                top_roughness,
                angle_deg=0.0,
                param=top_roughness_param,
                method=top_roughness_method,
                scale=0.92,
                size_pt=7.8,
                process_note=top_roughness_process_note,
            )
        return (bx, by, bx + total_w, by + total_h)

    def add_datum_symbol(
        self,
        pt: Sequence[float],
        letter: str,
        direction: str = "down",
        stem_len: float = 5.5,
        base_flush: bool = True,
    ):
        """
        按 GB/T 1182 绘制涂黑基准三角形 + 细连线 + 字母方框（direction: down/up/left/right）。
        - base_flush=True（默认，符合现行 GB/T 1182-2018）：涂黑三角形底边平贴基准要素，顶角引向方框。
        """
        x, y = float(pt[0]), float(pt[1])
        vec_map = {
            "down": (0.0, -1.0),
            "up": (0.0, 1.0),
            "left": (-1.0, 0.0),
            "right": (1.0, 0.0),
        }
        ux, uy = vec_map.get(direction, (0.0, -1.0))
        nx, ny = -uy, ux

        tri_h = 2.6
        tri_half = 1.7
        if base_flush:
            tri_pts = [
                (x + nx * tri_half, y + ny * tri_half),
                (x - nx * tri_half, y - ny * tri_half),
                (x + ux * tri_h, y + uy * tri_h),
            ]
        else:
            tri_pts = [
                (x, y),
                (x + ux * tri_h + nx * tri_half, y + uy * tri_h + ny * tri_half),
                (x + ux * tri_h - nx * tri_half, y + uy * tri_h - ny * tri_half),
            ]
        with self._dxf_layer("TEXT"):
            tri = Polygon(tri_pts, closed=True, facecolor="black", edgecolor="black", linewidth=0.2, zorder=7)
            self.ax.add_patch(tri)
            self._emit_dxf("solid_poly", points=tri_pts, layer="TEXT")

            box_size = 5.5
            stem_end = (x + ux * (tri_h + stem_len), y + uy * (tri_h + stem_len))
            self.draw_line((x + ux * tri_h, y + uy * tri_h), stem_end, kind="thin", zorder=7)
            cx = stem_end[0] + ux * (box_size * 0.5)
            cy = stem_end[1] + uy * (box_size * 0.5)
            self.ax.add_patch(
                Rectangle(
                    (cx - box_size * 0.5, cy - box_size * 0.5),
                    box_size,
                    box_size,
                    fill=True,
                    facecolor="white",
                    edgecolor="black",
                    linewidth=_mm_lw(0.28),
                    zorder=7,
                )
            )
            self._emit_dxf(
                "lwpolyline",
                points=[
                    (cx - box_size * 0.5, cy - box_size * 0.5),
                    (cx + box_size * 0.5, cy - box_size * 0.5),
                    (cx + box_size * 0.5, cy + box_size * 0.5),
                    (cx - box_size * 0.5, cy + box_size * 0.5),
                ],
                closed=True,
                layer="TEXT",
            )
            self._text(cx, cy, letter, size_pt=9.0, weight="bold", zorder=9)

    def add_section_cut(
        self,
        p1: Sequence[float],
        p2: Sequence[float],
        label: str = "A",
        arrow_side: str = "left",
        cut_len: float = 6.0,
        arrow_len: float = 7.0,
        turns: Sequence[Sequence[float]] | None = None,
        draw_trace: bool = False,
        end_arrow_side: str | None = None,
        label_turns: bool = False,
    ):
        """
        绘制国标剖切符号（GB/T 4458.6-2002 / GB/T 17452）：
        - 方向语义按绝对屏幕方向校准：竖直线传 'left'/'right' 恒指向屏幕左/右，水平线传 'up'/'down' 恒指向屏幕上/下，
          与 p1/p2 传点顺序无关；
        - 支持旋转剖两端独立投射方向（end_arrow_side）及阶梯剖转折外角加注大写字母（label_turns=True）。
        """
        x1, y1 = float(p1[0]), float(p1[1])
        x2, y2 = float(p2[0]), float(p2[1])
        pts = [(x1, y1)] + [(float(t[0]), float(t[1])) for t in (turns or [])] + [(x2, y2)]

        if draw_trace and len(pts) >= 2:
            for k in range(len(pts) - 1):
                self.draw_line(pts[k], pts[k + 1], kind="center", lw_mm=0.22, zorder=5.5)

        def unit_vec(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float] | None:
            dx, dy = b[0] - a[0], b[1] - a[1]
            L = math.hypot(dx, dy)
            return (dx / L, dy / L) if L >= 1e-6 else None

        u_start = unit_vec(pts[0], pts[1])
        u_end = unit_vec(pts[-2], pts[-1])
        if u_start is None or u_end is None:
            return

        def normal_of(u: tuple[float, float], side_str: str) -> tuple[float, float]:
            cands = ((-u[1], u[0]), (u[1], -u[0]))
            s = (side_str or "left").lower().strip()
            if s in ("left", "screen_left"):
                return min(cands, key=lambda v: v[0]) if abs(cands[0][0] - cands[1][0]) > 1e-4 else (-u[1], u[0])
            if s in ("right", "screen_right"):
                return max(cands, key=lambda v: v[0]) if abs(cands[0][0] - cands[1][0]) > 1e-4 else (u[1], -u[0])
            if s in ("up", "screen_up"):
                return max(cands, key=lambda v: v[1]) if abs(cands[0][1] - cands[1][1]) > 1e-4 else (-u[1], u[0])
            if s in ("down", "screen_down"):
                return min(cands, key=lambda v: v[1]) if abs(cands[0][1] - cands[1][1]) > 1e-4 else (u[1], -u[0])
            return cands[0]

        n_start = normal_of(u_start, arrow_side)
        n_end = normal_of(u_end, end_arrow_side or arrow_side)

        # 起止端粗短画 + 外端 L 形投射箭头 + 大写字母
        for end_pt, along_out, n_vec in [
            (pts[0], (-u_start[0], -u_start[1]), n_start),
            (pts[-1], (u_end[0], u_end[1]), n_end),
        ]:
            c_out = (end_pt[0] + along_out[0] * cut_len, end_pt[1] + along_out[1] * cut_len)
            self.draw_line(end_pt, c_out, kind="visible", lw_mm=0.9, zorder=6)
            arr_tip = (c_out[0] + n_vec[0] * arrow_len, c_out[1] + n_vec[1] * arrow_len)
            self.draw_line(c_out, arr_tip, kind="thin", zorder=6)
            self._draw_arrow(arr_tip, n_vec, length=3.2, half_w=0.6)
            lbl_pt = (
                arr_tip[0] + n_vec[0] * 3.0 + along_out[0] * 0.6,
                arr_tip[1] + n_vec[1] * 3.0 + along_out[1] * 0.6,
            )
            self._text(lbl_pt[0], lbl_pt[1], label, size_pt=10.5, weight="bold", zorder=9)

        # 转折处 L 形粗短画（阶梯剖/旋转剖）及可选转折字母
        turn_len = 4.5
        for idx in range(1, len(pts) - 1):
            tp = pts[idx]
            u_in = unit_vec(pts[idx - 1], tp)
            u_out = unit_vec(tp, pts[idx + 1])
            if u_in is not None:
                self.draw_line(tp, (tp[0] - u_in[0] * turn_len, tp[1] - u_in[1] * turn_len), kind="visible", lw_mm=0.9, zorder=6)
            if u_out is not None:
                self.draw_line(tp, (tp[0] + u_out[0] * turn_len, tp[1] + u_out[1] * turn_len), kind="visible", lw_mm=0.9, zorder=6)
            if label_turns and u_in is not None and u_out is not None:
                bis_x = u_out[0] - u_in[0]
                bis_y = u_out[1] - u_in[1]
                bn = math.hypot(bis_x, bis_y)
                if bn > 1e-4:
                    self._text(tp[0] - (bis_x / bn) * 3.6, tp[1] - (bis_y / bn) * 3.6, label, size_pt=9.5, weight="bold", zorder=9)

    def add_view_arrow(
        self,
        tip_pt: Sequence[float],
        direction: Sequence[float],
        label: str = "B",
        arrow_len: float = 9.0,
        size_pt: float = 10.5,
    ):
        """绘制 GB/T 4458.1 向视图投射方向单箭头与正立大写字母（如 B、C、D、G 向）。"""
        tx, ty = float(tip_pt[0]), float(tip_pt[1])
        dx, dy = float(direction[0]), float(direction[1])
        norm = math.hypot(dx, dy)
        if norm < 1e-6:
            return
        ux, uy = dx / norm, dy / norm
        tail_pt = (tx - ux * arrow_len, ty - uy * arrow_len)
        self.draw_line(tail_pt, (tx, ty), kind="thin", lw_mm=0.28, zorder=6)
        self._draw_arrow((tx, ty), (ux, uy), length=3.4, half_w=0.62)
        lbl_pt = (tail_pt[0] - ux * 3.0, tail_pt[1] - uy * 3.0)
        self._text(lbl_pt[0], lbl_pt[1], label, size_pt=size_pt, weight="bold", zorder=9)

    def add_detail_view_call(
        self,
        center: Sequence[float],
        radius: float,
        label: str | None = "Ⅰ",
        angle_deg: float = 135.0,
        leader_len: float = 12.0,
        shelf_len: float = 6.0,
        size_pt: float = 10.0,
    ):
        """
        按 GB/T 4458.1-2002 第 5.7.2 条绘制局部放大图圈出框与引出标号：
        - 多个放大部位时传入罗马数字（如 'Ⅰ'）：细实线圆圈 + 指引线 + 水平横线 + 罗马数字；
        - 仅有一个放大部位时传入 label=None/''：按国标省略罗马数字，仅画细实线圆圈。
        """
        cx, cy = float(center[0]), float(center[1])
        self.draw_circle((cx, cy), radius, kind="thin", zorder=6)
        lbl_str = str(label or "").strip()
        if not lbl_str:
            return
        rad = math.radians(angle_deg)
        ux, uy = math.cos(rad), math.sin(rad)
        p_arc = (cx + ux * radius, cy + uy * radius)
        p_elbow = (p_arc[0] + ux * leader_len, p_arc[1] + uy * leader_len)
        dx = 1.0 if p_elbow[0] >= cx else -1.0
        p_shelf = (p_elbow[0] + dx * shelf_len, p_elbow[1])
        self.draw_line(p_arc, p_elbow, kind="thin", zorder=6)
        self.draw_line(p_elbow, p_shelf, kind="thin", zorder=6)
        self._text((p_elbow[0] + p_shelf[0]) * 0.5, p_elbow[1] + 1.8, lbl_str, size_pt=size_pt, ha="center", va="center", zorder=9)

    def add_detail_view_label(
        self,
        pos: Sequence[float],
        roman: str | None = "Ⅰ",
        scale_text: str = "2:1",
        size_pt: float = 10.5,
    ):
        """
        按 GB/T 4458.1-2002 在局部放大图或异比例剖视图正上方绘制标号与比例：
        - roman 非空（多放大图 'Ⅰ' 或异比例剖视 'D—D'）：上方标号，中间细实线横线，下方比例（无括号）；
        - roman 为空/None（单一局部放大图）：按国标省略罗马数字与分式横线，仅注比例（如 '4:1'）。
        """
        px, py = float(pos[0]), float(pos[1])
        rom_str = str(roman or "").strip()
        if not rom_str:
            self._text(px, py, scale_text, size_pt=size_pt, ha="center", va="center", zorder=9)
            return
        line_w = max(10.0, max(self._est_text_width_mm(rom_str, size_pt), self._est_text_width_mm(scale_text, size_pt)) + 3.5)
        self.draw_line((px - line_w * 0.5, py), (px + line_w * 0.5, py), kind="thin", zorder=8)
        self._text(px, py + 1.2, rom_str, size_pt=size_pt, weight="bold", ha="center", va="bottom", zorder=9)
        self._text(px, py - 1.2, scale_text, size_pt=size_pt * 0.92, ha="center", va="top", zorder=9)

    def add_view_label(
        self,
        pos: Sequence[float],
        text: str,
        size_pt: float = 11.0,
        rotated: str | None = None,
    ):
        """绘制视图名称，如 'A—A'、'B 向'；当 rotated='cw'/'ccw' 时在右侧紧邻绘制 GB/T 4458.6-2002 旋转符号。"""
        px, py = float(pos[0]), float(pos[1])
        self._text(px, py, text, size_pt=size_pt, weight="bold", ha="center", va="center", zorder=9)
        rot_mode = (rotated or "").lower().strip()
        if rot_mode in ("cw", "ccw"):
            w_txt = self._est_text_width_mm(text, size_pt)
            r_rot = 2.6
            rcx = px + 0.5 * w_txt + r_rot + 1.8
            rcy = py
            if rot_mode == "cw":
                self.draw_arc((rcx, rcy), r_rot, -40.0, 210.0, kind="thin", lw_mm=0.25, zorder=9)
                tip_rad = math.radians(-40.0)
                tip = (rcx + r_rot * math.cos(tip_rad), rcy + r_rot * math.sin(tip_rad))
                dir_v = (math.sin(tip_rad), -math.cos(tip_rad))
            else:
                self.draw_arc((rcx, rcy), r_rot, -30.0, 220.0, kind="thin", lw_mm=0.25, zorder=9)
                tip_rad = math.radians(220.0)
                tip = (rcx + r_rot * math.cos(tip_rad), rcy + r_rot * math.sin(tip_rad))
                dir_v = (-math.sin(tip_rad), math.cos(tip_rad))
            self._draw_arrow(tip, dir_v, length=2.2, half_w=0.52)

    def add_tech_requirements(
        self,
        pos: Sequence[float],
        lines: Iterable[str],
        title: str = "技术要求",
        line_gap: float = 5.2,
        size_pt: float = 8.8,
        max_width_mm: float | None = None,
    ):
        """在指定坐标（左上角锚点）排版“技术要求”及逐条编号内容，支持自动编号去重与可选自动折行。"""
        x, y = float(pos[0]), float(pos[1])
        self._text(x, y, title, size_pt=size_pt + 1.5, weight="bold", ha="left", va="top", zorder=9)
        cur_y = y - line_gap * 1.35

        def wrap_text(txt: str, width_mm: float) -> list[str]:
            if self._est_text_width_mm(txt, size_pt) <= width_mm:
                return [txt]
            chunks: list[str] = []
            buf = ""
            indent = "   "
            first = True
            for ch in txt:
                cand = buf + ch
                if self._est_text_width_mm(cand, size_pt) > width_mm and buf:
                    chunks.append(buf)
                    buf = indent + ch if first else indent + ch
                    first = False
                else:
                    buf = cand
            if buf:
                chunks.append(buf)
            return chunks

        for idx, line in enumerate(lines, start=1):
            stripped = line.lstrip()
            if re.match(r"^\d+\.\s*", stripped):
                txt = line
            else:
                txt = f"{idx}. {line}"
            sub_lines = wrap_text(txt, max_width_mm) if max_width_mm else [txt]
            for s_idx, sub in enumerate(sub_lines):
                self._text(x, cur_y, sub, size_pt=size_pt, ha="left", va="top", zorder=9)
                cur_y -= line_gap * (0.92 if s_idx > 0 else 1.0)

    # ------------------------------------------------------------------
    # 5. 门面方法（统一动态绑定至 gb_tables / gb_templates）
    # ------------------------------------------------------------------
    def lookup_iso_tol(self, zone: str, d_mm: float):
        if __package__:
            from . import gb_templates
        else:
            import gb_templates
        return gb_templates.lookup_iso_tol(zone, d_mm)

    # ------------------------------------------------------------------
    # 6. 同构 DXF / DWG / PDF / PNG 导出与自动国标审图
    # ------------------------------------------------------------------
    def export_dxf(self, dxf_path: str) -> str:
        """
        将当前画布记录的所有几何、文字、图框与标注同构导出为严格分层的国标 DXF (R2010)，
        生成真实 DIMENSION 实体与仿宋字体样式，完全兼容 AutoCAD 及无头审图工具。
        """
        from ezdxf.enums import TextEntityAlignment

        doc = ezdxf.new("R2010", setup=True)
        doc.header["$INSUNITS"] = 4  # 毫米
        msp = doc.modelspace()

        # 注册国标仿宋文字样式与精简尺寸样式
        if "GB_FANGSONG" not in doc.styles:
            doc.styles.add("GB_FANGSONG", font="simfang.ttf")
        if "GB_DIM" not in doc.dimstyles:
            doc.dimstyles.new(
                "GB_DIM",
                dxfattribs={
                    "dimtxt": 3.2,
                    "dimasz": 3.0,
                    "dimexe": 2.0,
                    "dimexo": 0.8,
                    "dimgap": 1.0,
                    "dimtxsty": "GB_FANGSONG",
                    "dimtad": 1,
                    "dimtih": 0,
                    "dimtoh": 0,
                },
            )

        layer_specs = {
            "FRAME": (7, "CONTINUOUS", 70),
            "TITLEBLOCK": (7, "CONTINUOUS", 50),
            "OUTLINE": (7, "CONTINUOUS", 50),
            "THIN": (3, "CONTINUOUS", 25),
            "HATCH": (8, "CONTINUOUS", 18),
            "CENTER": (1, "CENTER", 20),
            "HIDDEN": (4, "DASHED", 25),
            "PHANTOM": (6, "PHANTOM", 20),
            "DIM": (2, "CONTINUOUS", 25),
            "TEXT": (7, "CONTINUOUS", 25),
        }
        for lname, (aci, ltype, lw) in layer_specs.items():
            eff_lt = ltype if ltype in doc.linetypes else "CONTINUOUS"
            if lname not in doc.layers:
                doc.layers.add(lname, color=aci, linetype=eff_lt, lineweight=lw)

        align_map = {
            ("left", "bottom"): TextEntityAlignment.BOTTOM_LEFT,
            ("center", "bottom"): TextEntityAlignment.BOTTOM_CENTER,
            ("right", "bottom"): TextEntityAlignment.BOTTOM_RIGHT,
            ("left", "center"): TextEntityAlignment.MIDDLE_LEFT,
            ("center", "center"): TextEntityAlignment.MIDDLE_CENTER,
            ("right", "center"): TextEntityAlignment.MIDDLE_RIGHT,
            ("left", "top"): TextEntityAlignment.TOP_LEFT,
            ("center", "top"): TextEntityAlignment.TOP_CENTER,
            ("right", "top"): TextEntityAlignment.TOP_RIGHT,
        }

        for rec in self._dxf_records:
            rtype = rec["type"]
            layer = rec.get("layer", "OUTLINE")
            if layer not in doc.layers:
                doc.layers.add(layer, color=7, linetype="CONTINUOUS", lineweight=25)

            if rtype == "line":
                p1, p2 = rec["p1"], rec["p2"]
                if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) >= 1e-4:
                    msp.add_line(p1, p2, dxfattribs={"layer": layer})
            elif rtype == "lwpolyline":
                pts = rec["points"]
                if len(pts) >= 2:
                    msp.add_lwpolyline(pts, close=bool(rec.get("closed", False)), dxfattribs={"layer": layer})
            elif rtype == "circle":
                if rec["radius"] > 1e-4:
                    msp.add_circle(rec["center"], rec["radius"], dxfattribs={"layer": layer})
            elif rtype == "arc":
                if rec["radius"] > 1e-4:
                    msp.add_arc(rec["center"], rec["radius"], rec["start_angle"], rec["end_angle"], dxfattribs={"layer": layer})
            elif rtype == "solid_poly":
                pts = rec["points"]
                if len(pts) >= 3:
                    hatch = msp.add_hatch(dxfattribs={"layer": layer})
                    hatch.set_solid_fill(color=7)
                    hatch.paths.add_polyline_path(pts, is_closed=True)
            elif rtype == "text":
                t_str = rec["text"]
                if not t_str.strip():
                    continue
                align = align_map.get((rec.get("ha", "center"), rec.get("va", "center")), TextEntityAlignment.MIDDLE_CENTER)
                txt_ent = msp.add_text(
                    t_str,
                    height=max(1.5, float(rec.get("height_mm", 3.2))),
                    dxfattribs={
                        "layer": layer,
                        "style": "GB_FANGSONG",
                        "rotation": float(rec.get("rotation", 0.0)),
                    },
                )
                txt_ent.set_placement((rec["x"], rec["y"]), align=align)
            elif rtype == "dim_linear":
                p1, p2 = rec["p1"], rec["p2"]
                if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) >= 1e-4:
                    ov = rec.get("text_override") or "<>"
                    try:
                        dim = msp.add_linear_dim(
                            base=rec["dim_pt"],
                            p1=p1,
                            p2=p2,
                            angle=float(rec.get("angle", 0.0)),
                            text=ov,
                            dimstyle="GB_DIM",
                            dxfattribs={"layer": "DIM"},
                        )
                        dim.render()
                    except Exception:
                        pass
            elif rtype == "dim_diameter":
                try:
                    ov = rec.get("text_override") or "<>"
                    dim = msp.add_diameter_dim(
                        center=rec["center"],
                        radius=rec["radius"],
                        angle=45.0,
                        text=ov,
                        dimstyle="GB_DIM",
                        dxfattribs={"layer": "DIM"},
                    )
                    dim.render()
                except Exception:
                    pass
            elif rtype == "dim_radius":
                try:
                    ov = rec.get("text_override") or "<>"
                    dim = msp.add_radius_dim(
                        center=rec["center"],
                        radius=rec["radius"],
                        angle=45.0,
                        text=ov,
                        dimstyle="GB_DIM",
                        dxfattribs={"layer": "DIM"},
                    )
                    dim.render()
                except Exception:
                    pass
            elif rtype == "dim_angular":
                try:
                    ov = rec.get("text_override") or "<>"
                    dim = msp.add_angular_dim_2l(
                        base=rec["arc_pt"],
                        line1=(rec["vertex"], rec["p1"]),
                        line2=(rec["vertex"], rec["p2"]),
                        text=ov,
                        dimstyle="GB_DIM",
                        dxfattribs={"layer": "DIM"},
                    )
                    dim.render()
                except Exception:
                    pass

        out = Path(dxf_path).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        doc.saveas(str(out))
        return str(out)

    def export_dwg(
        self,
        dwg_path: str,
        keep_dxf: bool = True,
        dxf_path: str | None = None,
        skip_dxf_export: bool = False,
    ) -> dict:
        """先导出同构分层国标 DXF（或复用已导出的 DXF），再调用无头桥接器尝试转为原生 .dwg。"""
        if __package__:
            from . import dxf_to_dwg
        else:
            import dxf_to_dwg

        dwg_out = Path(dwg_path).resolve()
        eff_dxf = Path(dxf_path).resolve() if dxf_path else dwg_out.with_suffix(".dxf")
        if not (skip_dxf_export and eff_dxf.is_file()):
            self.export_dxf(str(eff_dxf))
        conv = dxf_to_dwg.convert_dxf_to_dwg(str(eff_dxf), str(dwg_out))
        if not keep_dxf and conv.get("status") == "ok" and eff_dxf.exists():
            try:
                eff_dxf.unlink()
            except Exception:
                pass
        return conv

    def save(
        self,
        pdf_path: str,
        png_path: str | None = None,
        dpi: int = 300,
        audit: bool = False,
        audit_png: str | None = None,
        audit_lang: str = "zh",
        dxf_path: str | None = None,
        dwg_path: str | None = None,
    ) -> dict:
        """导出无限缩放矢量 PDF、高清 PNG、可选同构 DXF/DWG；audit=True 时自动执行国标审图碰撞检测。"""
        pdf_out = Path(pdf_path).resolve()
        pdf_out.parent.mkdir(parents=True, exist_ok=True)
        self.fig.savefig(str(pdf_out), format="pdf", dpi=dpi)

        png_out = None
        if png_path:
            png_out = Path(png_path).resolve()
            png_out.parent.mkdir(parents=True, exist_ok=True)
            self.fig.savefig(str(png_out), format="png", dpi=dpi)

        dxf_out = self.export_dxf(dxf_path) if dxf_path else None
        dwg_res = (
            self.export_dwg(
                dwg_path,
                keep_dxf=True,
                dxf_path=dxf_out,
                skip_dxf_export=bool(dxf_out),
            )
            if dwg_path
            else None
        )

        plt.close(self.fig)
        result = {
            "pdf": str(pdf_out),
            "png": str(png_out) if png_out else None,
            "dxf": dxf_out,
            "dwg": dwg_res,
        }
        if audit:
            if __package__:
                from . import gb_audit
            else:
                import gb_audit
            rep = gb_audit.audit_pdf(str(pdf_out))
            if audit_png:
                gb_audit.render_audit_overlay(str(pdf_out), rep, audit_png, lang=audit_lang)
                rep["audit_png"] = str(Path(audit_png).resolve())
            result["audit"] = rep
        return result


def _bind_sheet_facades() -> None:
    """将 gb_tables / gb_templates 的表格、模板与查表函数批量挂载为 GBDrawingSheet 门面方法。"""
    import importlib

    facade_groups = (
        ("gb_tables", (
            "draw_gear_param_table",
            "draw_generic_table",
            "draw_hole_table",
            "draw_parts_list",
            "add_part_number",
            "draw_part_numbers",
            "add_group_part_numbers",
        )),
        ("gb_templates", (
            "draw_keyway_section_view",
            "draw_hub_keyway_view",
            "draw_undercut_detail_view",
            "draw_stepped_shaft",
            "draw_blind_threaded_hole_section",
            "add_threaded_hole_callout",
            "draw_hex_bolt",
            "draw_hex_nut",
            "draw_flat_key",
            "draw_rolling_bearing",
            "draw_felt_seal",
            "draw_bolt_circle",
            "draw_spur_gear_section",
            "draw_bevel_gear_section",
            "draw_worm_wheel_section",
            "draw_spline_shaft_views",
            "draw_spline_hub_views",
            "draw_slotted_screw",
            "draw_socket_head_screw",
            "draw_set_screw",
            "draw_helical_spring",
            "draw_spring_washer",
            "draw_retaining_ring",
            "draw_round_nut_and_washer",
            "draw_woodruff_key",
        )),
    )
    for mod_name, fn_names in facade_groups:
        for fn_name in fn_names:
            def _make_method(m_name: str, f_name: str):
                def _method(self, *args, **kwargs):
                    mod = (
                        importlib.import_module(f".{m_name}", __package__)
                        if __package__
                        else importlib.import_module(m_name)
                    )
                    return getattr(mod, f_name)(self, *args, **kwargs)
                _method.__name__ = f_name
                _method.__qualname__ = f"GBDrawingSheet.{f_name}"
                return _method

            setattr(GBDrawingSheet, fn_name, _make_method(mod_name, fn_name))

    static_facade_groups = (
        ("gb_templates", ("lookup_keyway", "lookup_spline", "lookup_bearing")),
        ("gb_tables", ("build_gear_params",)),
    )
    for mod_name, fn_names in static_facade_groups:
        for fn_name in fn_names:
            def _make_static(m_name: str, f_name: str):
                def _static_fn(*args, **kwargs):
                    mod = (
                        importlib.import_module(f".{m_name}", __package__)
                        if __package__
                        else importlib.import_module(m_name)
                    )
                    return getattr(mod, f_name)(*args, **kwargs)
                _static_fn.__name__ = f_name
                _static_fn.__qualname__ = f"GBDrawingSheet.{f_name}"
                return staticmethod(_static_fn)

            setattr(GBDrawingSheet, fn_name, _make_static(mod_name, fn_name))


_bind_sheet_facades()
