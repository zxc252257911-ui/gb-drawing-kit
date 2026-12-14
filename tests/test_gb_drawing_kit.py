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
            self.assertTrue(callable(sheet.draw_stepped_shaft))
            self.assertTrue(callable(sheet.draw_gear_param_table))
            tol = sheet.lookup_iso_tol("H7", 18.0)
            self.assertIsNotNone(tol)
            self.assertEqual(tol["upper_str"], "+0.018")
            self.assertEqual(tol["lower_str"], "0")
            self.assertEqual(sheet.lookup_keyway(30.0)["b"], 8.0)
            self.assertEqual(sheet.lookup_spline(23.0)["N"], 6)
            self.assertEqual(sheet.lookup_bearing("6206")["D"], 62.0)
            self.assertTrue(len(sheet.build_gear_params("spur", m=2.5, z=24)) >= 4)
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

    def test_all_audit_rules_have_bilingual_i18n(self) -> None:
        import gb_audit

        codes: set[str] = set()
        for fname in ("gb_audit.py", "gb_image_audit.py"):
            src = (SCRIPTS_DIR / fname).read_text(encoding="utf-8")
            codes.update(re.findall(r'_make_issue\(\s*"([A-Z0-9_]+)"', src))
        self.assertGreaterEqual(len(codes), 57)
        self.assertGreaterEqual(len(gb_audit.AUDIT_RULE_I18N), 58)
        for code in sorted(codes | set(gb_audit.AUDIT_RULE_I18N.keys())):
            self.assertIn(code, gb_audit.AUDIT_RULE_I18N, msg=f"缺少双语映射: {code}")
            entry = gb_audit.AUDIT_RULE_I18N[code]
            self.assertTrue(entry.get("zh"), msg=f"{code} 缺少 zh 标签")
            self.assertTrue(entry.get("en"), msg=f"{code} 缺少 en 标签")
            self.assertTrue(entry.get("en_detail"), msg=f"{code} 缺少 en_detail")

    def test_render_image_audit_overlay(self) -> None:
        from PIL import Image
        import gb_image_audit

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            img_p = tmp_dir / "src.png"
            out_zh = tmp_dir / "ov_zh.png"
            out_en = tmp_dir / "ov_en.png"
            Image.new("RGB", (1024, 724), (255, 255, 255)).save(img_p)

            rep = {
                "issues": [
                    {
                        "code": "KEYWAY_SPEC_MISMATCH",
                        "severity": "ERROR",
                        "bbox_norm": [0.35, 0.65, 0.42, 0.78],
                        "label_suffix": "21.5->21.0",
                    },
                    {
                        "code": "PROJECTION_SYMBOL_ERROR",
                        "severity": "ERROR",
                        "bbox_px": [880, 650, 960, 700],
                    },
                ]
            }
            gb_image_audit.render_image_audit_overlay(img_p, rep, out_zh, lang="zh")
            gb_image_audit.render_image_audit_overlay(img_p, rep, out_en, lang="en")
            self.assertTrue(out_zh.is_file() and out_zh.stat().st_size > 2000)
            self.assertTrue(out_en.is_file() and out_en.stat().st_size > 2000)
            with Image.open(out_zh) as im_ov:
                self.assertGreaterEqual(im_ov.width, 1800)

    def test_image_audit_and_tiles_generation(self) -> None:
        from PIL import Image
        import gb_audit

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            img_p = tmp_dir / "drawing.png"
            tiles_dir = tmp_dir / "tiles"
            Image.new("RGB", (1024, 724), (255, 255, 255)).save(img_p)

            rep = gb_audit.audit_file(str(img_p), tiles_dir=str(tiles_dir))
            self.assertEqual(rep["file_type"], "image")
            codes = {it["code"] for it in rep["issues"]}
            self.assertIn("RASTER_INPUT_NEEDS_VISUAL_AUDIT", codes)
            self.assertIn("IMAGE_LOW_RESOLUTION", codes)
            self.assertEqual(len(rep.get("tiles", [])), 7)
            self.assertTrue((tiles_dir / "07_vertical_dims_rot90.png").is_file())

    def test_scanned_pdf_auto_detection(self) -> None:
        from PIL import Image
        import pymupdf
        import gb_audit

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            img_p = tmp_dir / "scan_src.png"
            pdf_p = tmp_dir / "scanned.pdf"
            tiles_dir = tmp_dir / "scan_tiles"
            Image.new("RGB", (1600, 1130), (250, 250, 250)).save(img_p)

            doc = pymupdf.open()
            page = doc.new_page(width=842, height=595)
            page.insert_image(page.rect, filename=str(img_p))
            doc.save(str(pdf_p))
            doc.close()

            rep = gb_audit.audit_pdf(str(pdf_p), tiles_dir=str(tiles_dir))
            self.assertEqual(rep["file_type"], "scanned_pdf")
            codes = {it["code"] for it in rep["issues"]}
            self.assertIn("RASTER_INPUT_NEEDS_VISUAL_AUDIT", codes)
            self.assertEqual(len(rep.get("tiles", [])), 7)

    def test_extracted_annotations_deterministic_check(self) -> None:
        import gb_image_audit

        rep = gb_image_audit.audit_extracted_annotations(
            texts=[
                "2-M6-7H ↓18",
                "Φ25g6(-0.007/-0.020)",
                "未注尺寸公差按GB/T 1804-m",
            ],
            material="45钢",
            section_labels=["A—A", "B—B"],
            datum_letters=["A", "B", "C", "D"],
            keyways=[
                {"d_mm": 25.0, "b_mm": 8.0, "bottom_h_mm": 21.5, "bottom_tol_mm": 0.2},
                {"d_mm": 22.0, "b_mm": 6.0, "bottom_h_mm": 18.0, "bottom_tol_mm": 0.2},
            ],
        )
        codes = [it["code"] for it in rep["issues"]]
        self.assertIn("OUTDATED_GB_STANDARD", codes)
        self.assertIn("DATUM_SECTION_LETTER_COLLISION", codes)
        self.assertEqual(codes.count("KEYWAY_SPEC_MISMATCH"), 3)

    def test_vlm_no_key_friendly_and_mocked_flow(self) -> None:
        import io
        import json
        from PIL import Image
        import gb_image_audit

        with tempfile.TemporaryDirectory() as tmp:
            img_p = Path(tmp) / "shot.png"
            Image.new("RGB", (1400, 1000), (255, 255, 255)).save(img_p)

            with mock.patch.dict(os.environ, {"GB_AUDIT_VLM_API_KEY": "", "OPENAI_API_KEY": ""}):
                rep_skip = gb_image_audit.run_vlm_image_audit(img_p)
                self.assertEqual(rep_skip.get("vlm_status"), "skipped_no_api_key")

            fake_resp_payload = {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps({
                                "material": "45钢",
                                "section_labels": ["A—A"],
                                "datum_letters": ["A"],
                                "texts": ["2-M6-7H ↓18"],
                                "keyways": [{"d_mm": 22.0, "b_mm": 6.0, "bottom_h_mm": 18.0, "bottom_tol_mm": 0.1}],
                                "visual_issues": [
                                    {
                                        "code": "ROUGHNESS_TEXT_ABOVE_SHELF",
                                        "severity": "ERROR",
                                        "message": "Ra 3.2 错标在横线正上方",
                                        "suggestion": "移至横线正下方",
                                    }
                                ],
                            })
                        }
                    }
                ]
            }

            class _FakeResp(io.BytesIO):
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    return False

            with mock.patch.object(
                gb_image_audit.urllib.request,
                "urlopen",
                return_value=_FakeResp(json.dumps(fake_resp_payload).encode("utf-8")),
            ):
                rep_ok = gb_image_audit.run_vlm_image_audit(img_p, api_key="test-key")
                self.assertEqual(rep_ok.get("vlm_status"), "ok")
                codes = {it["code"] for it in rep_ok["issues"]}
                self.assertIn("ROUGHNESS_TEXT_ABOVE_SHELF", codes)
                self.assertIn("KEYWAY_SPEC_MISMATCH", codes)
                self.assertIn("DATUM_SECTION_LETTER_COLLISION", codes)
                self.assertIn("OUTDATED_GB_STANDARD", codes)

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

    def test_pdf_overlay_merges_external_issues_json_cli(self) -> None:
        import json
        import subprocess
        from PIL import Image
        import audit_negative_demo

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pdf_p = tmp_dir / "neg_cli.pdf"
            issues_p = tmp_dir / "ext_issues.json"
            ov_p = tmp_dir / "neg_cli_audit.png"

            sheet = audit_negative_demo.build_flawed_sheet()
            sheet.save(pdf_path=str(pdf_p), audit=False)

            issues_p.write_text(
                json.dumps(
                    {
                        "issues": [
                            {
                                "code": "PROJECTION_SYMBOL_ERROR",
                                "severity": "ERROR",
                                "bbox_norm": [0.78, 0.80, 0.94, 0.92],
                                "label_suffix": "第一角投影画反",
                                "message": "标题栏右下角投影符号画反",
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            proc_json = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS_DIR / "gb_audit.py"),
                    str(pdf_p),
                    "--issues-json",
                    str(issues_p),
                    "--overlay-out",
                    str(ov_p),
                    "--json",
                    "--lang",
                    "zh",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_json.returncode, 0, msg=proc_json.stderr)
            rep = json.loads(proc_json.stdout)
            codes = {it["code"] for it in rep["issues"]}
            self.assertIn("OUTDATED_GB_STANDARD", codes)
            self.assertIn("PROJECTION_SYMBOL_ERROR", codes)
            self.assertEqual(Path(rep["audit_png"]).resolve(), ov_p.resolve())
            self.assertTrue(ov_p.is_file() and ov_p.stat().st_size > 2000)
            with Image.open(ov_p) as im_ov:
                self.assertGreaterEqual(im_ov.width, 1200)

            proc_txt = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS_DIR / "gb_audit.py"),
                    str(pdf_p),
                    "--issues-json",
                    str(issues_p),
                    "--overlay-out",
                    str(ov_p),
                    "--lang",
                    "zh",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_txt.returncode, 0, msg=proc_txt.stderr)
            self.assertIn("已输出红橙蓝错误批注图", proc_txt.stdout)

    def test_dxf_audit_overlay_and_cli_reminder(self) -> None:
        import json
        import subprocess
        import ezdxf
        from PIL import Image
        import gb_audit

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            dxf_p = tmp_dir / "sample_bad.dxf"
            ov_p = tmp_dir / "sample_bad_audit.png"
            ov_cli_p = tmp_dir / "sample_bad_cli_audit.png"

            doc = ezdxf.new("R2010")
            msp = doc.modelspace()
            msp.add_line((0.0, 0.0), (160.0, 0.0))
            msp.add_line((160.0, 0.0), (160.0, 90.0))
            msp.add_line((160.0, 90.0), (0.0, 90.0))
            msp.add_line((0.0, 90.0), (0.0, 0.0))
            msp.add_circle((80.0, 45.0), 18.0)
            msp.add_text("其余 Ra6.3", dxfattribs={"height": 3.5, "insert": (15.0, 12.0)})
            msp.add_text("倒置文字", dxfattribs={"height": 3.5, "insert": (60.0, 70.0), "rotation": 180.0})
            doc.saveas(str(dxf_p))

            rep = gb_audit.audit_dxf(str(dxf_p))
            codes = {it["code"] for it in rep["issues"]}
            self.assertIn("DXF_TEXT_INVERTED", codes)
            self.assertIn("ROUGHNESS_OLD_STANDARD", codes)

            txt_zh = gb_audit._format_report_text(rep, lang="zh")
            txt_en = gb_audit._format_report_text(rep, lang="en")
            self.assertIn("[必交交付提醒]", txt_zh)
            self.assertIn("[DELIVERABLE TIP]", txt_en)

            out_path = gb_audit.render_dxf_audit_overlay(str(dxf_p), rep, str(ov_p), lang="zh")
            self.assertEqual(Path(out_path).resolve(), ov_p.resolve())
            self.assertTrue(ov_p.is_file() and ov_p.stat().st_size > 2000)
            with Image.open(ov_p) as im_ov:
                self.assertGreaterEqual(im_ov.width, 900)

            proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS_DIR / "gb_audit.py"),
                    str(dxf_p),
                    "--overlay-out",
                    str(ov_cli_p),
                    "--json",
                    "--lang",
                    "zh",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            cli_rep = json.loads(proc.stdout)
            self.assertEqual(Path(cli_rep["audit_png"]).resolve(), ov_cli_p.resolve())
            self.assertTrue(ov_cli_p.is_file() and ov_cli_p.stat().st_size > 2000)

    def test_package_exports_render_dxf_audit_overlay(self) -> None:
        pkg = _import_as_package()
        self.assertTrue(callable(pkg.render_dxf_audit_overlay))

    def test_gdt_leader_horizontal_side_exit_and_invalid_side_audit(self) -> None:
        import gb_audit
        from gb_drawing_kit import GBDrawingSheet

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ok_pdf = tmp_dir / "gdt_side_ok.pdf"
            bad_pdf = tmp_dir / "gdt_side_bad.pdf"

            # 1. box_origin 横向覆盖 arrow_pt.x 时，add_gdt_frame 应自动水平避让并从侧壁引出
            s_ok = GBDrawingSheet("A3", gb_strict_margin=True)
            s_ok.draw_border_and_title_block(title="GDT侧壁引出正例", material="45", style="compact")
            s_ok.draw_polyline([(90.0, 120.0), (210.0, 120.0), (210.0, 180.0), (90.0, 180.0)], closed=True, kind="visible")
            s_ok.add_gdt_frame(
                box_origin=(140.0, 200.0),
                symbol="flatness",
                tol_text="0.02",
                arrow_pt=(150.0, 180.0),
            )
            s_ok.save(str(ok_pdf), audit=False)
            rep_ok = gb_audit.audit_pdf(str(ok_pdf))
            ok_codes = {it["code"] for it in rep_ok["issues"]}
            self.assertNotIn("GDT_LEADER_INVALID_SIDE", ok_codes)

            # 2. 手工从水平框格底边直出细实线时，audit_pdf 必须检出 GDT_LEADER_INVALID_SIDE
            s_bad = GBDrawingSheet("A3", gb_strict_margin=True)
            s_bad.draw_border_and_title_block(title="GDT底边引出反例", material="45", style="compact")
            s_bad.draw_polyline([(90.0, 120.0), (210.0, 120.0), (210.0, 180.0), (90.0, 180.0)], closed=True, kind="visible")
            s_bad.add_gdt_frame(
                box_origin=(140.0, 200.0),
                symbol="flatness",
                tol_text="0.02",
            )
            s_bad.draw_line((152.0, 200.0), (152.0, 180.0), kind="thin", zorder=5)
            s_bad._draw_arrow((152.0, 180.0), (0.0, -1.0))
            s_bad.save(str(bad_pdf), audit=False)
            rep_bad = gb_audit.audit_pdf(str(bad_pdf))
            bad_codes = {it["code"] for it in rep_bad["issues"]}
            self.assertIn("GDT_LEADER_INVALID_SIDE", bad_codes)

    def test_narrow_linear_dim_extends_line_and_floating_dim_audit(self) -> None:
        import gb_audit
        from gb_drawing_kit import GBDrawingSheet

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ok_pdf = tmp_dir / "narrow_dim_ok.pdf"
            bad_pdf = tmp_dir / "floating_dim_bad.pdf"

            # 1. 窄跨距线性尺寸自动延伸尺寸线承托文字，不触发 FLOATING_DIM_TEXT
            s_ok = GBDrawingSheet("A3", gb_strict_margin=True)
            s_ok.draw_border_and_title_block(title="窄尺寸延线正例", material="45", style="compact")
            s_ok.draw_polyline([(100.0, 120.0), (180.0, 120.0), (180.0, 170.0), (100.0, 170.0)], closed=True, kind="visible")
            s_ok.add_linear_dim(
                (140.0, 170.0),
                (143.0, 170.0),
                offset=12.0,
                text="3",
                tol_upper="+0.14",
                tol_lower="0",
                tol_parens=False,
                narrow_text_side="right",
            )
            s_ok.save(str(ok_pdf), audit=False)
            rep_ok = gb_audit.audit_pdf(str(ok_pdf))
            ok_codes = {it["code"] for it in rep_ok["issues"]}
            self.assertNotIn("FLOATING_DIM_TEXT", ok_codes)

            # 2. 无承托尺寸线的悬空尺寸数字必须被检出 FLOATING_DIM_TEXT
            s_bad = GBDrawingSheet("A3", gb_strict_margin=True)
            s_bad.draw_border_and_title_block(title="悬空尺寸反例", material="45", style="compact")
            s_bad.draw_polyline([(100.0, 120.0), (180.0, 120.0), (180.0, 170.0), (100.0, 170.0)], closed=True, kind="visible")
            s_bad._text(158.0, 185.0, "21.5", size_pt=8.4, ha="center", va="center", zorder=9)
            s_bad.save(str(bad_pdf), audit=False)
            rep_bad = gb_audit.audit_pdf(str(bad_pdf))
            bad_codes = {it["code"] for it in rep_bad["issues"]}
            self.assertIn("FLOATING_DIM_TEXT", bad_codes)

    def test_roughness_line_collision_audit(self) -> None:
        import gb_audit
        from gb_drawing_kit import GBDrawingSheet

        with tempfile.TemporaryDirectory() as tmp:
            bad_pdf = Path(tmp) / "roughness_collision_bad.pdf"
            sheet = GBDrawingSheet("A3", gb_strict_margin=True)
            sheet.draw_border_and_title_block(title="粗糙度压线反例", material="45", style="compact")
            sheet.draw_polyline([(100.0, 120.0), (200.0, 120.0), (200.0, 170.0), (100.0, 170.0)], closed=True, kind="visible")
            sheet.add_roughness((140.0, 170.0), "Ra 1.6")
            # 绘制一条横穿粗糙度延伸横线的无关尺寸界线
            sheet.draw_line((146.0, 170.0), (146.0, 195.0), kind="thin", zorder=5)
            sheet.save(str(bad_pdf), audit=False)
            rep = gb_audit.audit_pdf(str(bad_pdf))
            codes = {it["code"] for it in rep["issues"]}
            self.assertIn("ROUGHNESS_LINE_COLLISION", codes)

    def test_sw_read_part_collect_summary_and_units(self) -> None:
        import math
        import sw_read_part

        class _PseudoCallableAttr:
            def __init__(self, value):
                self._value = value

            def __call__(self):
                raise RuntimeError("(-2147352573, 'Member not found.', None, None)")

            def __repr__(self) -> str:
                return repr(self._value)

        class _MockSurface:
            def __init__(self, *, is_cyl=False, cyl_params=None, is_cone=False, cone_params=None):
                self._is_cyl = is_cyl
                self._cyl_params = cyl_params
                self._is_cone = is_cone
                self._cone_params = cone_params

            def IsCylinder(self):
                return self._is_cyl

            def CylinderParams(self):
                return self._cyl_params

            def IsCone(self):
                return self._is_cone

            def ConeParams(self):
                return self._cone_params

        class _MockFace:
            def __init__(self, surface, box_m, area_m2, sense):
                self._surface = surface
                self._box = box_m
                self._area = area_m2
                self._sense = sense

            def GetSurface(self):
                return self._surface

            def GetBox(self):
                return self._box

            def GetArea(self):
                return self._area

            def FaceInSurfaceSense(self):
                return self._sense

        class _MockBody:
            def __init__(self, name, box_m, faces):
                self.Name = name
                self._box = box_m
                self._faces = faces

            def GetBodyBox(self):
                return self._box

            def GetExtremePoint(self, dx, dy, dz, _x, _y, _z):
                px = self._box[3] if dx > 0 else self._box[0]
                py = self._box[4] if dy > 0 else self._box[1]
                pz = self._box[5] if dz > 0 else self._box[2]
                return (True, px, py, pz)

            def GetFaces(self):
                return self._faces

        class _MockDimension:
            def __init__(self, full_name, sys_val, dim_type=0, tol_type=0, tol_vals=(0.0, 0.0)):
                self.FullName = full_name
                self.SystemValue = sys_val
                self._type = dim_type
                self._tol_type = tol_type
                self._tol_vals = tol_vals

            def GetType(self):
                return self._type

            def GetToleranceType(self):
                return self._tol_type

            def GetToleranceValues(self):
                return self._tol_vals

        class _MockDispDim:
            def __init__(self, sel_name, dim, prefix="", suffix=""):
                self._sel_name = sel_name
                self._dim = dim
                self._prefix = prefix
                self._suffix = suffix

            def GetNameForSelection(self):
                return self._sel_name

            def GetDimension2(self, _idx):
                return self._dim

            def GetText(self, which):
                if which == 1:
                    return self._prefix
                if which == 2:
                    return self._suffix
                return ""

        class _MockFeature:
            def __init__(self, fid, name, ftype, disp_dims=None, sub_feats=None, suppressed=False):
                self._fid = fid
                self.Name = name
                self._ftype = ftype
                self._disp_dims = list(disp_dims or [])
                self._sub_feats = list(sub_feats or [])
                self._suppressed = suppressed
                self._next = None
                self._next_sub = None
                for i in range(len(self._sub_feats) - 1):
                    self._sub_feats[i]._next_sub = self._sub_feats[i + 1]

            def GetID(self):
                return self._fid

            def GetTypeName2(self):
                return self._ftype

            def IsSuppressed2(self, _which, _cfg):
                return (self._suppressed,)

            def GetFirstSubFeature(self):
                return self._sub_feats[0] if self._sub_feats else None

            def GetNextSubFeature(self):
                return self._next_sub

            def GetNextFeature(self):
                return self._next

            def GetFirstDisplayDimension(self):
                return self._disp_dims[0] if self._disp_dims else None

            def GetNextDisplayDimension(self, current):
                idx = self._disp_dims.index(current)
                return self._disp_dims[idx + 1] if idx + 1 < len(self._disp_dims) else None

        class _MockCustomPropMgr:
            def __init__(self, data):
                self._data = data

            def GetNames(self):
                return list(self._data.keys())

            def Get(self, key):
                return self._data.get(key, "")

        class _MockMassProp:
            Mass = 1.25
            Volume = 0.00016
            SurfaceArea = 0.025

            def CenterOfMass(self):
                return (0.01, 0.02, 0.03)

        class _MockExt:
            def __init__(self):
                self._mgrs = {
                    "": _MockCustomPropMgr({"PartNo": "GB-4-01"}),
                    "Default": _MockCustomPropMgr({"MaterialNote": "45钢"}),
                }

            def CustomPropertyManager(self, cfg=""):
                return self._mgrs.get(cfg)

            def CreateMassProperty(self):
                return _MockMassProp()

        class _MockCfgMgr:
            class ActiveConfiguration:
                Name = "Default"

        class _MockModel:
            MaterialIdName = "45"
            ConfigurationManager = _MockCfgMgr()
            Extension = _MockExt()

            def __init__(self, bodies, feats):
                self._bodies = bodies
                self._feats = feats
                for i in range(len(self._feats) - 1):
                    self._feats[i]._next = self._feats[i + 1]

            def GetType(self):
                return 1

            def GetPathName(self):
                return r"D:\mock\4.SLDPRT"

            def GetTitle(self):
                return "4.SLDPRT"

            def GetConfigurationNames(self):
                return ("Default",)

            def GetBodies2(self, _body_type, _visible_only):
                return self._bodies

            def GetPartBox(self, _visible_only):
                return (-0.01, -0.02, -0.03, 0.04, 0.03, 0.05)

            def FirstFeature(self):
                return self._feats[0] if self._feats else None

        # 验证伪可调用属性容错
        class _Host:
            bad = _PseudoCallableAttr("fallback")
            fn = lambda self, x: x + 1

        h = _Host()
        self.assertIsInstance(sw_read_part.get_com_member(h, "bad"), _PseudoCallableAttr)
        self.assertEqual(sw_read_part.get_com_member(h, "fn", 2), 3)
        self.assertEqual(sw_read_part.get_com_member(h, "missing", default="ok"), "ok")

        faces = [
            _MockFace(_MockSurface(is_cyl=True, cyl_params=(0, 0, 0, 0, 0, -1, 0.010)), [-0.01, -0.01, 0, 0.01, 0.01, 0.04], 0.002, False),
            _MockFace(_MockSurface(is_cyl=True, cyl_params=(0, 0, 0, 0, 0, 1, 0.025)), [-0.025, -0.025, 0, 0.025, 0.025, 0.04], 0.005, True),
            # 重复圆柱应去重
            _MockFace(_MockSurface(is_cyl=True, cyl_params=(0, 0, 0, 0, 0, 1, 0.025)), [-0.025, -0.025, 0, 0.025, 0.025, 0.04], 0.005, True),
            _MockFace(_MockSurface(is_cone=True, cone_params=(0, 0, 0.02, 0, 0, 1, math.radians(30.0))), [-0.02, -0.02, 0, 0.02, 0.02, 0.02], 0.001, True),
        ]
        body = _MockBody("Boss-Extrude1", [-0.025, -0.025, 0.0, 0.025, 0.025, 0.06], faces)

        d_lin = _MockDispDim("D1@Sketch1", _MockDimension("D1@Sketch1", 0.050, dim_type=0, tol_type=2, tol_vals=(-0.00002, 0.00002)), prefix="Φ")
        d_ang = _MockDispDim("D2@Sketch1", _MockDimension("D2@Sketch1", math.radians(45.0), dim_type=1))
        d_ext = _MockDispDim("D1@Boss-Extrude1", _MockDimension("D1@Boss-Extrude1", 0.060, dim_type=0))

        sketch_feat = _MockFeature(102, "Sketch1", "ProfileFeature", disp_dims=[d_lin, d_ang])
        # 即使顶层又出现同一个 ID 的特征，也应去重不重复提取
        sketch_dup = _MockFeature(102, "Sketch1", "ProfileFeature", disp_dims=[d_lin])
        boss_feat = _MockFeature(101, "Boss-Extrude1", "Extrusion", disp_dims=[d_ext], sub_feats=[sketch_feat])
        folder_feat = _MockFeature(1, "HistoryFolder", "HistoryFolder")

        model = _MockModel([body], [folder_feat, boss_feat, sketch_dup])
        mock_sw = types.SimpleNamespace(RevisionNumber="33.2.0")

        summary = sw_read_part.collect_part_summary(model, sw=mock_sw)
        self.assertEqual(summary["doc_type"], "part")
        self.assertEqual(summary["sw_revision"], "33.2.0")
        self.assertEqual(summary["custom_properties"]["PartNo"], "GB-4-01")
        self.assertEqual(summary["custom_properties"]["MaterialNote"], "45钢")
        self.assertEqual(summary["bounding_box_mm"]["method"], "exact")
        self.assertEqual(summary["bounding_box_mm"]["size_mm"], [50.0, 50.0, 60.0])
        self.assertAlmostEqual(summary["mass_properties"]["mass_g"], 1250.0)
        self.assertAlmostEqual(summary["mass_properties"]["volume_mm3"], 160000.0)

        # 圆柱面按直径降序且去重，轴向归一化为正
        self.assertEqual(len(summary["cylinders"]), 2)
        self.assertEqual(summary["cylinders"][0]["diameter_mm"], 50.0)
        self.assertEqual(summary["cylinders"][1]["diameter_mm"], 20.0)
        self.assertEqual(summary["cylinders"][1]["axis"], [0.0, 0.0, 1.0])
        self.assertEqual(len(summary["cones"]), 1)
        self.assertEqual(summary["cones"][0]["half_angle_deg"], 30.0)

        # 特征树过滤掉系统文件夹并包含子草图，同时去重
        feat_names = [f["name"] for f in summary["features"]]
        self.assertEqual(feat_names, ["Boss-Extrude1", "Sketch1"])

        dims = {d["name"]: d for d in summary["dimensions"]}
        self.assertEqual(set(dims.keys()), {"D1@Boss-Extrude1", "D1@Sketch1", "D2@Sketch1"})
        self.assertEqual(dims["D1@Sketch1"]["value"], 50.0)
        self.assertEqual(dims["D1@Sketch1"]["unit"], "mm")
        self.assertEqual(dims["D1@Sketch1"]["prefix"], "Φ")
        self.assertEqual(dims["D1@Sketch1"]["tolerance"]["min"], -0.02)
        self.assertEqual(dims["D1@Sketch1"]["tolerance"]["max"], 0.02)
        self.assertEqual(dims["D2@Sketch1"]["value"], 45.0)
        self.assertEqual(dims["D2@Sketch1"]["unit"], "deg")

    def test_sw_read_part_open_fallback_and_lifecycle(self) -> None:
        import io
        import json
        from PIL import Image
        import sw_read_part

        class _DummyVariant:
            def __init__(self, _vt, value):
                self.value = value

        fake_pythoncom = types.SimpleNamespace(VT_BYREF=0x4000, VT_I4=3, VT_DISPATCH=9)

        class _FakeModel:
            def __init__(self):
                self.views_called = []

            def GetType(self):
                return 1

            def GetPathName(self):
                return str(self.part_path)

            def GetTitle(self):
                return "mock_part.SLDPRT"

            def GetConfigurationNames(self):
                return ("Default",)

            def GetBodies2(self, _t, _v):
                return ()

            def GetPartBox(self, _v):
                return (0, 0, 0, 0.02, 0.01, 0.01)

            def FirstFeature(self):
                return None

            def ShowNamedView2(self, name, vid):
                self.views_called.append((name, vid))

            def ViewZoomtofit2(self):
                return True

            def GraphicsRedraw2(self):
                return True

            def ClearSelection2(self, _all):
                return True

            def SaveBMP(self, out_path, w, h):
                Image.new("RGB", (64, 48), (240, 240, 240)).save(out_path, format="BMP")
                return True

        fake_model = _FakeModel()

        class _FakeDynSW:
            def OpenDoc6(self, path, doc_type, options, cfg, err, warn):
                # 确认 Silent(1) | ReadOnly(2) == 3
                assert doc_type == 1
                assert options == 3
                return fake_model

            def ActivateDoc3(self, *args):
                return fake_model

        class _FakeSW:
            _oleobj_ = object()
            RevisionNumber = "33.2.0"

            def __init__(self, *, existing=None):
                self._existing = existing
                self.closed_titles = []

            def GetOpenDocumentByName(self, _path):
                return self._existing

            def OpenDoc6(self, *args):
                raise TypeError("makepy [out] long TypeError")

            def CloseDoc(self, title):
                self.closed_titles.append(title)

        fake_win32 = types.SimpleNamespace(
            dynamic=types.SimpleNamespace(DumbDispatch=lambda _ole, _pid: _FakeDynSW())
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            part_file = tmp_dir / "mock_part.SLDPRT"
            part_file.write_bytes(b"mock")
            fake_model.part_path = part_file

            # 1) 未预先打开：OpenDoc6 TypeError 自动回退 DumbDispatch，导出预览转 PNG，且结束时 CloseDoc
            sw1 = _FakeSW(existing=None)
            with mock.patch.object(sw_read_part, "_import_com_dependencies", return_value=(fake_pythoncom, fake_win32, _DummyVariant)), \
                 mock.patch.object(sw_read_part, "_connect_solidworks", return_value=sw1):
                res1 = sw_read_part.read_solidworks_part(
                    part_file,
                    preview_dir=tmp_dir / "previews",
                    views=("front", "isometric"),
                    close_if_opened=True,
                )
            self.assertFalse(res1["was_already_open"])
            self.assertEqual(sw1.closed_titles, ["mock_part.SLDPRT"])
            self.assertEqual(len(res1["previews"]), 2)
            for item in res1["previews"]:
                self.assertTrue(item["path"].endswith(".png"))
                self.assertTrue(Path(item["path"]).is_file())

            # 2) 已在 SolidWorks 中打开：绝不调用 CloseDoc
            sw2 = _FakeSW(existing=fake_model)
            with mock.patch.object(sw_read_part, "_import_com_dependencies", return_value=(fake_pythoncom, fake_win32, _DummyVariant)), \
                 mock.patch.object(sw_read_part, "_connect_solidworks", return_value=sw2):
                res2 = sw_read_part.read_solidworks_part(part_file, close_if_opened=True)
            self.assertTrue(res2["was_already_open"])
            self.assertEqual(sw2.closed_titles, [])

        # 3) CLI --json 纯 JSON 输出验证
        fake_payload = {
            "title": "4.SLDPRT",
            "doc_type": "part",
            "bounding_box_mm": {"size_mm": [50.0, 50.0, 60.0]},
            "dimensions": [{"name": "D1@Sketch1", "value": 50.0, "unit": "mm", "feature": "Sketch1"}],
            "summary_counts": {"dimensions": 1, "cylinders": 0},
        }
        buf = io.StringIO()
        with mock.patch.object(sw_read_part, "read_solidworks_part", return_value=fake_payload), \
             mock.patch("sys.stdout", buf):
            rc = sw_read_part.main(["fake.SLDPRT", "--json"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["title"], "4.SLDPRT")
        self.assertEqual(parsed["dimensions"][0]["value"], 50.0)

    def test_sw_read_part_env_diagnostics_and_structured_errors(self) -> None:
        import builtins
        import io
        import json
        import sw_read_part

        # 1) --check-env --json（全模拟只读探测，不触发真实注册表/COM）
        buf_env = io.StringIO()
        with mock.patch.object(sw_read_part.os, "name", "nt"), \
             mock.patch.object(sw_read_part, "_has_module", side_effect=lambda m: m in {"win32com", "pythoncom", "PIL"}), \
             mock.patch.object(sw_read_part, "_is_sw_progid_registered", return_value=True), \
             mock.patch("sys.stdout", buf_env):
            rc_env = sw_read_part.main(["--check-env", "--json"])
        self.assertEqual(rc_env, 0)
        env_data = json.loads(buf_env.getvalue())
        self.assertTrue(env_data["ok"])
        self.assertTrue(env_data["is_windows"])
        self.assertTrue(env_data["pywin32_installed"])
        self.assertTrue(env_data["pillow_installed"])
        self.assertTrue(env_data["solidworks_progid_registered"])
        self.assertTrue(env_data["can_read_sldprt"])
        self.assertEqual(env_data["fallback_options"], [])

        # 2) 非 Windows 系统降级：UNSUPPORTED_OS
        buf_os = io.StringIO()
        err_os = io.StringIO()
        with mock.patch.object(sw_read_part.os, "name", "posix"), \
             mock.patch("sys.stdout", buf_os), \
             mock.patch("sys.stderr", err_os):
            rc_os = sw_read_part.main(["fake.SLDPRT", "--json"])
        self.assertEqual(rc_os, 2)
        os_data = json.loads(buf_os.getvalue())
        self.assertFalse(os_data["ok"])
        self.assertEqual(os_data["error_code"], "UNSUPPORTED_OS")
        self.assertTrue(os_data["remediation"])
        self.assertTrue(len(os_data["fallback_options"]) >= 1)

        # 3) 缺少 pywin32 降级：MISSING_PYWIN32
        real_import = builtins.__import__

        def _fail_pywin32_import(name, globals=None, locals=None, fromlist=(), level=0):
            if name in {"pythoncom", "win32com"} or name.startswith("win32com."):
                raise ImportError(f"mock missing {name}")
            return real_import(name, globals, locals, fromlist, level)

        buf_pyw = io.StringIO()
        err_pyw = io.StringIO()
        with mock.patch.object(sw_read_part.os, "name", "nt"), \
             mock.patch.object(builtins, "__import__", side_effect=_fail_pywin32_import), \
             mock.patch("sys.stdout", buf_pyw), \
             mock.patch("sys.stderr", err_pyw):
            rc_pyw = sw_read_part.main(["fake.SLDPRT", "--json"])
        self.assertEqual(rc_pyw, 2)
        pyw_data = json.loads(buf_pyw.getvalue())
        self.assertFalse(pyw_data["ok"])
        self.assertEqual(pyw_data["error_code"], "MISSING_PYWIN32")
        self.assertIn("pip install pywin32", pyw_data["remediation"])
        self.assertTrue(len(pyw_data["fallback_options"]) >= 1)

        # 4) 未安装 SolidWorks 降级：SW_NOT_INSTALLED_OR_UNAVAILABLE
        fake_pythoncom = types.SimpleNamespace(
            CoInitialize=lambda: None,
            VT_BYREF=0x4000,
            VT_I4=3,
            VT_DISPATCH=9,
        )

        def _raise_no_active(_prog_id):
            raise RuntimeError("Operation unavailable")

        def _raise_invalid_class(_prog_id):
            raise RuntimeError("(-2147221005, 'Invalid class string', None, None)")

        fake_win32 = types.SimpleNamespace(
            GetActiveObject=_raise_no_active,
            dynamic=types.SimpleNamespace(
                Dispatch=_raise_invalid_class,
                DumbDispatch=lambda obj, _pid: obj,
            ),
        )
        buf_sw = io.StringIO()
        err_sw = io.StringIO()
        with mock.patch.object(sw_read_part.os, "name", "nt"), \
             mock.patch.object(sw_read_part, "_import_com_dependencies", return_value=(fake_pythoncom, fake_win32, object)), \
             mock.patch("sys.stdout", buf_sw), \
             mock.patch("sys.stderr", err_sw):
            rc_sw = sw_read_part.main(["fake.SLDPRT", "--json"])
        self.assertEqual(rc_sw, 2)
        sw_data = json.loads(buf_sw.getvalue())
        self.assertFalse(sw_data["ok"])
        self.assertEqual(sw_data["error_code"], "SW_NOT_INSTALLED_OR_UNAVAILABLE")
        self.assertTrue(sw_data["remediation"])
        self.assertTrue(len(sw_data["fallback_options"]) >= 1)

    def test_sw_read_part_active_and_typelib_fallback(self) -> None:
        import io
        import json
        import sw_read_part

        fake_pythoncom = types.SimpleNamespace(
            CoInitialize=lambda: None,
            VT_BYREF=0x4000,
            VT_I4=3,
            VT_DISPATCH=9,
        )

        class _FakeChild:
            _oleobj_ = object()

        class _WrappedChild:
            def __init__(self, inner):
                self._inner = inner

        class _FakeDoc:
            def __init__(self, doc_type=1, path=r"C:\Temp\17.SLDPRT", title="17"):
                self._doc_type = doc_type
                self._path = path
                self._title = title

            def GetType(self):
                return self._doc_type

            def GetPathName(self):
                return self._path

            def GetTitle(self):
                return self._title

            def GetConfigurationNames(self):
                return ("Default",)

            def GetBodies2(self, _t, _v):
                return ()

            def GetPartBox(self, _v):
                return (0, 0, 0, 0.1, 0.05, 0.05)

            def FirstFeature(self):
                return None

        class _FakeSW:
            RevisionNumber = "33.3.0"

            def __init__(self, *, active=None, docs=()):
                self._active = active
                self._docs = docs
                self.closed_titles = []
                self.visible_set = False

            @property
            def Visible(self):
                return self.visible_set

            @Visible.setter
            def Visible(self, val):
                self.visible_set = bool(val)

            @property
            def ActiveDoc(self):
                return self._active

            def GetDocuments(self):
                return self._docs

            def GetOpenDocumentByName(self, _path):
                return None

            def OpenDoc6(self, *args):
                raise AssertionError("已打开文档不应重复调用 OpenDoc6")

            def CloseDoc(self, title):
                self.closed_titles.append(title)

        def _fake_dumb_dispatch(ole, prog_id):
            if prog_id == "SldWorks.Dispatch":
                return _WrappedChild(ole)
            return ole

        # 1) 验证 get_com_member 自动包装带 _oleobj_ 的子 COM 对象
        holder = types.SimpleNamespace(child=lambda: _FakeChild())
        fake_win32_child = types.SimpleNamespace(
            dynamic=types.SimpleNamespace(DumbDispatch=_fake_dumb_dispatch)
        )
        with mock.patch.object(sw_read_part, "_import_com_dependencies", return_value=(fake_pythoncom, fake_win32_child, object)):
            wrapped = sw_read_part.get_com_member(holder, "child")
        self.assertIsInstance(wrapped, _WrappedChild)

        # 2) 验证 GetActiveObject 报 TYPE_E_ELEMENTNOTFOUND 且进程运行中时，回退 Dispatch 附着读取活动零件且不 CloseDoc
        doc1 = _FakeDoc(doc_type=1, path=r"C:\Work\sample_part.SLDPRT", title="sample_part")
        sw_active = _FakeSW(active=doc1)

        def _raise_type_elem(_prog):
            raise RuntimeError("(-2147319765, 'Element not found (TYPE_E_ELEMENTNOTFOUND)', None, None)")

        fake_win32 = types.SimpleNamespace(
            GetActiveObject=_raise_type_elem,
            dynamic=types.SimpleNamespace(
                Dispatch=lambda _prog: sw_active,
                DumbDispatch=lambda obj, _pid: obj,
            ),
        )
        buf = io.StringIO()
        with mock.patch.object(sw_read_part.os, "name", "nt"), \
             mock.patch.object(sw_read_part, "_import_com_dependencies", return_value=(fake_pythoncom, fake_win32, object)), \
             mock.patch.object(sw_read_part, "_is_solidworks_process_running", return_value=True), \
             mock.patch("sys.stdout", buf):
            rc = sw_read_part.main(["--active", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["title"], "sample_part")
        self.assertTrue(payload["was_already_open"])
        self.assertEqual(sw_active.closed_titles, [])
        self.assertFalse(sw_active.visible_set)

        # 3) ActiveDoc 为空时从 GetDocuments() 选中零件；无打开文档时返回 SW_NO_ACTIVE_DOCUMENT
        sw_from_list = _FakeSW(active=None, docs=(_FakeDoc(doc_type=3, title="drw"), doc1))
        fake_win32_list = types.SimpleNamespace(
            GetActiveObject=lambda _p: sw_from_list,
            dynamic=types.SimpleNamespace(DumbDispatch=lambda obj, _pid: obj),
        )
        with mock.patch.object(sw_read_part.os, "name", "nt"), \
             mock.patch.object(sw_read_part, "_import_com_dependencies", return_value=(fake_pythoncom, fake_win32_list, object)), \
             mock.patch.object(sw_read_part, "_is_solidworks_process_running", return_value=True):
            res_list = sw_read_part.read_active_solidworks_part()
        self.assertEqual(res_list["title"], "sample_part")

        sw_empty = _FakeSW(active=None, docs=())
        fake_win32_empty = types.SimpleNamespace(
            GetActiveObject=lambda _p: sw_empty,
            dynamic=types.SimpleNamespace(DumbDispatch=lambda obj, _pid: obj),
        )
        buf_no_doc = io.StringIO()
        err_no_doc = io.StringIO()
        with mock.patch.object(sw_read_part.os, "name", "nt"), \
             mock.patch.object(sw_read_part, "_import_com_dependencies", return_value=(fake_pythoncom, fake_win32_empty, object)), \
             mock.patch("sys.stdout", buf_no_doc), \
             mock.patch("sys.stderr", err_no_doc):
            rc_empty = sw_read_part.main(["--active", "--json"])
        self.assertEqual(rc_empty, 2)
        self.assertEqual(json.loads(buf_no_doc.getvalue())["error_code"], "SW_NO_ACTIVE_DOCUMENT")

        # 4) _open_document_readonly 通过路径归一化复用已打开文档，不调用 OpenDoc6（含 POSIX normcase 不转小写场景）
        with tempfile.TemporaryDirectory() as tmp:
            part_file = Path(tmp) / "17.SLDPRT"
            part_file.write_bytes(b"mock")
            doc_open = _FakeDoc(doc_type=1, path=str(part_file).lower(), title="17")
            sw_reuse = _FakeSW(active=doc_open)
            model, was_open = sw_read_part._open_document_readonly(
                sw_reuse,
                part_file,
                pythoncom=fake_pythoncom,
                win32com_client=fake_win32_list,
                VARIANT=object,
            )
            self.assertTrue(was_open)
            self.assertIs(model, doc_open)

            with mock.patch.object(sw_read_part.os.path, "normcase", side_effect=lambda p: p):
                model_posix, was_open_posix = sw_read_part._open_document_readonly(
                    sw_reuse,
                    part_file,
                    pythoncom=fake_pythoncom,
                    win32com_client=fake_win32_list,
                    VARIANT=object,
                )
            self.assertTrue(was_open_posix)
            self.assertIs(model_posix, doc_open)

    def test_install_skill_discovery_and_install(self) -> None:
        import io
        import install_skill

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            localapp = root / "localappdata"

            # 构造豆包真实目录与常见误装目录、Claude 目录
            doubao_ws = localapp / "Doubao" / "User Data" / "Default" / ".doubao" / "agent_mode" / "workspace"
            doubao_ws.mkdir(parents=True)
            (home / "Doubao" / "skills" / "gb-drawing-kit").mkdir(parents=True)
            (home / ".claude").mkdir(parents=True)

            disc = install_skill.discover_skill_targets(
                home=home,
                localappdata=localapp,
                platform_name="nt",
            )
            self.assertTrue(disc["clients"]["doubao"]["client_detected"])
            self.assertTrue(disc["clients"]["claude"]["client_detected"])
            self.assertTrue(disc["clients"]["doubao"]["misplaced_dir"].endswith(str(Path("Doubao") / "skills" / "gb-drawing-kit")))
            self.assertTrue(any(".user_skills" in w for w in disc["warnings"]))

            repo_root = Path(__file__).resolve().parent.parent
            dry_res = install_skill.install_skill_to_target(
                repo_root,
                disc["clients"]["doubao"]["target_parent"],
                dry_run=True,
            )
            self.assertEqual(dry_res["status"], "dry_run")
            self.assertGreater(dry_res["copied_files"], 5)
            self.assertFalse((Path(disc["clients"]["doubao"]["target_dir"]) / "SKILL.md").exists())

            inst_res = install_skill.install_skill_to_target(
                repo_root,
                disc["clients"]["doubao"]["target_parent"],
                dry_run=False,
            )
            self.assertEqual(inst_res["status"], "installed")
            self.assertTrue(inst_res["verified"])
            self.assertTrue((Path(disc["clients"]["doubao"]["target_dir"]) / "SKILL.md").is_file())
            self.assertTrue((Path(disc["clients"]["doubao"]["target_dir"]) / "scripts" / "install_skill.py").is_file())
            self.assertTrue((Path(disc["clients"]["doubao"]["target_dir"]) / "scripts" / "step_read_part.py").is_file())

            # 源目录与目标目录相同时返回 already_in_place
            same_res = install_skill.install_skill_to_target(repo_root, repo_root.parent)
            self.assertEqual(same_res["status"], "already_in_place")
            self.assertTrue(same_res["verified"])

            # 同时存在 doubao 与其他客户端时，--install-deps 仍始终以 source_dir 执行 editable 安装
            fake_disc = {
                "skill_name": install_skill.SKILL_NAME,
                "clients": {
                    "doubao": {
                        "label": "豆包",
                        "client_detected": True,
                        "target_parent": str(localapp / "DoubaoSkills"),
                        "target_dir": str(localapp / "DoubaoSkills" / "gb-drawing-kit"),
                        "skill_installed": False,
                    },
                    "claude": {
                        "label": "Claude Code",
                        "client_detected": True,
                        "target_parent": str(home / ".claude" / "skills"),
                        "target_dir": str(home / ".claude" / "skills" / "gb-drawing-kit"),
                        "skill_installed": False,
                    },
                },
                "warnings": [],
            }
            called_pip_dirs: list[Path] = []
            with mock.patch.object(install_skill, "discover_skill_targets", return_value=fake_disc), \
                 mock.patch.object(install_skill, "_default_source_dir", return_value=repo_root), \
                 mock.patch("sys.stdout", io.StringIO()), \
                 mock.patch.object(
                     install_skill,
                     "_run_pip_editable_install",
                     side_effect=lambda p: (called_pip_dirs.append(Path(p)) or {"command": "pip", "returncode": 0, "stdout_tail": "", "stderr_tail": ""}),
                 ):
                rc_inst = install_skill.main(["--target", "auto", "--install-deps", "--json"])
            self.assertEqual(rc_inst, 0)
            self.assertEqual(called_pip_dirs, [repo_root.resolve()])

    def test_step_read_part_check_env_and_missing_ocp_fallback(self) -> None:
        import io
        import json
        import step_read_part

        env_info = step_read_part.check_step_environment()
        self.assertTrue(env_info["ok"])
        self.assertIn("can_read_step", env_info)
        self.assertIn("ocp_installed", env_info)
        self.assertNotIn("auto_install_ocp_allowed", env_info)

        # 1) Python 3.14 不兼容 OCP 时提示勿在当前环境强装；Python 3.11 兼容时正常引导 python -m pip 安装
        buf = io.StringIO()
        err = io.StringIO()
        with mock.patch.object(step_read_part, "_has_module", return_value=False), \
             mock.patch.object(step_read_part, "discover_ocp_python", return_value=None), \
             mock.patch.object(step_read_part.sys, "version_info", (3, 14, 0, "alpha", 1)), \
             mock.patch.dict(os.environ, {}, clear=False), \
             mock.patch("sys.stdout", buf), \
             mock.patch("sys.stderr", err):
            os.environ.pop("GB_STEP_PYTHON", None)
            env_py314 = step_read_part.check_step_environment()
            self.assertFalse(env_py314["can_read_step"])
            self.assertFalse(env_py314["python_supports_ocp"])
            self.assertIn("请勿在当前环境强行安装", env_py314["remediation"])
            rc = step_read_part.main(["fake.step", "--json"])
        self.assertEqual(rc, 2)
        payload = json.loads(buf.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error_code"], "MISSING_OCP")
        self.assertIn("请勿在当前环境强行安装", payload["remediation"])
        self.assertTrue(len(payload["fallback_options"]) >= 1)

        with mock.patch.object(step_read_part, "_has_module", return_value=False), \
             mock.patch.object(step_read_part, "discover_ocp_python", return_value=None), \
             mock.patch.object(step_read_part.sys, "version_info", (3, 11, 9, "final", 0)), \
             mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GB_STEP_PYTHON", None)
            env_py311 = step_read_part.check_step_environment()
            self.assertTrue(env_py311["python_supports_ocp"])
            self.assertIn("python -m pip install", env_py311["remediation"])
            self.assertNotIn("严禁", env_py311["remediation"])

        # 2) GB_STEP_PYTHON 有效（含单文件 .pyd/.so 扩展模块兼容）与无效路径告警
        with tempfile.TemporaryDirectory() as tmp_env:
            fake_root = Path(tmp_env) / "venv-fake"
            if os.name == "nt":
                fake_py = fake_root / "Scripts" / "python.exe"
                fake_site = fake_root / "Lib" / "site-packages"
                fake_single_ext = fake_site / "OCP.cp311-win_amd64.pyd"
            else:
                fake_py = fake_root / "bin" / "python"
                fake_site = fake_root / "lib" / "python3.11" / "site-packages"
                fake_single_ext = fake_site / "OCP.cpython-311-x86_64-linux-gnu.so"
            fake_py.parent.mkdir(parents=True, exist_ok=True)
            fake_py.write_text("", encoding="utf-8")
            fake_site.mkdir(parents=True, exist_ok=True)
            fake_single_ext.write_text("", encoding="utf-8")

            with mock.patch.dict(os.environ, {"GB_STEP_PYTHON": str(fake_py)}), \
                 mock.patch.object(step_read_part, "_has_module", return_value=False):
                discovered = step_read_part.discover_ocp_python()
                self.assertEqual(discovered, str(fake_py.resolve()))
                env_disc = step_read_part.check_step_environment()
                self.assertEqual(env_disc["discovered_ocp_python"], str(fake_py.resolve()))
                self.assertIn(str(fake_py.resolve()), env_disc["remediation"])
                self.assertNotIn("step_python_env_warning", env_disc)

            bad_py = Path(tmp_env) / "nonexistent_python.exe"
            with mock.patch.dict(os.environ, {"GB_STEP_PYTHON": str(bad_py)}), \
                 mock.patch.object(step_read_part, "_has_module", return_value=False):
                env_bad = step_read_part.check_step_environment()
                self.assertIn("step_python_env_warning", env_bad)
                self.assertIn("不存在", env_bad["step_python_env_warning"])

        # 验证 _match_gb1095_keyway 查表无需引入 matplotlib
        kw_res = step_read_part._match_gb1095_keyway(40.0, 12.0, 5.0)
        self.assertIsNotNone(kw_res)
        self.assertIn("b=12", kw_res)

        # 验证第一角投影四视图坐标系均满足右手正交基
        views = step_read_part._make_first_angle_view_axes({"front_view_dir": [0.0, 0.0, 1.0], "front_x_dir": [1.0, 0.0, 0.0]})
        for vname, (ve, vx, vy) in views.items():
            cross = step_read_part._vec_cross(ve, vx)
            self.assertAlmostEqual(step_read_part._vec_dot(cross, vy), 1.0, places=5, msg=vname)

        # 验证同轴 180° 半圆柱合并且不误合并不同轴段
        raw = [
            {
                "diameter_mm": 40.0, "radius_mm": 20.0, "role": "outer",
                "axis": [1.0, 0.0, 0.0], "axis_point_mm": [0.0, 0.0, 0.0],
                "axial_range_mm": [0.0, 50.0], "length_mm": 50.0, "sweep_deg": 180.0, "area_mm2": 3141.5,
            },
            {
                "diameter_mm": 40.0, "radius_mm": 20.0, "role": "outer",
                "axis": [1.0, 0.0, 0.0], "axis_point_mm": [0.0, 0.0, 0.0],
                "axial_range_mm": [0.0, 50.0], "length_mm": 50.0, "sweep_deg": 180.0, "area_mm2": 3141.5,
            },
            {
                "diameter_mm": 40.0, "radius_mm": 20.0, "role": "outer",
                "axis": [1.0, 0.0, 0.0], "axis_point_mm": [0.0, 0.0, 0.0],
                "axial_range_mm": [80.0, 100.0], "length_mm": 20.0, "sweep_deg": 360.0, "area_mm2": 2513.2,
            },
        ]
        merged = step_read_part._merge_coaxial_cylinders(raw)
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["total_sweep_deg"], 360.0)
        self.assertEqual(merged[0]["face_count"], 2)

    def test_step_read_part_end_to_end_hlr_dxf_and_underlay(self) -> None:
        import dxf_summary
        from gb_drawing_kit import GBDrawingSheet
        import gb_spatial_cutting
        import step_read_part

        env_info = step_read_part.check_step_environment()
        if not env_info["can_read_step"]:
            self.skipTest("当前环境未安装 cadquery-ocp，跳过 OCP 端到端 STEP 测试")

        from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
        from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
        from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)

            # 1) 验证内置 gb_spatial_cutting 导出的 AP214 STEP 文件也可无损读入
            cutter_spec = gb_spatial_cutting.ToolAnglesSpec()
            cutter_res = gb_spatial_cutting.build_oblique_cutter_body(cutter_spec)
            cutter_step = tmp_dir / "cutter.step"
            gb_spatial_cutting.export_polyhedron_step(cutter_res["polyhedron"], str(cutter_step))
            cutter_sum = step_read_part.read_step_part(cutter_step)
            self.assertTrue(cutter_sum["ok"])
            self.assertGreater(cutter_sum["mass_properties"]["volume_mm3"], 100.0)

            # 2) 用 OCP 构造一个带通孔的阶梯圆柱 STEP 零件，跑通 摘要 -> HLR DXF -> dxf_summary -> GBDrawingSheet
            ax_x = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0))
            c1 = BRepPrimAPI_MakeCylinder(ax_x, 20.0, 30.0).Shape()
            ax_x2 = gp_Ax2(gp_Pnt(30.0, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0))
            c2 = BRepPrimAPI_MakeCylinder(ax_x2, 12.0, 25.0).Shape()
            fused = BRepAlgoAPI_Fuse(c1, c2).Shape()
            hole = BRepPrimAPI_MakeCylinder(ax_x, 4.25, 55.0).Shape()
            part = BRepAlgoAPI_Cut(fused, hole).Shape()

            step_path = tmp_dir / "stepped_sleeve.step"
            writer = STEPControl_Writer()
            writer.Transfer(part, STEPControl_AsIs)
            writer.Write(str(step_path))

            preview_dir = tmp_dir / "previews"
            dxf_path = tmp_dir / "sleeve_hlr.dxf"
            res = step_read_part.read_step_part(
                step_path,
                preview_dir=preview_dir,
                dxf_out=dxf_path,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["bounding_box_mm"]["size"], [55.0, 40.0, 40.0])
            self.assertTrue(res["detected_features"]["is_rotational_part"])
            holes = res["detected_features"]["holes"]
            self.assertEqual(len(holes), 1)
            self.assertAlmostEqual(holes[0]["diameter_mm"], 8.5, places=2)
            self.assertIn("M10", holes[0].get("thread_hint", ""))

            png_preview = Path(res["preview_images"]["overview_4view"])
            self.assertTrue(png_preview.is_file() and png_preview.stat().st_size > 10000)
            self.assertTrue(dxf_path.is_file())

            # 3) dxf_summary 自动聚类 3 个第一角视图 + GBDrawingSheet 叠加导出 PDF
            dxf_sum = dxf_summary.summarize_dxf(str(dxf_path))
            self.assertEqual(dxf_sum["units_code"], 4)
            self.assertEqual(dxf_sum["view_count"], 3)

            front_bb = res["hlr_dxf"]["views"]["front"]["bbox_mm"]
            clip_bb = res["hlr_dxf"]["views"]["front"]["clip_box_mm"]
            sheet = GBDrawingSheet("A4H", gb_strict_margin=True, view_scale=1.0)
            sheet.draw_border_and_title_block(title="套筒", material="45钢", scale_text="1:1")
            sheet.draw_dxf_underlay(
                str(dxf_path),
                target_origin=(80.0, 130.0),
                scale=1.0,
                clip_box=(clip_bb[0] - 1.0, clip_bb[1] - 1.0, clip_bb[2] + 1.0, clip_bb[3] + 1.0),
                source_origin=(front_bb[0], front_bb[1]),
            )
            pdf_out = tmp_dir / "sleeve_out.pdf"
            save_res = sheet.save(str(pdf_out), png_path=str(tmp_dir / "sleeve_out.png"), dpi=120)
            self.assertTrue(Path(save_res["pdf"]).is_file() and Path(save_res["pdf"]).stat().st_size > 2000)

    def test_audit_section_unpaired_reverse_error(self) -> None:
        from gb_drawing_kit import GBDrawingSheet
        from gb_templates import draw_keyway_section_view, draw_stepped_shaft
        from gb_audit import audit_pdf

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # 1) 仅有移出断面 A—A、主视图缺剖切符号 A -> 必报 SECTION_UNPAIRED_LABEL (ERROR)
            s_bad = GBDrawingSheet("A3", gb_strict_margin=True, view_scale=1.0)
            s_bad.draw_border_and_title_block(title="测试轴", material="45钢", scale_text="1:1")
            draw_stepped_shaft(
                s_bad,
                origin=(70.0, 180.0),
                segments=[{"diameter": 40.0, "length": 50.0}, {"diameter": 50.0, "length": 60.0}],
                scale=1.0,
            )
            draw_keyway_section_view(
                s_bad,
                center=(300.0, 180.0),
                d_mm=40.0,
                b_mm=12.0,
                t1_mm=5.0,
                scale=1.0,
                label="A—A",
            )
            bad_pdf = tmp_dir / "unpaired_section.pdf"
            s_bad.save(str(bad_pdf), audit=False)
            rep_bad = audit_pdf(str(bad_pdf))
            sec_errs = [it for it in rep_bad["issues"] if it["code"] == "SECTION_UNPAIRED_LABEL" and it["severity"] == "ERROR"]
            self.assertGreaterEqual(len(sec_errs), 1)

            # 2) 主视图配齐 add_section_cut(..., label="A") -> 无 SECTION_UNPAIRED_LABEL
            s_ok = GBDrawingSheet("A3", gb_strict_margin=True, view_scale=1.0)
            s_ok.draw_border_and_title_block(title="测试轴", material="45钢", scale_text="1:1")
            draw_stepped_shaft(
                s_ok,
                origin=(70.0, 180.0),
                segments=[{"diameter": 40.0, "length": 50.0}, {"diameter": 50.0, "length": 60.0}],
                scale=1.0,
            )
            s_ok.add_section_cut(p1=(90.0, 204.0), p2=(90.0, 156.0), label="A", arrow_side="left")
            draw_keyway_section_view(
                s_ok,
                center=(300.0, 180.0),
                d_mm=40.0,
                b_mm=12.0,
                t1_mm=5.0,
                scale=1.0,
                label="A—A",
            )
            ok_pdf = tmp_dir / "paired_section.pdf"
            s_ok.save(str(ok_pdf), audit=False)
            rep_ok = audit_pdf(str(ok_pdf))
            sec_any = [it for it in rep_ok["issues"] if it["code"] == "SECTION_UNPAIRED_LABEL"]
            self.assertEqual(sec_any, [])

    def test_audit_closed_dim_chain_detection(self) -> None:
        from gb_drawing_kit import GBDrawingSheet
        from gb_templates import draw_stepped_shaft
        from gb_audit import audit_pdf

        def _make_chain_pdf(path: Path, mode: str) -> None:
            sheet = GBDrawingSheet("A3", gb_strict_margin=True, view_scale=1.0)
            sheet.draw_border_and_title_block(title="阶梯轴", material="45钢", scale_text="1:1")
            draw_stepped_shaft(
                sheet,
                origin=(100.0, 160.0),
                segments=[
                    {"diameter": 40.0, "length": 50.0},
                    {"diameter": 50.0, "length": 30.0},
                    {"diameter": 45.0, "length": 40.0},
                ],
                scale=1.0,
            )
            # 上方分段尺寸
            if mode == "closed":
                sheet.add_linear_dim((100.0, 180.0), (150.0, 180.0), offset=25.0, text="50")
                sheet.add_linear_dim((150.0, 185.0), (180.0, 185.0), offset=20.0, text="30")
                sheet.add_linear_dim((180.0, 182.5), (220.0, 182.5), offset=22.5, text="40")
            elif mode == "open":
                sheet.add_linear_dim((100.0, 180.0), (150.0, 180.0), offset=25.0, text="50")
                sheet.add_linear_dim((180.0, 182.5), (220.0, 182.5), offset=22.5, text="40")
            elif mode == "reference":
                sheet.add_linear_dim((100.0, 180.0), (150.0, 180.0), offset=25.0, text="50")
                sheet.add_linear_dim((150.0, 185.0), (180.0, 185.0), offset=20.0, text="(30)")
                sheet.add_linear_dim((180.0, 182.5), (220.0, 182.5), offset=22.5, text="40")
            # 下方总长 120
            sheet.add_linear_dim((100.0, 140.0), (220.0, 140.0), offset=-25.0, text="120")
            sheet.save(str(path), audit=False)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            p_closed = tmp_dir / "closed.pdf"
            p_open = tmp_dir / "open.pdf"
            p_ref = tmp_dir / "ref.pdf"
            _make_chain_pdf(p_closed, "closed")
            _make_chain_pdf(p_open, "open")
            _make_chain_pdf(p_ref, "reference")

            rep_closed = audit_pdf(str(p_closed))
            closed_errs = [it for it in rep_closed["issues"] if it["code"] == "CLOSED_DIM_CHAIN" and it["severity"] == "ERROR"]
            self.assertGreaterEqual(len(closed_errs), 1)

            rep_open = audit_pdf(str(p_open))
            self.assertEqual([it for it in rep_open["issues"] if it["code"] == "CLOSED_DIM_CHAIN"], [])

            rep_ref = audit_pdf(str(p_ref))
            self.assertEqual([it for it in rep_ref["issues"] if it["code"] == "CLOSED_DIM_CHAIN"], [])

    def test_sw_read_part_feature_alerts(self) -> None:
        import sw_read_part

        cyls_worm = [
            {"body": "Body1", "diameter_mm": 88.0, "axis": [1.0, 0.0, 0.0], "face_box_mm": [216.5, -44.0, -44.0, 318.0, 44.0, 44.0]},
            {"body": "Body1", "diameter_mm": 40.0, "axis": [1.0, 0.0, 0.0], "face_box_mm": [0.0, -20.0, -20.0, 52.0, 20.0, 20.0]},
            {"body": "Body1", "diameter_mm": 37.5, "axis": [1.0, 0.0, 0.0], "face_box_mm": [3.0, -18.75, -18.75, 4.7, 18.75, 18.75]},
        ]
        feats_worm = [
            {"name": "螺旋线/涡状线1", "type": "Helix", "parent": None, "suppressed": False},
            {"name": "键槽切除", "type": "ICE", "parent": None, "suppressed": False},
        ]
        alerts = sw_read_part._analyze_feature_alerts(cyls_worm, [], feats_worm)
        self.assertFalse(alerts["requires_hlr_underlay"])
        self.assertTrue(alerts["optional_hlr_recommended"])
        self.assertEqual(alerts["recommended_pipeline"], "sw_parametric_direct_or_optional_hlr")
        self.assertEqual(len(alerts["narrow_grooves"]), 1)
        self.assertAlmostEqual(alerts["narrow_grooves"][0]["diameter_mm"], 37.5, places=2)
        self.assertAlmostEqual(alerts["narrow_grooves"][0]["axial_length_mm"], 1.7, places=2)
        cats = {cf["category"] for cf in alerts["complex_features"]}
        self.assertIn("helical_or_worm", cats)
        self.assertIn("keyway_or_slot_cut", cats)
        self.assertTrue(any("螺旋" in w for w in alerts["warnings"]))

        # 含齿轮/花键/普通扫描/键槽/螺纹/窄槽的阶梯轴：不强推 STEP/OCP，直接走 SW 参数化直读
        cyls_shaft_keyway = [
            {"body": "Body1", "diameter_mm": 50.0, "axis": [1.0, 0.0, 0.0], "face_box_mm": [0.0, -25.0, -25.0, 40.0, 25.0, 25.0]},
            {"body": "Body1", "diameter_mm": 40.0, "axis": [1.0, 0.0, 0.0], "face_box_mm": [40.0, -20.0, -20.0, 80.0, 20.0, 20.0]},
            {"body": "Body1", "diameter_mm": 37.0, "axis": [1.0, 0.0, 0.0], "face_box_mm": [38.0, -18.5, -18.5, 40.0, 18.5, 18.5]},
        ]
        feats_shaft_keyway = [
            {"name": "凸台-拉伸1", "type": "Extrusion", "parent": None, "suppressed": False},
            {"name": "直齿圆柱齿轮", "type": "Extrusion", "parent": None, "suppressed": False},
            {"name": "矩形花键", "type": "Cut", "parent": None, "suppressed": False},
            {"name": "油管扫描1", "type": "Sweep", "parent": None, "suppressed": False},
            {"name": "键槽切除", "type": "ICE", "parent": None, "suppressed": False},
            {"name": "M6 螺纹孔", "type": "CosmeticThread", "parent": None, "suppressed": False},
        ]
        alerts_shaft_keyway = sw_read_part._analyze_feature_alerts(cyls_shaft_keyway, [], feats_shaft_keyway)
        self.assertFalse(alerts_shaft_keyway["requires_hlr_underlay"])
        self.assertFalse(alerts_shaft_keyway["optional_hlr_recommended"])
        self.assertEqual(alerts_shaft_keyway["recommended_pipeline"], "sw_parametric_direct")
        self.assertEqual(len(alerts_shaft_keyway["narrow_grooves"]), 1)
        self.assertEqual([cf["category"] for cf in alerts_shaft_keyway["complex_features"]], ["keyway_or_slot_cut"])

        # 纯简单光轴不应触发可选 HLR 告警
        cyls_simple = [
            {"body": "Body1", "diameter_mm": 50.0, "axis": [1.0, 0.0, 0.0], "face_box_mm": [0.0, -25.0, -25.0, 40.0, 25.0, 25.0]},
            {"body": "Body1", "diameter_mm": 40.0, "axis": [1.0, 0.0, 0.0], "face_box_mm": [40.0, -20.0, -20.0, 80.0, 20.0, 20.0]},
        ]
        feats_simple = [
            {"name": "凸台-拉伸1", "type": "Extrusion", "parent": None, "suppressed": False},
        ]
        alerts_simple = sw_read_part._analyze_feature_alerts(cyls_simple, [], feats_simple)
        self.assertFalse(alerts_simple["requires_hlr_underlay"])
        self.assertFalse(alerts_simple["optional_hlr_recommended"])
        self.assertEqual(alerts_simple["recommended_pipeline"], "sw_parametric_direct")
        self.assertEqual(alerts_simple["narrow_grooves"], [])
        self.assertEqual(alerts_simple["complex_features"], [])

    def test_audit_isolated_section_hatch_island(self) -> None:
        from gb_audit import audit_pdf
        from gb_drawing_kit import GBDrawingSheet

        def _build_section_pdf(path: Path, connect_hole_ends: bool, extra_text: str | None = None, as_assembly: bool = False) -> None:
            sheet = GBDrawingSheet("A4H", gb_strict_margin=True)
            sheet.draw_border_and_title_block(title="孔口连通性测试", material="45钢", drawing_no="PART-001", style="compact")
            if extra_text:
                sheet._text(60.0, 190.0, extra_text, size_pt=9.0)
            if as_assembly:
                sheet._text(230.0, 80.0, "序号", size_pt=9.0)
                sheet._text(250.0, 80.0, "名称", size_pt=9.0)
            # 上半法兰剖切过偏心通孔：孔外圈块 + 孔内圈主体块
            outer_poly = [(93.0, 165.0), (104.0, 165.0), (104.0, 172.0), (93.0, 172.0)]
            inner_poly = [(93.0, 130.0), (104.0, 130.0), (104.0, 159.0), (93.0, 159.0)]
            sheet.draw_polyline(outer_poly, closed=True, kind="visible")
            sheet.draw_polyline(inner_poly, closed=True, kind="visible")
            sheet.draw_hatch_loops([outer_poly, inner_poly], spacing=2.2, angle_deg=45.0)
            sheet.draw_centerline((88.0, 120.0), (110.0, 120.0))
            sheet.draw_centerline((88.0, 162.0), (110.0, 162.0))
            if connect_hole_ends:
                # 在通孔两端面补画后方实体的可见粗实线
                sheet.draw_line((93.0, 159.0), (93.0, 165.0), kind="visible")
                sheet.draw_line((104.0, 159.0), (104.0, 165.0), kind="visible")
            sheet.save(str(path), audit=False)

        with tempfile.TemporaryDirectory() as tmp:
            p_bad = Path(tmp) / "isolated_bad.pdf"
            p_bad_code = Path(tmp) / "isolated_bad_with_code_label.pdf"
            p_ok = Path(tmp) / "connected_ok.pdf"
            p_asm = Path(tmp) / "assembly_skip.pdf"
            _build_section_pdf(p_bad, False)
            _build_section_pdf(p_bad_code, False, extra_text="图样代号")
            _build_section_pdf(p_ok, True)
            _build_section_pdf(p_asm, False, as_assembly=True)

            rep_bad = audit_pdf(str(p_bad))
            bad_errs = [it for it in rep_bad["issues"] if it["code"] == "SECTION_ISOLATED_HATCH_ISLAND" and it["severity"] == "ERROR"]
            self.assertGreaterEqual(len(bad_errs), 1)

            # 即使图面有“图样代号”文字，非装配图仍须检出孤立剖面岛
            rep_bad_code = audit_pdf(str(p_bad_code))
            bad_code_errs = [it for it in rep_bad_code["issues"] if it["code"] == "SECTION_ISOLATED_HATCH_ISLAND" and it["severity"] == "ERROR"]
            self.assertGreaterEqual(len(bad_code_errs), 1)

            rep_ok = audit_pdf(str(p_ok))
            ok_errs = [it for it in rep_ok["issues"] if it["code"] == "SECTION_ISOLATED_HATCH_ISLAND"]
            self.assertEqual(ok_errs, [])

            # 真正含独立“序号”+“名称”表头的装配图才跳过单零件连通检测
            rep_asm = audit_pdf(str(p_asm))
            asm_errs = [it for it in rep_asm["issues"] if it["code"] == "SECTION_ISOLATED_HATCH_ISLAND"]
            self.assertEqual(asm_errs, [])

    def test_step_project_section_hlr(self) -> None:
        import step_read_part

        env = step_read_part.check_step_environment()
        if not env.get("can_read_step"):
            self.skipTest("当前环境未安装 cadquery-ocp，跳过三维剖视 HLR 测试")

        from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
        from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

        # 构造带中心通孔和偏心通孔的法兰盘
        flange = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 40.0, 12.0).Shape()
        center_bore = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, -1), gp_Dir(0, 0, 1)), 12.0, 14.0).Shape()
        off_hole_top = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 28, -1), gp_Dir(0, 0, 1)), 4.0, 14.0).Shape()
        part = BRepAlgoAPI_Cut(BRepAlgoAPI_Cut(flange, center_bore).Shape(), off_hole_top).Shape()

        sec = step_read_part.project_section_hlr(part, (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        self.assertGreater(len(sec["layers"]["OUTLINE"]), 0)
        self.assertGreaterEqual(len(sec["hatch_loops"]), 2)

    def test_helical_spring_and_gear_templates_no_error(self) -> None:
        from gb_drawing_kit import GBDrawingSheet
        from gb_templates import draw_bevel_gear_section, draw_helical_spring, draw_worm_wheel_section

        with tempfile.TemporaryDirectory() as tmp:
            out_pdf = Path(tmp) / "templates_ok.pdf"
            sheet = GBDrawingSheet("A3", gb_strict_margin=True)
            sheet.draw_border_and_title_block(title="弹簧与齿轮模板测试", material="45钢", style="compact")
            draw_helical_spring(sheet, (50.0, 210.0), D_mean=20.0, wire_d=3.0, free_height=45.0, mode="section")
            bevel = draw_bevel_gear_section(sheet, (140.0, 190.0), m=3.0, z=20, z_mate=30, face_w=24.0, bore_d=25.0)
            self.assertLess(bevel["bbox"][1], 190.0)
            self.assertGreater(bevel["bbox"][3], 190.0)
            self.assertAlmostEqual(190.0 - bevel["bbox"][1], bevel["bbox"][3] - 190.0, places=3)
            worm_wheel = draw_worm_wheel_section(sheet, (280.0, 160.0), m=2.0, z2=28, d1_worm=28.0, face_w=28.0, bore_d=30.0)
            self.assertIn("throat_radius", worm_wheel)
            sheet.save(str(out_pdf), audit=False)
            self.assertTrue(out_pdf.is_file() and out_pdf.stat().st_size > 1000)

    def test_audit_no_inner_border_no_nameerror(self) -> None:
        from gb_audit import audit_pdf
        from gb_drawing_kit import GBDrawingSheet

        with tempfile.TemporaryDirectory() as tmp:
            p_no_border = Path(tmp) / "no_border.pdf"
            sheet = GBDrawingSheet("A4H", gb_strict_margin=True)
            sheet.draw_polyline([(70.0, 80.0), (150.0, 80.0), (150.0, 140.0), (70.0, 140.0)], closed=True, kind="visible")
            sheet.draw_centerline((65.0, 110.0), (155.0, 110.0))
            sheet.add_view_label((110.0, 160.0), "A—A")
            sheet.save(str(p_no_border), audit=False)
            rep = audit_pdf(str(p_no_border))
            self.assertIn("summary", rep)


if __name__ == "__main__":
    unittest.main()
