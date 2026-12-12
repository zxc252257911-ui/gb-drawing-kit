# -*- coding: utf-8 -*-
"""gb-drawing-kit 回归与跨平台兼容测试（同时兼容 unittest 与 pytest）。"""

from __future__ import annotations

import importlib
import os
from pathlib import Path
import re
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
EXAMPLES_DIR = ROOT / "examples"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(EXAMPLES_DIR) not in sys.path:
    sys.path.insert(0, str(EXAMPLES_DIR))


def _import_as_package() -> types.ModuleType:
    """将 scripts/ 映射为 gb_drawing_kit 包，在不要求提前 pip install 的情况下验证包模式导入。"""
    pkg_name = "gb_drawing_kit"
    existing = sys.modules.get(pkg_name)
    if existing is not None and hasattr(existing, "__path__"):
        return existing
    if existing is not None:
        # 避免 scripts/gb_drawing_kit.py 抢占同名顶层包名
        sys.modules.pop(pkg_name, None)
    spec = importlib.util.spec_from_file_location(
        pkg_name,
        SCRIPTS_DIR / "__init__.py",
        submodule_search_locations=[str(SCRIPTS_DIR)],
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[pkg_name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestGBDrawingKit(unittest.TestCase):
    def test_package_and_facade_imports(self) -> None:
        pkg = _import_as_package()
        self.assertEqual(pkg.__version__, "3.0.0")

        # 验证门面方法挂载及关键查表
        sheet = pkg.GBDrawingSheet("A4H")
        try:
            self.assertTrue(callable(getattr(sheet, "draw_stepped_shaft")))
            self.assertTrue(callable(getattr(sheet, "draw_gear_param_table")))
            tol = sheet.lookup_iso_tol("H7", 18.0)
            self.assertIsNotNone(tol)
            self.assertEqual(tol["upper_str"], "+0.018")
            self.assertEqual(tol["lower_str"], "0")
        finally:
            import matplotlib.pyplot as plt
            plt.close(sheet.fig)

        kw = pkg.lookup_keyway(30.0)
        self.assertEqual(kw["b"], 8.0)
        self.assertEqual(kw["t1"], 4.0)
        gear_rows = pkg.build_gear_params("spur", m=2.5, z=24)
        self.assertTrue(len(gear_rows) >= 4)

    def test_cross_platform_font_env_override(self) -> None:
        from _gb_common import find_gb_font_path

        with tempfile.TemporaryDirectory() as tmp:
            fake_font = Path(tmp) / "custom_fangsong.ttf"
            fake_font.write_bytes(b"fake-ttf")
            with mock.patch.dict(os.environ, {"GB_DRAWING_FONT": str(fake_font)}):
                found = find_gb_font_path("drawing")
                self.assertEqual(found, fake_font)

            fake_overlay = Path(tmp) / "custom_overlay.ttf"
            fake_overlay.write_bytes(b"fake-ttf")
            with mock.patch.dict(os.environ, {"GB_AUDIT_OVERLAY_FONT": str(fake_overlay)}):
                found_ov = find_gb_font_path("overlay")
                self.assertEqual(found_ov, fake_overlay)

    def test_dxf_to_dwg_discovery_and_no_forced_locale(self) -> None:
        import dxf_to_dwg

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            fake_oda = tmp_dir / "ODAFileConverter.exe"
            fake_acad = tmp_dir / "accoreconsole.exe"
            fake_oda.write_bytes(b"exe")
            fake_acad.write_bytes(b"exe")

            with mock.patch.dict(
                os.environ,
                {
                    "ODA_CONVERTER_PATH": str(fake_oda),
                    "AUTOCAD_CORE_CONSOLE": str(fake_acad),
                },
            ):
                convs = dxf_to_dwg.discover_dwg_converters()
                self.assertEqual(convs["oda_file_converter"], str(fake_oda))
                self.assertEqual(convs["autocad_core_console"], str(fake_acad))

            # 验证只命中 accoreconsole 时，默认不强加 /l zh-CN；显式指定才追加 /l
            dxf_file = tmp_dir / "in.dxf"
            dwg_file = tmp_dir / "out.dwg"
            dxf_file.write_text("0\nSECTION\n0\nENDSEC\n0\nEOF\n", encoding="utf-8")

            captured_cmds: list[list[str]] = []

            def fake_run(cmd, **kwargs):
                captured_cmds.append(list(cmd))
                dwg_file.write_bytes(b"AC1032")
                return mock.Mock(returncode=0, stderr="")

            with mock.patch.object(
                dxf_to_dwg,
                "discover_dwg_converters",
                return_value={"oda_file_converter": None, "autocad_core_console": str(fake_acad)},
            ), mock.patch.object(dxf_to_dwg.subprocess, "run", side_effect=fake_run):
                with mock.patch.dict(os.environ, {"AUTOCAD_LOCALE": ""}):
                    res1 = dxf_to_dwg.convert_dxf_to_dwg(dxf_file, dwg_file)
                    self.assertEqual(res1["status"], "ok")
                    self.assertNotIn("/l", captured_cmds[-1])
                    self.assertNotIn("zh-CN", captured_cmds[-1])

                    res2 = dxf_to_dwg.convert_dxf_to_dwg(dxf_file, dwg_file, acad_locale="en-US")
                    self.assertEqual(res2["status"], "ok")
                    self.assertEqual(captured_cmds[-1][-2:], ["/l", "en-US"])

    def test_save_does_not_double_export_dxf(self) -> None:
        from gb_drawing_kit import GBDrawingSheet
        import dxf_to_dwg

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            sheet = GBDrawingSheet("A4H")
            sheet.draw_border_and_title_block(title="去重导出测试")
            sheet.draw_polyline(
                [(70.0, 90.0), (130.0, 90.0), (130.0, 120.0), (70.0, 120.0)],
                closed=True,
                kind="thick",
            )

            with mock.patch.object(sheet, "export_dxf", wraps=sheet.export_dxf) as spy_dxf, mock.patch.object(
                dxf_to_dwg,
                "convert_dxf_to_dwg",
                return_value={"status": "dxf_ready_converter_unavailable", "dwg_path": None},
            ):
                res = sheet.save(
                    pdf_path=str(tmp_dir / "t.pdf"),
                    dxf_path=str(tmp_dir / "t.dxf"),
                    dwg_path=str(tmp_dir / "t.dwg"),
                )
                self.assertEqual(spy_dxf.call_count, 1)
                self.assertTrue(Path(res["dxf"]).is_file())

    def test_positive_stepped_shaft_passes_audit(self) -> None:
        import dxf_summary
        import gb_audit
        import stepped_shaft_demo

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            sheet = stepped_shaft_demo.build_stepped_shaft_sheet()
            pdf_p = tmp_dir / "shaft.pdf"
            dxf_p = tmp_dir / "shaft.dxf"
            res = sheet.save(pdf_path=str(pdf_p), dxf_path=str(dxf_p), audit=True)
            summary = res["audit"]["summary"]
            self.assertEqual(
                summary["errors"],
                0,
                msg=f"正例图纸应 0 ERROR，实际检出: {res['audit']['issues']}",
            )
            self.assertTrue(summary["passed"])

            dxf_rep = gb_audit.audit_dxf(str(dxf_p))
            self.assertEqual(dxf_rep["summary"]["errors"], 0)

            dxf_sum = dxf_summary.summarize_dxf(str(dxf_p))
            self.assertGreaterEqual(dxf_sum["view_count"], 1)

    def test_negative_drawing_audit_and_overlay(self) -> None:
        import audit_negative_demo

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pdf_p = tmp_dir / "neg.pdf"
            png_p = tmp_dir / "neg_overlay.png"
            sheet = audit_negative_demo.build_flawed_sheet()
            res = sheet.save(pdf_path=str(pdf_p), audit=True, audit_png=str(png_p))
            codes = {it["code"] for it in res["audit"]["issues"]}
            expected = {
                "OUTDATED_GB_STANDARD",
                "ISO_TOL_VALUE_MISMATCH",
                "HARDNESS_SYMBOL_OUTDATED",
                "MATERIAL_PROCESS_CONFLICT",
                "HOLE_THREAD_TOL_CONFUSED",
                "ROUGHNESS_MISSING_RA",
            }
            missing = expected - codes
            self.assertFalse(missing, msg=f"负例漏检规则码: {missing}, 实际检出: {codes}")
            self.assertTrue(png_p.is_file() and png_p.stat().st_size > 1000)

    def test_all_52_audit_rules_have_bilingual_i18n(self) -> None:
        import gb_audit

        src = (SCRIPTS_DIR / "gb_audit.py").read_text(encoding="utf-8")
        codes = sorted(set(re.findall(r'_make_issue\(\s*"([A-Z0-9_]+)"', src)))
        self.assertGreaterEqual(len(codes), 52)
        for code in codes:
            self.assertIn(code, gb_audit.AUDIT_RULE_I18N, msg=f"缺少双语映射: {code}")
            entry = gb_audit.AUDIT_RULE_I18N[code]
            self.assertTrue(entry.get("zh"), msg=f"{code} 缺少 zh 标签")
            self.assertTrue(entry.get("en"), msg=f"{code} 缺少 en 标签")
            self.assertTrue(entry.get("en_detail"), msg=f"{code} 缺少 en_detail")

    def test_bilingual_report_and_overlay(self) -> None:
        import audit_negative_demo
        import gb_audit

        self.assertEqual(gb_audit.format_rule_label("ROUGHNESS_MISSING_RA", "zh"), "粗糙度漏写Ra")
        self.assertEqual(gb_audit.format_rule_label("ROUGHNESS_MISSING_RA", "en"), "Missing Ra Parameter")
        self.assertEqual(
            gb_audit.format_rule_label("ROUGHNESS_MISSING_RA", "both"),
            "粗糙度漏写Ra [ROUGHNESS_MISSING_RA]",
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pdf_p = tmp_dir / "neg_i18n.pdf"
            sheet = audit_negative_demo.build_flawed_sheet()
            res = sheet.save(pdf_path=str(pdf_p), audit=True)
            rep = res["audit"]

            txt_zh = gb_audit._format_report_text(rep, lang="zh")
            txt_en = gb_audit._format_report_text(rep, lang="en")
            txt_both = gb_audit._format_report_text(rep, lang="both")
            self.assertIn("粗糙度漏写Ra", txt_zh)
            self.assertIn("Missing Ra Parameter", txt_en)
            self.assertIn("EN:", txt_both)

            for lg in ("zh", "en", "both"):
                out_png = tmp_dir / f"ov_{lg}.png"
                gb_audit.render_audit_overlay(str(pdf_p), rep, str(out_png), lang=lg)
                self.assertTrue(out_png.is_file() and out_png.stat().st_size > 1000)

    def test_spatial_cutting_step_export(self) -> None:
        pkg = _import_as_package()
        spec = pkg.ToolAnglesSpec()
        res = pkg.build_oblique_cutter_body(spec)
        self.assertEqual(res["topology"]["euler"], 2, msg=f"欧拉示性数异常: {res['topology']}")
        self.assertGreater(res["volume_mm3"], 0.0)

        with tempfile.TemporaryDirectory() as tmp:
            step_p = Path(tmp) / "cutter.step"
            pkg.export_polyhedron_step(res["polyhedron"], step_p)
            content = step_p.read_text(encoding="utf-8")
            self.assertIn("ISO-10303-21;", content)
            self.assertIn("MANIFOLD_SOLID_BREP", content)


if __name__ == "__main__":
    unittest.main()
