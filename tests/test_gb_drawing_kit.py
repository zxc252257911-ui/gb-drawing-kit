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
        self.assertTrue(callable(getattr(pkg, "render_dxf_audit_overlay")))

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


if __name__ == "__main__":
    unittest.main()
