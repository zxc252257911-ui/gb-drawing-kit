# -*- coding: utf-8 -*-
"""
DXF 几何极简摘要提取工具。

用途：在不把几百上千条 DXF 图元坐标塞进大模型上下文的前提下，
自动按包围盒距离聚类拆出独立视图（如主视图、移出断面图、局部放大图），
并提炼每个视图内的关键水平线 Y、竖直线 X、圆/圆弧圆心与极值点（含 cy - r），
让国标标注脚本可以直接精准取点、零试错。
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import ezdxf

if __package__:
    from ._gb_common import iter_flat_entities as _iter_flat_entities
else:
    from _gb_common import iter_flat_entities as _iter_flat_entities


def _arc_extremes(cx: float, cy: float, r: float, a0_deg: float, a1_deg: float) -> dict:
    """计算圆弧起止点与落入圆弧角度范围内的四象限极值点。"""
    a0 = a0_deg % 360.0
    a1 = a1_deg % 360.0

    def in_arc(ang: float) -> bool:
        ang = ang % 360.0
        if a0 <= a1:
            return a0 - 1e-6 <= ang <= a1 + 1e-6
        return ang >= a0 - 1e-6 or ang <= a1 + 1e-6

    pts = [
        (cx + r * math.cos(math.radians(a0)), cy + r * math.sin(math.radians(a0))),
        (cx + r * math.cos(math.radians(a1)), cy + r * math.sin(math.radians(a1))),
    ]
    quad_map = {}
    for label, ang in [("right", 0.0), ("top", 90.0), ("left", 180.0), ("bottom", 270.0)]:
        if in_arc(ang):
            px = round(cx + r * math.cos(math.radians(ang)), 3)
            py = round(cy + r * math.sin(math.radians(ang)), 3)
            pts.append((px, py))
            quad_map[label] = [px, py]

    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return {
        "bbox": [min(xs), min(ys), max(xs), max(ys)],
        "quadrants": quad_map,
    }


def _extract_primitive(ent):
    """将常见二维实体转为轻量包围盒与几何特征。"""
    etype = ent.dxftype()
    layer = getattr(ent.dxf, "layer", "0")

    if etype == "LINE":
        x1, y1 = float(ent.dxf.start.x), float(ent.dxf.start.y)
        x2, y2 = float(ent.dxf.end.x), float(ent.dxf.end.y)
        return {
            "type": "LINE",
            "layer": layer,
            "bbox": (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)),
            "x1": x1,
            "y1": y1,
            "x2": x2,
            "y2": y2,
        }

    if etype in ("LWPOLYLINE", "POLYLINE"):
        try:
            has_bulge = False
            if etype == "LWPOLYLINE":
                raw_pts = list(ent.get_points("xyb"))
                has_bulge = any(abs(float(p[2])) > 1e-6 for p in raw_pts)
                if has_bulge:
                    from ezdxf.path import make_path
                    pts = [(float(v.x), float(v.y)) for v in make_path(ent).flattening(0.08)]
                else:
                    pts = [(float(p[0]), float(p[1])) for p in raw_pts]
            else:
                pts = [(float(p.x), float(p.y)) for p in ent.points()]
        except Exception:
            pts = []
        if not pts:
            return None
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        segs = []
        closed = bool(getattr(ent, "closed", False) or getattr(ent, "is_closed", False))
        count = len(pts) if (closed and not has_bulge) else max(0, len(pts) - 1)
        for i in range(count):
            p1 = pts[i]
            p2 = pts[(i + 1) % len(pts)]
            segs.append((p1[0], p1[1], p2[0], p2[1]))
        return {
            "type": "POLY",
            "layer": layer,
            "bbox": (min(xs), min(ys), max(xs), max(ys)),
            "segments": segs,
        }

    if etype == "ELLIPSE":
        try:
            from ezdxf.path import make_path
            pts = [(float(v.x), float(v.y)) for v in make_path(ent).flattening(0.08)]
        except Exception:
            pts = []
        if not pts:
            return None
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        cx = float(ent.dxf.center.x)
        cy = float(ent.dxf.center.y)
        return {
            "type": "ELLIPSE",
            "layer": layer,
            "bbox": (min(xs), min(ys), max(xs), max(ys)),
            "cx": round(cx, 3),
            "cy": round(cy, 3),
            "rx": round(0.5 * (max(xs) - min(xs)), 3),
            "ry": round(0.5 * (max(ys) - min(ys)), 3),
        }

    if etype == "HATCH":
        try:
            from ezdxf.path import from_hatch
            all_pts = []
            for hp in from_hatch(ent):
                all_pts.extend((float(v.x), float(v.y)) for v in hp.flattening(0.25))
        except Exception:
            all_pts = []
        if not all_pts:
            return None
        xs = [p[0] for p in all_pts]
        ys = [p[1] for p in all_pts]
        return {
            "type": "HATCH",
            "layer": layer,
            "bbox": (min(xs), min(ys), max(xs), max(ys)),
        }

    if etype == "CIRCLE":
        cx, cy, r = float(ent.dxf.center.x), float(ent.dxf.center.y), float(ent.dxf.radius)
        return {
            "type": "CIRCLE",
            "layer": layer,
            "bbox": (cx - r, cy - r, cx + r, cy + r),
            "cx": round(cx, 3),
            "cy": round(cy, 3),
            "r": round(r, 3),
            "d": round(2 * r, 3),
            "top": [round(cx, 3), round(cy + r, 3)],
            "bottom": [round(cx, 3), round(cy - r, 3)],
            "left": [round(cx - r, 3), round(cy, 3)],
            "right": [round(cx + r, 3), round(cy, 3)],
        }

    if etype == "ARC":
        cx, cy, r = float(ent.dxf.center.x), float(ent.dxf.center.y), float(ent.dxf.radius)
        a0, a1 = float(ent.dxf.start_angle), float(ent.dxf.end_angle)
        info = _arc_extremes(cx, cy, r, a0, a1)
        return {
            "type": "ARC",
            "layer": layer,
            "bbox": tuple(info["bbox"]),
            "cx": round(cx, 3),
            "cy": round(cy, 3),
            "r": round(r, 3),
            "d": round(2 * r, 3),
            "start_angle": round(a0, 2),
            "end_angle": round(a1, 2),
            "quadrants": info["quadrants"],
        }

    if etype == "SPLINE":
        try:
            pts = [(float(p.x), float(p.y)) for p in ent.flattening(0.5)]
        except Exception:
            pts = [(float(p[0]), float(p[1])) for p in getattr(ent, "control_points", [])]
        if not pts:
            return None
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return {
            "type": "SPLINE",
            "layer": layer,
            "bbox": (min(xs), min(ys), max(xs), max(ys)),
        }

    return None


def _bbox_gap(b1, b2) -> float:
    """计算两个二维轴对齐包围盒之间的最短欧氏距离（重叠返回 0）。"""
    dx = max(0.0, max(b1[0] - b2[2], b2[0] - b1[2]))
    dy = max(0.0, max(b1[1] - b2[3], b2[1] - b1[3]))
    return math.hypot(dx, dy)


def _cluster_primitives(items: list[dict], gap: float) -> list[list[dict]]:
    """用并查集把相互距离小于 gap 的实体聚成独立视图区域。"""
    n = len(items)
    if n == 0:
        return []

    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    # 仅按包围盒做轻量化聚类，正常工程图每张实体数在几百到几千以内
    bboxes = [it["bbox"] for it in items]
    for i in range(n):
        bi = bboxes[i]
        for j in range(i + 1, n):
            if _bbox_gap(bi, bboxes[j]) <= gap:
                union(i, j)

    groups = defaultdict(list)
    for i, it in enumerate(items):
        groups[find(i)].append(it)

    # 按从左到右、从上到下排序
    clusters = list(groups.values())
    clusters.sort(key=lambda g: (round(min(it["bbox"][0] for it in g), 1), -round(max(it["bbox"][3] for it in g), 1)))
    return clusters


def _merge_sorted_vals(vals: list[float], tol: float = 0.05) -> list[float]:
    """合并误差容限内的近似坐标值，保留精简关键坐标。"""
    if not vals:
        return []
    s = sorted(vals)
    merged = [s[0]]
    for v in s[1:]:
        if abs(v - merged[-1]) > tol:
            merged.append(v)
    return [round(v, 3) for v in merged]


def summarize_dxf(dxf_path: str, cluster_gap: float = 15.0) -> dict:
    """提取 DXF 视图聚类与核心标注基准坐标摘要。"""
    path = Path(dxf_path).resolve()
    doc = ezdxf.readfile(str(path))
    msp = doc.modelspace()

    type_counts = Counter()
    layers = Counter()
    primitives = []

    for ent in _iter_flat_entities(msp):
        type_counts[ent.dxftype()] += 1
        layers[getattr(ent.dxf, "layer", "0")] += 1
        prim = _extract_primitive(ent)
        if prim is not None:
            primitives.append(prim)

    clusters = _cluster_primitives(primitives, gap=cluster_gap)
    views = []

    for idx, grp in enumerate(clusters, start=1):
        xmin = round(min(it["bbox"][0] for it in grp), 3)
        ymin = round(min(it["bbox"][1] for it in grp), 3)
        xmax = round(max(it["bbox"][2] for it in grp), 3)
        ymax = round(max(it["bbox"][3] for it in grp), 3)

        h_ys, v_xs = [], []
        circles, arcs, ellipses = [], [], []

        for it in grp:
            segs = []
            if it["type"] == "LINE":
                segs = [(it["x1"], it["y1"], it["x2"], it["y2"])]
            elif it["type"] == "POLY":
                segs = it["segments"]

            for x1, y1, x2, y2 in segs:
                length = math.hypot(x2 - x1, y2 - y1)
                if length < 0.2:
                    continue
                if abs(y2 - y1) <= 0.02:
                    h_ys.append((y1 + y2) * 0.5)
                elif abs(x2 - x1) <= 0.02:
                    v_xs.append((x1 + x2) * 0.5)

            if it["type"] == "CIRCLE":
                circles.append({
                    "cx": it["cx"],
                    "cy": it["cy"],
                    "r": it["r"],
                    "d": it["d"],
                    "top": it["top"],
                    "bottom": it["bottom"],
                    "left": it["left"],
                    "right": it["right"],
                })
            elif it["type"] == "ARC":
                arcs.append({
                    "cx": it["cx"],
                    "cy": it["cy"],
                    "r": it["r"],
                    "d": it["d"],
                    "start_angle": it["start_angle"],
                    "end_angle": it["end_angle"],
                    "quadrants": it["quadrants"],
                })
            elif it["type"] == "ELLIPSE":
                ellipses.append({
                    "cx": it["cx"],
                    "cy": it["cy"],
                    "rx": it["rx"],
                    "ry": it["ry"],
                })

        views.append({
            "view_id": idx,
            "entity_count": len(grp),
            "bbox": {
                "xmin": xmin,
                "ymin": ymin,
                "xmax": xmax,
                "ymax": ymax,
                "width": round(xmax - xmin, 3),
                "height": round(ymax - ymin, 3),
                "center": [round((xmin + xmax) * 0.5, 3), round((ymin + ymax) * 0.5, 3)],
            },
            "key_x": _merge_sorted_vals(v_xs),
            "key_y": _merge_sorted_vals(h_ys),
            "circles": circles,
            "arcs": arcs,
            "ellipses": ellipses,
        })

    return {
        "file": str(path),
        "units_code": doc.header.get("$INSUNITS", 0),
        "total_entities": sum(type_counts.values()),
        "entity_types": dict(type_counts),
        "layers": dict(layers),
        "view_count": len(views),
        "views": views,
    }


def _format_text_summary(data: dict) -> str:
    """生成易读、极省上下文的纯文本摘要。"""
    lines = [
        f"文件: {data['file']}",
        f"图元总数: {data['total_entities']} | 视图聚类数: {data['view_count']}",
        f"图元类型: {data['entity_types']} | 图层: {data['layers']}",
    ]
    for v in data["views"]:
        b = v["bbox"]
        lines.append(
            f"\n[视图 {v['view_id']}] 实体={v['entity_count']} | "
            f"X:[{b['xmin']}, {b['xmax']}] (W={b['width']}) | "
            f"Y:[{b['ymin']}, {b['ymax']}] (H={b['height']}) | 中心={b['center']}"
        )
        lines.append(f"  关键竖线 X ({len(v['key_x'])}): {v['key_x'][:24]}")
        lines.append(f"  关键水平线 Y ({len(v['key_y'])}): {v['key_y'][:24]}")
        if v["circles"]:
            c_desc = [f"(cx={c['cx']}, cy={c['cy']}, Φ={c['d']}, bottom={c['bottom']})" for c in v["circles"][:12]]
            lines.append(f"  整圆 ({len(v['circles'])}): " + "; ".join(c_desc))
        if v["arcs"]:
            a_desc = [f"(cx={a['cx']}, cy={a['cy']}, R={a['r']}, q={a['quadrants']})" for a in v["arcs"][:12]]
            lines.append(f"  圆弧 ({len(v['arcs'])}): " + "; ".join(a_desc))
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="提取 DXF 视图聚类与核心标注基准坐标摘要")
    parser.add_argument("dxf", help="输入 .dxf 文件路径")
    parser.add_argument("--json", action="store_true", help="以紧凑 JSON 输出")
    parser.add_argument("--cluster-gap", type=float, default=15.0, help="视图聚类最小间距（mm），默认 15.0")
    args = parser.parse_args()

    data = summarize_dxf(args.dxf, cluster_gap=args.cluster_gap)
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(_format_text_summary(data))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
