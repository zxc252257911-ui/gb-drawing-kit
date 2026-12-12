# -*- coding: utf-8 -*-
"""
负例审图示例：故意构造若干典型国标错误图纸，展示 gb_audit 自动检出与中/英红橙蓝批注叠加图。

用法：
    python examples/audit_negative_demo.py --out-dir examples/assets --lang all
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
import gb_audit  # noqa: E402


def build_flawed_sheet() -> GBDrawingSheet:
    """构造一张包含多类国标违规与标注错误的图纸，用于审图演示。"""
    sheet = GBDrawingSheet("A4H", gb_strict_margin=True)
    sheet.draw_border_and_title_block(
        title="审图负例演示",
        material="45钢",
        scale_text="1:1",
        drawing_no="NEG-DEMO-01",
    )

    # 简单矩形零件轮廓（故意少画中心线以测试规则检出）
    sheet.draw_polyline(
        [(55.0, 95.0), (155.0, 95.0), (155.0, 147.0), (55.0, 147.0)],
        closed=True,
        kind="thick",
    )

    # 1. 错误的孔数量连字符 + 废止标准号 + 错写的 ISO 公差数值
    sheet.add_linear_dim((55.0, 147.0), (155.0, 147.0), offset=12.0, text="4-Φ10")
    sheet.add_linear_dim((55.0, 95.0), (55.0, 147.0), offset=-14.0, text="Φ18H11(+0.160/0)")

    # 2. 粗糙度漏写 Ra 代号 + 倒置粗糙度
    sheet.add_roughness((110.0, 147.0), "3.2", param="")
    sheet.add_roughness((110.0, 95.0), "Ra 1.6", angle_deg=180.0)

    # 3. 技术要求故意包含：过时国标、错误硬度符号 HB、非铸钢搭配铸件要求、光孔螺纹混用
    sheet.add_tech_requirements(
        pos=(40.0, 72.0),
        lines=[
            "1. 未注公差按 GB/T 1800-2009 执行，调质硬度 220HB。",
            "2. 铸件不得有气孔、砂眼等铸造缺陷。",
            "3. 定位销孔标注 2×Φ5-7H 配作。",
        ],
    )
    return sheet


def main() -> int:
    parser = argparse.ArgumentParser(description="生成带红/橙/蓝审图批注框的负例示例（支持中英文）")
    parser.add_argument("--out-dir", default=str(ROOT / "examples" / "assets"), help="输出目录")
    parser.add_argument("--lang", choices=("zh", "en", "both", "all"), default="all", help="批注叠加图语言模式")
    args = parser.parse_args()

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = out_dir / "audit_negative_demo.pdf"

    # 清理旧版单文件命名，避免资产目录混淆
    legacy_png = out_dir / "audit_negative_overlay.png"
    if legacy_png.exists():
        legacy_png.unlink()

    sheet = build_flawed_sheet()
    res = sheet.save(pdf_path=str(pdf_path), audit=True)
    rep = res["audit"]

    langs = ("zh", "en") if args.lang == "all" else (args.lang,)
    for lg in langs:
        ov_path = out_dir / f"audit_negative_overlay_{lg}.png"
        gb_audit.render_audit_overlay(str(pdf_path), rep, str(ov_path), lang=lg)
        print(f"OVERLAY PNG ({lg}): {ov_path}")

    s = rep["summary"]
    print(f"PDF: {pdf_path}")
    print(f"AUDIT: passed={s['passed']} ERROR={s['errors']} WARN={s['warnings']} INFO={s['infos']}")
    print(gb_audit._format_report_text(rep, lang="zh" if args.lang == "all" else args.lang))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
