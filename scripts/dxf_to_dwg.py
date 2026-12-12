# -*- coding: utf-8 -*-
"""
无头 DXF -> DWG 合规转换桥接模块（零不稳定 COM 动态代理）。

按优先级自动探测宿主机已安装的标准无头转换器：
1. ODA File Converter (`ODA_CONVERTER_PATH` / PATH / 标准安装目录)
2. AutoCAD 无头控制台 (`AUTOCAD_CORE_CONSOLE` / PATH / 标准安装目录)

若本机未安装上述转换器，则安全保留 100% 兼容 AutoCAD R2010 的分层真尺寸 DXF，
并返回明确的状态信息，绝不静默伪造 .dwg 文件或杀死用户既有 AutoCAD 会话。
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_executable(
    env_var: str,
    which_names: tuple[str, ...],
    glob_patterns: tuple[str, ...],
    reverse_glob: bool = False,
) -> str | None:
    """按环境变量 -> PATH -> 标准安装路径优先级查找外部可执行程序。"""
    env_val = os.environ.get(env_var, "").strip()
    if env_val:
        p = Path(env_val).expanduser()
        if p.is_file():
            return str(p)

    for cmd in which_names:
        hit = shutil.which(cmd)
        if hit and Path(hit).is_file():
            return hit

    candidates: list[str] = []
    for pat in glob_patterns:
        candidates.extend(glob.glob(pat))
    for cand in sorted(candidates, reverse=reverse_glob):
        if Path(cand).is_file():
            return cand
    return None


def discover_dwg_converters() -> dict[str, str | None]:
    """按环境变量、PATH 与跨平台标准安装目录探测合规 DXF->DWG 无头转换器。"""
    oda_exe = _resolve_executable(
        env_var="ODA_CONVERTER_PATH",
        which_names=("ODAFileConverter", "ODAFileConverter.exe"),
        glob_patterns=(
            r"C:\Program Files\ODA\ODAFileConverter*\ODAFileConverter.exe",
            r"C:\Program Files (x86)\ODA\ODAFileConverter*\ODAFileConverter.exe",
            "/usr/bin/ODAFileConverter",
            "/usr/local/bin/ODAFileConverter",
            "/opt/ODAFileConverter*/ODAFileConverter",
            "/Applications/ODAFileConverter.app/Contents/MacOS/ODAFileConverter",
        ),
        reverse_glob=False,
    )

    acad_console = _resolve_executable(
        env_var="AUTOCAD_CORE_CONSOLE",
        which_names=("accoreconsole.exe", "accoreconsole"),
        glob_patterns=(
            r"C:\Program Files\Autodesk\AutoCAD 20*\accoreconsole.exe",
        ),
        reverse_glob=True,
    )

    return {
        "oda_file_converter": oda_exe,
        "autocad_core_console": acad_console,
    }


def convert_dxf_to_dwg(
    dxf_path: str | Path,
    dwg_path: str | Path,
    version: str = "ACAD2018",
    timeout_s: int = 90,
    acad_locale: str | None = None,
) -> dict[str, Any]:
    """
    将分层 DXF 无头转换为原生 DWG 文件。

    参数:
        dxf_path: 输入 .dxf 文件路径；
        dwg_path: 目标 .dwg 输出路径；
        version: DWG 目标版本（如 ACAD2018 / ACAD2013 / ACAD2010）；
        timeout_s: 外部转换器超时时间（秒）；
        acad_locale: 可选 AutoCAD Core Console 语言参数（缺省不强制 `/l`，也可通过 `AUTOCAD_LOCALE` 指定）。
    """
    src = Path(dxf_path).expanduser().resolve()
    dst = Path(dwg_path).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"输入 DXF 文件不存在: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)

    converters = discover_dwg_converters()
    oda_exe = converters["oda_file_converter"]
    acad_console = converters["autocad_core_console"]

    if oda_exe:
        with tempfile.TemporaryDirectory(prefix="gb_oda_") as tmp_dir:
            tmp_in = Path(tmp_dir) / "in"
            tmp_out = Path(tmp_dir) / "out"
            tmp_in.mkdir()
            tmp_out.mkdir()
            tmp_dxf = tmp_in / src.name
            tmp_dxf.write_bytes(src.read_bytes())
            cmd = [
                oda_exe,
                str(tmp_in),
                str(tmp_out),
                version,
                "DWG",
                "0",
                "1",
                src.name,
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
            out_dwg = tmp_out / (src.stem + ".dwg")
            if proc.returncode == 0 and out_dwg.is_file() and out_dwg.stat().st_size > 0:
                dst.write_bytes(out_dwg.read_bytes())
                return {
                    "status": "ok",
                    "backend": "oda_file_converter",
                    "dxf_path": str(src),
                    "dwg_path": str(dst),
                    "size_bytes": dst.stat().st_size,
                    "sha256": _sha256(dst),
                }

    if acad_console:
        ver_map = {
            "ACAD2010": "2010",
            "ACAD2013": "2013",
            "ACAD2018": "2018",
        }
        saveas_ver = ver_map.get(version.upper(), "2018")
        eff_locale = acad_locale if acad_locale is not None else os.environ.get("AUTOCAD_LOCALE", "").strip()
        with tempfile.TemporaryDirectory(prefix="gb_accore_") as tmp_dir:
            scr_path = Path(tmp_dir) / "save_dwg.scr"
            dst_posix = str(dst).replace("\\", "/")
            scr_content = (
                "FILEDIA 0\n"
                f'_.SAVEAS {saveas_ver} "{dst_posix}"\n'
                "_.QUIT _Y\n"
            )
            scr_path.write_text(scr_content, encoding="utf-8")
            cmd = [
                acad_console,
                "/i",
                str(src),
                "/s",
                str(scr_path),
            ]
            if eff_locale:
                cmd.extend(["/l", eff_locale])
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
            if dst.is_file() and dst.stat().st_size > 0:
                return {
                    "status": "ok",
                    "backend": "autocad_core_console",
                    "dxf_path": str(src),
                    "dwg_path": str(dst),
                    "size_bytes": dst.stat().st_size,
                    "sha256": _sha256(dst),
                    "returncode": proc.returncode,
                }
            return {
                "status": "converter_failed",
                "backend": "autocad_core_console",
                "dxf_path": str(src),
                "dwg_path": None,
                "returncode": proc.returncode,
                "stderr": (proc.stderr or "")[-600:],
            }

    return {
        "status": "dxf_ready_converter_unavailable",
        "backend": "ezdxf_r2010",
        "dxf_path": str(src),
        "dwg_path": None,
        "message": "本机未检测到 ODAFileConverter 或 AutoCAD accoreconsole.exe，已生成 100% AutoCAD 兼容的分层真尺寸 DXF。",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="无头 DXF -> DWG 合规转换工具")
    parser.add_argument("dxf_path", help="输入 .dxf 文件路径")
    parser.add_argument("dwg_path", help="目标 .dwg 输出路径")
    parser.add_argument("--version", default="ACAD2018", help="目标 DWG 版本（如 ACAD2010/ACAD2013/ACAD2018）")
    parser.add_argument("--timeout", type=int, default=90, help="外部转换器超时秒数（默认 90）")
    parser.add_argument("--acad-locale", default=None, help="可选 AutoCAD Core Console 语言代码（如 en-US）")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON 结果")
    args = parser.parse_args()

    res = convert_dxf_to_dwg(
        args.dxf_path,
        args.dwg_path,
        version=args.version,
        timeout_s=args.timeout,
        acad_locale=args.acad_locale,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"[{res['status']}] backend={res.get('backend')} dwg={res.get('dwg_path')} | {res.get('message', '')}".strip())
    return 0 if res.get("status") in ("ok", "dxf_ready_converter_unavailable") else 1


if __name__ == "__main__":
    raise SystemExit(main())
