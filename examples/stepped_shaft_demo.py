# -*- coding: utf-8 -*-
"""
正例示例：参数化绘制标准 GB/T 阶梯轴零件图，并导出矢量 PDF / 300DPI PNG / 分层 DXF + 自动审图。

用法：
    python examples/stepped_shaft_demo.py --out-dir examples/assets
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from gb_drawing_kit import GBDrawingSheet  # noqa: E402
from gb_templates import lookup_iso_tol  # noqa: E402


def build_stepped_shaft_sheet() -> GBDrawingSheet:
    """绘制一张符合 GB/T 现行规范的阶梯轴零件图（A3 图幅，1:1）。"""
    sheet = GBDrawingSheet("A3", gb_strict_margin=True)
    tb = sheet.draw_border_and_title_block(
        title="传动轴",
        material="45钢",
        scale_text="1:1",
        drawing_no="GB-SHAFT-001",
        quantity="1",
        unit_name="机械工程制图",
        designer="示例图",
    )

    # 5 段阶梯轴（总长 200mm）：左轴承颈 Φ25k6 -> 左轴肩 Φ32 -> 主轮毂安装段 Φ38k6(带键槽) -> 右挡肩 Φ44 -> 右轴承颈 Φ25k6
    segments = [
        {"length": 36.0, "diameter": 25.0, "chamfer_l": 1.5, "grooves": [{"x_offset": 33.5, "width": 2.5, "diameter": 23.0}]},
        {"length": 24.0, "diameter": 32.0, "chamfer_l": 1.0},
        {
            "length": 72.0,
            "diameter": 38.0,
            "chamfer_l": 1.0,
            "keyway": {"x_offset": 10.0, "length": 50.0, "width": 10.0, "depth": 5.0, "view": "front"},
        },
        {"length": 32.0, "diameter": 44.0, "chamfer_l": 1.5, "chamfer_r": 1.5},
        {"length": 36.0, "diameter": 25.0, "chamfer_r": 1.5, "grooves": [{"x_offset": 0.0, "width": 2.5, "diameter": 23.0}]},
    ]
    res = sheet.draw_stepped_shaft(origin=(52.0, 168.0), segments=segments, scale=1.0)
    boxes = [
        (s["x0"], s["yc"] - s["r"], s["x1"], s["yc"] + s["r"])
        for s in res["segments"]
    ]

    # 1. 轴向开链分段尺寸 + 总长（排布在主视图下方，保留第 4 段 32mm 开链）
    y_bot_min = min(b[1] for b in boxes)
    sheet.add_linear_dim((boxes[0][0], boxes[0][1]), (boxes[0][2], boxes[0][1]), offset=-(boxes[0][1] - y_bot_min + 12.0), text="36")
    sheet.add_linear_dim((boxes[1][0], boxes[1][1]), (boxes[1][2], boxes[1][1]), offset=-(boxes[1][1] - y_bot_min + 12.0), text="24")
    sheet.add_linear_dim((boxes[2][0], boxes[2][1]), (boxes[2][2], boxes[2][1]), offset=-(boxes[2][1] - y_bot_min + 12.0), text="72")
    sheet.add_linear_dim((boxes[4][0], boxes[4][1]), (boxes[4][2], boxes[4][1]), offset=-(boxes[4][1] - y_bot_min + 12.0), text="36")
    sheet.add_linear_dim((boxes[0][0], boxes[0][1]), (boxes[4][2], boxes[4][1]), offset=-(boxes[0][1] - y_bot_min + 22.0), text="200")

    # 2. 查表标注配合轴颈 ISO 公差带与公共基准 A-B（注意避开左上方 30° 禁区，分列左右侧）
    k6_25 = lookup_iso_tol("k6", 25.0)
    k6_38 = lookup_iso_tol("k6", 38.0)

    sheet.add_vertical_diameter_dim(
        x=boxes[0][0] - 12.0,
        y_bot=boxes[0][1],
        y_top=boxes[0][3],
        text="Φ25k6",
        tol_upper=k6_25["upper_str"],
        tol_lower=k6_25["lower_str"],
        tol_parens=True,
        datum_letter="A",
        datum_side="bot",
        envelope=True,
    )
    sheet.add_vertical_diameter_dim(
        x=boxes[4][2] + 12.0,
        y_bot=boxes[4][1],
        y_top=boxes[4][3],
        text="Φ25k6",
        tol_upper=k6_25["upper_str"],
        tol_lower=k6_25["lower_str"],
        tol_parens=True,
        datum_letter="B",
        datum_side="bot",
        envelope=True,
    )

    # 中间轴段直径在轴内空间充足时优先居中标注，不外甩拖尾
    sheet.add_vertical_diameter_dim(
        x=boxes[1][0] + 12.0,
        y_bot=boxes[1][1],
        y_top=boxes[1][3],
        text="Φ32",
    )
    sheet.add_vertical_diameter_dim(
        x=boxes[2][0] + 66.0,
        y_bot=boxes[2][1],
        y_top=boxes[2][3],
        text="Φ38k6",
        tol_upper=k6_38["upper_str"],
        tol_lower=k6_38["lower_str"],
        tol_parens=True,
        envelope=True,
    )
    sheet.add_vertical_diameter_dim(
        x=boxes[3][0] + 16.0,
        y_bot=boxes[3][1],
        y_top=boxes[3][3],
        text="Φ44",
    )

    # 3. 主视图上方标注表面粗糙度与几何公差（对齐主视图留白走廊，左侧壁水平引出）
    sheet.add_roughness((boxes[0][0] + 16.0, boxes[0][3]), "Ra 1.6")
    sheet.add_roughness((boxes[4][0] + 16.0, boxes[4][3]), "Ra 1.6")
    sheet.add_gdt_frame(
        box_origin=(boxes[2][0] + 28.0, boxes[2][3] + 18.0),
        symbol="runout",
        tol_text="0.015",
        datums=["A-B"],
        arrow_pt=(boxes[2][0] + 22.0, boxes[2][3]),
        elbow_pt=(boxes[2][0] + 22.0, boxes[2][3] + 21.25),
        diameter_prefix=False,
    )

    # 4. 主视图 C—C 剖切符号 + 右侧移出断面图（键槽断面，自动查表 GB/T 1095-2003，剖切字母避让基准 A/B）
    cut_x = boxes[2][0] + 50.0
    sheet.add_section_cut(
        p1=(cut_x, boxes[2][3] + 2.0),
        p2=(cut_x, boxes[2][1] - 2.0),
        label="C",
        arrow_side="left",
        cut_len=4.5,
        arrow_len=5.0,
    )
    sheet.draw_keyway_section_view(
        center=(328.0, 200.0),
        d_mm=38.0,
        scale=1.5,
        label="C—C",
        datum_ref="A-B",
        sym_tol="0.02",
        ra_side="Ra 3.2",
        ra_bot="Ra 6.3",
        dim_side="left",
    )

    # 5. 右上角其余表面粗糙度 + 左下角技术要求
    sheet.add_general_roughness("6.3", tb_bbox=tb)
    sheet.add_tech_requirements(
        pos=(36.0, 74.0),
        lines=[
            "1. 调质处理：220~250HBW。",
            "2. 未注倒角均为 C1.5，其表面粗糙度为 Ra 6.3。",
            "3. 未注圆角 R1，未注几何公差按 GB/T 1184-K。",
        ],
    )
    return sheet


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 GB/T 阶梯轴正例图纸并自动审图")
    parser.add_argument("--out-dir", default=str(ROOT / "examples" / "assets"), help="输出目录")
    args = parser.parse_args()

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    sheet = build_stepped_shaft_sheet()
    res = sheet.save(
        pdf_path=str(out_dir / "stepped_shaft_demo.pdf"),
        png_path=str(out_dir / "stepped_shaft_demo.png"),
        dxf_path=str(out_dir / "stepped_shaft_demo.dxf"),
        audit=True,
    )
    summary = res["audit"]["summary"]
    print(f"PDF: {res['pdf']}")
    print(f"PNG: {res['png']}")
    print(f"DXF: {res['dxf']}")
    print(f"AUDIT: passed={summary['passed']} ERROR={summary['errors']} WARN={summary['warnings']} INFO={summary['infos']}")
    for it in res["audit"]["issues"]:
        print(f"  - [{it['severity']}] {it['code']}: {it['message']}")
    return 0 if summary["errors"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
