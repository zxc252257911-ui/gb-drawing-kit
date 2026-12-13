# -*- coding: utf-8 -*-
"""STEP (.step / .stp) 只读特征解析与多视角预览脚本（供 gb-drawing-kit 跨平台读取三维模型）。

特点：
1. 延迟导入 OpenCASCADE (OCP) 与图形库，确保未安装 cadquery-ocp 的环境可安全导入与环境自检；
2. 无头读取 AP203 / AP214 / AP242 STEP 实体与装配体，提取精确包围盒、质量属性、B-Rep 拓扑、
   同轴合并圆柱段、阶梯轴分段、平面端面、孔群（含螺纹底孔提示）、平键槽与 45° 倒角特征；
3. 输出结构与 sw_read_part.py 对齐的 JSON 摘要，并基于离屏 matplotlib 生成第一角四视图预览图。
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Sequence

try:
    from ._gb_common import canonical_axis as _canonical_axis, has_module as _has_module
except ImportError:
    from _gb_common import canonical_axis as _canonical_axis, has_module as _has_module


_DEFAULT_FALLBACK_OPTIONS: tuple[str, ...] = (
    "若已配置可选依赖 [step]（cadquery-ocp，支持 Python 3.10~3.12），可直接执行 python -m pip install -e \".[step]\" 或通过 GB_STEP_PYTHON 指定已就绪解释器",
    "若输入为 SolidWorks 原生文件 (.SLDPRT/.SLDASM)，请直接走 sw_read_part.py + gb_templates/gb_tables 离线出图，无需强制经过 STEP/OCP",
    "若已导出或持有 .DXF 底图，可直接走 GBDrawingSheet.draw_dxf_underlay 叠加国标标注出图",
    "提供零件关键尺寸/公差/材质文字参数，使用 gb_templates / gb_tables 参数化模板出图",
)

# GB/T 196-2003 / GB/T 197 常用粗牙内螺纹底孔直径参考表 (mm)
_COARSE_THREAD_TAP_DRILLS: tuple[tuple[str, float], ...] = (
    ("M2", 1.6),
    ("M2.5", 2.05),
    ("M3", 2.5),
    ("M4", 3.3),
    ("M5", 4.2),
    ("M6", 5.0),
    ("M8", 6.8),
    ("M10", 8.5),
    ("M12", 10.2),
    ("M14", 12.0),
    ("M16", 14.0),
    ("M18", 15.5),
    ("M20", 17.5),
    ("M22", 19.5),
    ("M24", 21.0),
    ("M27", 24.0),
    ("M30", 26.5),
)


class StepUnavailableError(RuntimeError):
    """OpenCASCADE (OCP) 内核或 STEP 读取环境不可用时的结构化降级异常。"""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        remediation: str,
        fallback_options: Sequence[str] = _DEFAULT_FALLBACK_OPTIONS,
    ) -> None:
        self.code = str(code)
        self.message = str(message)
        self.remediation = str(remediation)
        self.fallback_options = list(fallback_options)
        super().__init__(f"[{self.code}] {self.message} | 建议: {self.remediation}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": False,
            "error_code": self.code,
            "message": self.message,
            "remediation": self.remediation,
            "fallback_options": list(self.fallback_options),
        }


def _get_dist_version(dist_name: str) -> str | None:
    try:
        return importlib.metadata.version(dist_name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _python_supports_ocp(version_info: Sequence[int] | None = None) -> bool:
    """判断指定 Python 主次版本是否在 cadquery-ocp 兼容范围内 (3.10 ~ 3.12)。"""
    ver = tuple(version_info if version_info is not None else sys.version_info)
    return (3, 10) <= (int(ver[0]), int(ver[1])) <= (3, 12)


def _site_packages_has_ocp(site_dir: Path) -> bool:
    """检查 site-packages 中是否存在 OCP 包目录或单文件扩展模块 (OCP*.pyd / OCP*.so)。"""
    if not site_dir.is_dir():
        return False
    ocp_dir = site_dir / "OCP"
    if ocp_dir.is_dir() and (ocp_dir / "__init__.py").is_file():
        return True
    for pat in ("OCP*.pyd", "OCP*.so"):
        for cand in site_dir.glob(pat):
            if cand.is_file():
                return True
    return False


def _has_ocp_in_python_prefix(python_exe: Path) -> bool:
    """纯文件系统检查指定 Python 解释器对应的 site-packages 中是否已有 OCP（不启动子进程）。"""
    try:
        resolved = python_exe.expanduser().resolve()
    except OSError:
        return False
    if not resolved.is_file():
        return False

    parent = resolved.parent
    env_root = parent.parent if parent.name.lower() in {"scripts", "bin"} else parent
    if _site_packages_has_ocp(env_root / "Lib" / "site-packages"):
        return True
    lib_dir = env_root / "lib"
    if lib_dir.is_dir():
        for py_sub in lib_dir.glob("python3.*"):
            if _site_packages_has_ocp(py_sub / "site-packages"):
                return True
    return False


def _inspect_gb_step_python_env() -> tuple[Path | None, str | None]:
    """检查 GB_STEP_PYTHON 环境变量并返回 (candidate_path, warning_message)。"""
    raw = os.environ.get("GB_STEP_PYTHON", "").strip()
    if not raw:
        return None, None
    cand = Path(raw).expanduser()
    try:
        resolved = cand.resolve()
    except OSError:
        return None, f"GB_STEP_PYTHON 指定的路径无效: {raw}"
    if not resolved.is_file():
        return None, f"GB_STEP_PYTHON 指定的解释器不存在: {resolved}"
    if not _has_ocp_in_python_prefix(resolved):
        return None, f"GB_STEP_PYTHON 指定的 Python 环境未检测到 OCP (cadquery-ocp): {resolved}"
    return resolved, None


def discover_ocp_python() -> str | None:
    """探测已配置的 OCP Python 解释器路径（仅查确定性来源：GB_STEP_PYTHON 与 step-read-part 同目录 Python）。"""
    candidates: list[Path] = []
    env_cand, _ = _inspect_gb_step_python_env()
    if env_cand is not None:
        candidates.append(env_cand)

    cli_path = shutil.which("step-read-part")
    if cli_path:
        cli_dir = Path(cli_path).resolve().parent
        candidates.extend([cli_dir / "python.exe", cli_dir / "python"])

    seen: set[str] = set()
    for cand in candidates:
        key = str(cand).lower() if os.name == "nt" else str(cand)
        if key in seen:
            continue
        seen.add(key)
        if _has_ocp_in_python_prefix(cand):
            return str(cand.expanduser().resolve())
    return None


def _build_missing_ocp_remediation(
    *,
    python_ver: str,
    py_supports_ocp: bool,
    discovered_py: str | None,
    env_warning: str | None = None,
) -> str:
    prefix = f"{env_warning}；" if env_warning else ""
    if discovered_py:
        return (
            f"{prefix}当前 Python ({python_ver}) 未安装 OCP，但已探测到就绪的 OCP 环境: {discovered_py}。"
            "可直接使用该 Python 运行 step_read_part.py。"
        )
    if not py_supports_ocp:
        return (
            f"{prefix}当前 Python ({python_ver}) 暂不兼容 cadquery-ocp（目前支持 Python 3.10~3.12），"
            "请勿在当前环境强行安装。"
            "请改用已配置 OCP 的 Python 3.10~3.12 虚拟环境（可通过 GB_STEP_PYTHON 指定），"
            "或改用 .SLDPRT 直读 / .DXF 叠标 / 参数化模板出图模式。"
        )
    return (
        f"{prefix}当前 Python ({python_ver}) 未安装可选依赖 cadquery-ocp (OpenCASCADE)。"
        "如需启用 STEP 无头 HLR 解析，可运行: python -m pip install -e \".[step]\" "
        "（或 python -m pip install \"cadquery-ocp>=7.7.2,<7.9.4\"），或通过 GB_STEP_PYTHON 指定已就绪虚拟环境；"
        "若无需 STEP 模式，可直接走 .SLDPRT 直读 / .DXF 叠标 / 参数化出图模式。"
    )


def check_step_environment() -> dict[str, Any]:
    """纯只读检测当前 Python 环境是否具备读取与解析 STEP 能力（延迟加载 OCP）。"""
    ocp_installed = _has_module("OCP")
    ocp_version = _get_dist_version("cadquery-ocp") if ocp_installed else None
    matplotlib_installed = _has_module("matplotlib")
    numpy_installed = _has_module("numpy")
    ezdxf_installed = _has_module("ezdxf")
    pillow_installed = _has_module("PIL")
    can_read = bool(ocp_installed)
    python_ver = sys.version.split()[0]
    py_supports_ocp = _python_supports_ocp()
    _, env_warning = _inspect_gb_step_python_env()
    discovered_py = None if ocp_installed else discover_ocp_python()

    remediation = ""
    if not ocp_installed:
        remediation = _build_missing_ocp_remediation(
            python_ver=python_ver,
            py_supports_ocp=py_supports_ocp,
            discovered_py=discovered_py,
            env_warning=env_warning,
        )

    out: dict[str, Any] = {
        "ok": True,
        "platform": sys.platform,
        "python_version": python_ver,
        "python_executable": sys.executable,
        "python_supports_ocp": py_supports_ocp,
        "ocp_installed": ocp_installed,
        "ocp_version": ocp_version,
        "discovered_ocp_python": discovered_py,
        "matplotlib_installed": matplotlib_installed,
        "numpy_installed": numpy_installed,
        "ezdxf_installed": ezdxf_installed,
        "pillow_installed": pillow_installed,
        "can_read_step": can_read,
        "remediation": remediation,
        "fallback_options": list(_DEFAULT_FALLBACK_OPTIONS) if not can_read else [],
    }
    if env_warning:
        out["step_python_env_warning"] = env_warning
    return out


def _import_ocp() -> dict[str, Any]:
    """延迟导入所需的 OCP 类，缺失时抛出结构化 StepUnavailableError。"""
    if not _has_module("OCP"):
        python_ver = sys.version.split()[0]
        py_supports_ocp = _python_supports_ocp()
        _, env_warning = _inspect_gb_step_python_env()
        discovered_py = discover_ocp_python()
        raise StepUnavailableError(
            "MISSING_OCP",
            f"当前环境 ({sys.executable}, Python {python_ver}) 未安装 OCP (cadquery-ocp)。",
            remediation=_build_missing_ocp_remediation(
                python_ver=python_ver,
                py_supports_ocp=py_supports_ocp,
                discovered_py=discovered_py,
                env_warning=env_warning,
            ),
        )
    try:
        from OCP.Bnd import Bnd_Box
        from OCP.BRep import BRep_Tool
        from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
        from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCP.BRepBndLib import BRepBndLib
        from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
        from OCP.BRepGProp import BRepGProp
        from OCP.BRepLib import BRepLib
        from OCP.BRepMesh import BRepMesh_IncrementalMesh
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCP.BRepTools import BRepTools_WireExplorer
        from OCP.GCPnts import GCPnts_QuasiUniformDeflection
        from OCP.GeomAbs import (
            GeomAbs_BSplineCurve,
            GeomAbs_BSplineSurface,
            GeomAbs_BezierCurve,
            GeomAbs_BezierSurface,
            GeomAbs_Circle,
            GeomAbs_Cone,
            GeomAbs_Cylinder,
            GeomAbs_Ellipse,
            GeomAbs_Line,
            GeomAbs_OtherCurve,
            GeomAbs_OtherSurface,
            GeomAbs_Plane,
            GeomAbs_Sphere,
            GeomAbs_SurfaceOfExtrusion,
            GeomAbs_SurfaceOfRevolution,
            GeomAbs_Torus,
        )
        from OCP.gp import gp_Ax2, gp_Ax3, gp_Dir, gp_Pnt, gp_Trsf
        from OCP.GProp import GProp_GProps
        from OCP.HLRAlgo import HLRAlgo_Projector
        from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.STEPControl import STEPControl_Reader
        from OCP.TopAbs import (
            TopAbs_EDGE,
            TopAbs_FACE,
            TopAbs_REVERSED,
            TopAbs_SHELL,
            TopAbs_SOLID,
            TopAbs_WIRE,
        )
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopLoc import TopLoc_Location
        from OCP.TopoDS import TopoDS
    except Exception as exc:
        raise StepUnavailableError(
            "OCP_IMPORT_FAILED",
            f"导入 OpenCASCADE (OCP) 失败: {exc}",
            remediation="请检查 cadquery-ocp 版本与当前 Python 版本/系统运行库是否匹配。",
        ) from exc

    return {
        "Bnd_Box": Bnd_Box,
        "BRep_Tool": BRep_Tool,
        "BRepAdaptor_Curve": BRepAdaptor_Curve,
        "BRepAdaptor_Surface": BRepAdaptor_Surface,
        "BRepAlgoAPI_Cut": BRepAlgoAPI_Cut,
        "BRepBndLib": BRepBndLib,
        "BRepBuilderAPI_Transform": BRepBuilderAPI_Transform,
        "BRepGProp": BRepGProp,
        "BRepLib": BRepLib,
        "BRepMesh_IncrementalMesh": BRepMesh_IncrementalMesh,
        "BRepPrimAPI_MakeBox": BRepPrimAPI_MakeBox,
        "BRepTools_WireExplorer": BRepTools_WireExplorer,
        "GCPnts_QuasiUniformDeflection": GCPnts_QuasiUniformDeflection,
        "GeomAbs_BSplineCurve": GeomAbs_BSplineCurve,
        "GeomAbs_BSplineSurface": GeomAbs_BSplineSurface,
        "GeomAbs_BezierCurve": GeomAbs_BezierCurve,
        "GeomAbs_BezierSurface": GeomAbs_BezierSurface,
        "GeomAbs_Circle": GeomAbs_Circle,
        "GeomAbs_Cone": GeomAbs_Cone,
        "GeomAbs_Cylinder": GeomAbs_Cylinder,
        "GeomAbs_Ellipse": GeomAbs_Ellipse,
        "GeomAbs_Line": GeomAbs_Line,
        "GeomAbs_OtherCurve": GeomAbs_OtherCurve,
        "GeomAbs_OtherSurface": GeomAbs_OtherSurface,
        "GeomAbs_Plane": GeomAbs_Plane,
        "GeomAbs_Sphere": GeomAbs_Sphere,
        "GeomAbs_SurfaceOfExtrusion": GeomAbs_SurfaceOfExtrusion,
        "GeomAbs_SurfaceOfRevolution": GeomAbs_SurfaceOfRevolution,
        "GeomAbs_Torus": GeomAbs_Torus,
        "gp_Ax2": gp_Ax2,
        "gp_Ax3": gp_Ax3,
        "gp_Dir": gp_Dir,
        "gp_Pnt": gp_Pnt,
        "gp_Trsf": gp_Trsf,
        "GProp_GProps": GProp_GProps,
        "HLRAlgo_Projector": HLRAlgo_Projector,
        "HLRBRep_Algo": HLRBRep_Algo,
        "HLRBRep_HLRToShape": HLRBRep_HLRToShape,
        "IFSelect_RetDone": IFSelect_RetDone,
        "STEPControl_Reader": STEPControl_Reader,
        "TopAbs_EDGE": TopAbs_EDGE,
        "TopAbs_FACE": TopAbs_FACE,
        "TopAbs_REVERSED": TopAbs_REVERSED,
        "TopAbs_SHELL": TopAbs_SHELL,
        "TopAbs_SOLID": TopAbs_SOLID,
        "TopAbs_WIRE": TopAbs_WIRE,
        "TopExp_Explorer": TopExp_Explorer,
        "TopLoc_Location": TopLoc_Location,
        "TopoDS": TopoDS,
    }


def _vec_dot(a: Sequence[float], b: Sequence[float]) -> float:
    return float(a[0] * b[0] + a[1] * b[1] + a[2] * b[2])


def _vec_cross(a: Sequence[float], b: Sequence[float]) -> list[float]:
    return [
        float(a[1] * b[2] - a[2] * b[1]),
        float(a[2] * b[0] - a[0] * b[2]),
        float(a[0] * b[1] - a[1] * b[0]),
    ]


def _vec_norm(v: Sequence[float]) -> float:
    return math.sqrt(float(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]))


def _unit_vec(v: Sequence[float]) -> list[float]:
    n = _vec_norm(v)
    if n < 1e-12:
        return [0.0, 0.0, 0.0]
    return [float(v[0] / n), float(v[1] / n), float(v[2] / n)]


def _point_line_perp_foot(point: Sequence[float], axis: Sequence[float]) -> list[float]:
    """计算直线在过世界原点垂面上的垂足点，用于同轴距离比较。"""
    proj = _vec_dot(point, axis)
    return [
        round(float(point[i]) - proj * float(axis[i]), 4)
        for i in range(3)
    ]


def _point_dist(a: Sequence[float], b: Sequence[float]) -> float:
    return math.sqrt(sum((float(a[i]) - float(b[i])) ** 2 for i in range(3)))


def _read_step_header_metadata(path: Path) -> dict[str, Any]:
    """只读读取 STEP 文件前 8 KB HEADER 段中的协议版本与元数据。"""
    meta: dict[str, Any] = {
        "step_schema": None,
        "originating_system": None,
        "author": None,
        "timestamp": None,
        "file_name_field": None,
    }
    try:
        with path.open("rb") as fh:
            head_text = fh.read(8192).decode("utf-8", errors="ignore")
    except OSError:
        return meta

    schema_m = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", head_text, flags=re.IGNORECASE)
    if schema_m:
        raw_schema = schema_m.group(1).strip()
        upper = raw_schema.upper()
        if "AP242" in upper:
            meta["step_schema"] = f"AP242 ({raw_schema})"
        elif "AP214" in upper or "AUTOMOTIVE_DESIGN" in upper:
            meta["step_schema"] = f"AP214 ({raw_schema})"
        elif "AP203" in upper or "CONFIG_CONTROL_DESIGN" in upper:
            meta["step_schema"] = f"AP203 ({raw_schema})"
        else:
            meta["step_schema"] = raw_schema

    fn_m = re.search(r"FILE_NAME\s*\((.*?)\)\s*;", head_text, flags=re.IGNORECASE | re.DOTALL)
    if fn_m:
        parts = re.findall(r"'([^']*)'", fn_m.group(1))
        if len(parts) >= 1 and parts[0]:
            meta["file_name_field"] = parts[0]
        if len(parts) >= 2 and parts[1]:
            meta["timestamp"] = parts[1]
        if len(parts) >= 3 and parts[2]:
            meta["author"] = parts[2]
        if len(parts) >= 6 and parts[5]:
            meta["originating_system"] = parts[5]
        elif len(parts) >= 5 and parts[4]:
            meta["originating_system"] = parts[4]
    return meta


def load_step_shape(file_path: str | Path) -> tuple[Any, dict[str, Any]]:
    """无头只读加载 .step / .stp 文件并返回 (TopoDS_Shape, load_meta)。"""
    ocp = _import_ocp()
    path = Path(os.path.expandvars(os.path.expanduser(str(file_path)))).resolve()
    if not path.exists():
        raise FileNotFoundError(f"STEP 文件不存在: {path}")
    if path.suffix.lower() not in {".step", ".stp"}:
        raise ValueError(f"不支持的文件后缀: {path.suffix}（仅支持 .step / .stp）")

    header = _read_step_header_metadata(path)
    reader = ocp["STEPControl_Reader"]()
    t0 = time.monotonic()

    def _try_read(target_path: Path) -> Any:
        st = reader.ReadFile(str(target_path))
        if st != ocp["IFSelect_RetDone"]:
            return st
        return st

    status = _try_read(path)
    used_temp_copy = False
    if status != ocp["IFSelect_RetDone"]:
        # 若路径含中文/非 ASCII 字符导致 OCC C++ 层打不开，拷贝到纯 ASCII 临时文件重试
        with tempfile.TemporaryDirectory(prefix="gb_step_") as tmpdir:
            ascii_path = Path(tmpdir) / f"model{path.suffix.lower()}"
            shutil.copy2(path, ascii_path)
            reader = ocp["STEPControl_Reader"]()
            status = _try_read(ascii_path)
            used_temp_copy = True
            if status != ocp["IFSelect_RetDone"]:
                raise RuntimeError(f"STEP 读取失败: {path} (status={status})")
            n_roots = reader.TransferRoots()
            shape = reader.OneShape()
    else:
        n_roots = reader.TransferRoots()
        shape = reader.OneShape()

    if shape is None or shape.IsNull():
        raise RuntimeError(f"STEP 未转换出有效几何体: {path} (roots={n_roots})")

    elapsed = round(time.monotonic() - t0, 4)
    load_meta = {
        "source_path": str(path),
        "n_roots": int(n_roots),
        "load_seconds": elapsed,
        "used_ascii_temp_copy": used_temp_copy,
        "header": header,
    }
    return shape, load_meta


def _count_subshapes(ocp: dict[str, Any], shape: Any, top_type: Any) -> int:
    cnt = 0
    exp = ocp["TopExp_Explorer"](shape, top_type)
    while exp.More():
        cnt += 1
        exp.Next()
    return cnt


def _exact_bbox(ocp: dict[str, Any], shape: Any) -> tuple[float, float, float, float, float, float]:
    box = ocp["Bnd_Box"]()
    ocp["BRepBndLib"].AddOptimal_s(shape, box, False, False)
    if box.IsVoid():
        ocp["BRepBndLib"].Add_s(shape, box)
    if box.IsVoid():
        return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return (float(xmin), float(ymin), float(zmin), float(xmax), float(ymax), float(zmax))


def _bbox_dict(bounds: tuple[float, float, float, float, float, float]) -> dict[str, list[float]]:
    xmin, ymin, zmin, xmax, ymax, zmax = bounds
    return {
        "min": [round(xmin, 4), round(ymin, 4), round(zmin, 4)],
        "max": [round(xmax, 4), round(ymax, 4), round(zmax, 4)],
        "size": [
            round(abs(xmax - xmin), 4),
            round(abs(ymax - ymin), 4),
            round(abs(zmax - zmin), 4),
        ],
    }


def _face_axial_span(
    ocp: dict[str, Any],
    face: Any,
    axis: Sequence[float],
    fallback_bounds: tuple[float, float, float, float, float, float],
) -> tuple[float, float]:
    """沿着规范化轴线采样面的所有边（起/中/终点）求精确轴向跨度 [t_min, t_max]。"""
    t_vals: list[float] = []
    exp = ocp["TopExp_Explorer"](face, ocp["TopAbs_EDGE"])
    while exp.More():
        edge = ocp["TopoDS"].Edge_s(exp.Current())
        try:
            curve = ocp["BRepAdaptor_Curve"](edge)
            u0 = float(curve.FirstParameter())
            u1 = float(curve.LastParameter())
            if math.isfinite(u0) and math.isfinite(u1):
                for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
                    p = curve.Value(u0 + (u1 - u0) * frac)
                    t_vals.append(p.X() * axis[0] + p.Y() * axis[1] + p.Z() * axis[2])
        except Exception:
            pass
        exp.Next()

    if t_vals:
        return round(min(t_vals), 4), round(max(t_vals), 4)

    xmin, ymin, zmin, xmax, ymax, zmax = fallback_bounds
    corners = [
        (x, y, z)
        for x in (xmin, xmax)
        for y in (ymin, ymax)
        for z in (zmin, zmax)
    ]
    dots = [c[0] * axis[0] + c[1] * axis[1] + c[2] * axis[2] for c in corners]
    return round(min(dots), 4), round(max(dots), 4)


def _merge_coaxial_cylinders(raw_cylinders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """把同轴、同半径、轴向重叠或紧邻的圆柱片段（如两个 180° 半圆柱）合并为完整圆柱特征。"""
    groups: list[list[dict[str, Any]]] = []
    used = [False] * len(raw_cylinders)

    for i, c1 in enumerate(raw_cylinders):
        if used[i]:
            continue
        used[i] = True
        grp = [c1]
        # 迭代吸纳同组圆柱
        changed = True
        while changed:
            changed = False
            g_t0 = min(x["axial_range_mm"][0] for x in grp)
            g_t1 = max(x["axial_range_mm"][1] for x in grp)
            for j, c2 in enumerate(raw_cylinders):
                if used[j]:
                    continue
                if c1["role"] != c2["role"]:
                    continue
                if abs(c1["radius_mm"] - c2["radius_mm"]) > 0.03:
                    continue
                if abs(_vec_dot(c1["axis"], c2["axis"])) < 0.9998:
                    continue
                if _point_dist(c1["axis_point_mm"], c2["axis_point_mm"]) > 0.08:
                    continue
                t0, t1 = c2["axial_range_mm"]
                # 轴向区间重叠或紧邻 (< 0.08 mm)
                if t1 >= g_t0 - 0.08 and t0 <= g_t1 + 0.08:
                    grp.append(c2)
                    used[j] = True
                    g_t0 = min(g_t0, t0)
                    g_t1 = max(g_t1, t1)
                    changed = True
        groups.append(grp)

    merged: list[dict[str, Any]] = []
    for grp in groups:
        rep = grp[0]
        t_min = round(min(x["axial_range_mm"][0] for x in grp), 4)
        t_max = round(max(x["axial_range_mm"][1] for x in grp), 4)
        total_area = round(sum(x["area_mm2"] for x in grp), 3)
        total_sweep = round(min(360.0, sum(x["sweep_deg"] for x in grp)), 2)
        merged.append({
            "diameter_mm": rep["diameter_mm"],
            "radius_mm": rep["radius_mm"],
            "role": rep["role"],
            "axis": rep["axis"],
            "axis_point_mm": rep["axis_point_mm"],
            "axial_range_mm": [t_min, t_max],
            "length_mm": round(abs(t_max - t_min), 4),
            "total_sweep_deg": total_sweep,
            "face_count": len(grp),
            "area_mm2": total_area,
        })

    merged.sort(key=lambda item: (-item["diameter_mm"], item["axial_range_mm"][0]))
    return merged


def _recommend_projection(primary_axis: Sequence[float]) -> dict[str, Any]:
    """根据主轴方向推荐国标第一角投影坐标系的视图方向（使主轴在主视图水平摆放）。"""
    ax = [abs(float(v)) for v in primary_axis]
    dominant = ax.index(max(ax))
    if dominant == 0:
        # 主轴沿 X 轴：从 -Y 朝 +Y 看（或者从 +Y 朝 -Y 看），向右为 +X，向上为 +Z
        return {
            "primary_axis_label": "X",
            "front_view_dir": [0.0, -1.0, 0.0],
            "front_x_dir": [1.0, 0.0, 0.0],
            "front_up_dir": [0.0, 0.0, 1.0],
            "description": "主轴沿 X 轴水平置于主视图；主视看 -Y->+Y，俯视看 +Z->-Z，左视看 +X->-X",
        }
    if dominant == 1:
        # 主轴沿 Y 轴：向右为 +Y，向上为 +Z，视线从 +X 看向 -X
        return {
            "primary_axis_label": "Y",
            "front_view_dir": [1.0, 0.0, 0.0],
            "front_x_dir": [0.0, 1.0, 0.0],
            "front_up_dir": [0.0, 0.0, 1.0],
            "description": "主轴沿 Y 轴水平置于主视图；主视看 +X->-X，俯视看 +Z->-Z，左视看 +Y->-Y",
        }
    # 主轴沿 Z 轴：向右为 +Z，向上为 +Y，视线从 +X 看向 -X
    return {
        "primary_axis_label": "Z",
        "front_view_dir": [1.0, 0.0, 0.0],
        "front_x_dir": [0.0, 0.0, 1.0],
        "front_up_dir": [0.0, 1.0, 0.0],
        "description": "主轴沿 Z 轴水平置于主视图；主视看 +X->-X，俯视看 +Y->-Y，左视看 +Z->-Z",
    }


def _match_thread_hint(diameter_mm: float, tol_mm: float = 0.15) -> str | None:
    best_name: str | None = None
    best_err = tol_mm + 1.0
    for name, drill_d in _COARSE_THREAD_TAP_DRILLS:
        err = abs(diameter_mm - drill_d)
        if err <= tol_mm and err < best_err:
            best_err = err
            best_name = name
    return f"疑似 {best_name} 螺纹底孔 (标准底孔约 Φ{dict(_COARSE_THREAD_TAP_DRILLS)[best_name]})" if best_name else None


def _match_gb1095_keyway(shaft_d_mm: float | None, width_mm: float, depth_mm: float | None) -> str | None:
    if shaft_d_mm is None:
        return None
    try:
        from ._gb_common import GB_KEYWAY_TABLE
    except ImportError:
        from _gb_common import GB_KEYWAY_TABLE
    for dmin, dmax, spec in GB_KEYWAY_TABLE:
        if dmin < shaft_d_mm <= dmax:
            b_std = float(spec["b"])
            msg = f"GB/T 1095 (Φ{dmin:g}~{dmax:g}): b={b_std:g}"
            if abs(width_mm - b_std) <= 0.15:
                if depth_mm is not None:
                    return f"{msg} 匹配 (实测宽 {width_mm:g}, 深 {depth_mm:g})"
                return f"{msg} 匹配"
            return f"{msg}，实测宽 {width_mm:g} 非标或偏差"
    return None


def _detect_features(
    *,
    bbox: dict[str, list[float]],
    raw_cylinders: list[dict[str, Any]],
    merged_cylinders: list[dict[str, Any]],
    cones: list[dict[str, Any]],
    planar_faces: list[dict[str, Any]],
) -> dict[str, Any]:
    """从合并后的 B-Rep 特征中推理主回转轴、阶梯轴段、断续齿顶包络、端面、孔群、平键槽与倒角。"""
    # 1. 主回转轴聚类（按外圆柱同轴组总面积最大优先）
    axis_groups: list[dict[str, Any]] = []
    for cyl in merged_cylinders:
        if cyl["role"] != "outer":
            continue
        matched = None
        for grp in axis_groups:
            if (
                abs(_vec_dot(grp["axis"], cyl["axis"])) > 0.9998
                and _point_dist(grp["axis_point_mm"], cyl["axis_point_mm"]) <= 0.25
            ):
                matched = grp
                break
        if matched is None:
            axis_groups.append({
                "axis": cyl["axis"],
                "axis_point_mm": cyl["axis_point_mm"],
                "area_mm2": cyl["area_mm2"],
                "count": 1,
            })
        else:
            matched["area_mm2"] += cyl["area_mm2"]
            matched["count"] += 1

    total_outer_area = sum(c["area_mm2"] for c in merged_cylinders if c["role"] == "outer")
    size_xyz = bbox["size"]
    longest_idx = size_xyz.index(max(size_xyz))
    fallback_axis = [1.0 if i == longest_idx else 0.0 for i in range(3)]

    if axis_groups:
        best_grp = max(axis_groups, key=lambda g: (g["area_mm2"], g["count"]))
        primary_axis = best_grp["axis"]
        primary_axis_pt = best_grp["axis_point_mm"]
        coaxial_ratio = round(best_grp["area_mm2"] / max(total_outer_area, 1e-6), 4)
        is_rotational = bool(best_grp["count"] >= 2 or coaxial_ratio >= 0.45)
    else:
        primary_axis = fallback_axis
        primary_axis_pt = [0.0, 0.0, 0.0]
        coaxial_ratio = 0.0
        is_rotational = False

    rec_proj = _recommend_projection(primary_axis)

    # 2. 阶梯轴段与同径断续外圆包络（如蜗杆齿顶）
    coaxial_outers = [
        c for c in merged_cylinders
        if c["role"] == "outer"
        and abs(_vec_dot(c["axis"], primary_axis)) > 0.9998
        and _point_dist(c["axis_point_mm"], primary_axis_pt) <= 0.25
    ]
    coaxial_outers_sorted = sorted(coaxial_outers, key=lambda c: (c["axial_range_mm"][0], -c["diameter_mm"]))

    shaft_steps: list[dict[str, Any]] = []
    for idx, c in enumerate(coaxial_outers_sorted):
        kind = "cylindrical_step"
        if c["total_sweep_deg"] < 270.0:
            kind = "partial_arc_or_tooth_tip"
        elif c["length_mm"] <= 4.5:
            # 判断是否比邻近同轴段细，常见为退刀槽/卡簧槽
            neighbors = [
                n for j, n in enumerate(coaxial_outers_sorted)
                if j != idx and (abs(n["axial_range_mm"][1] - c["axial_range_mm"][0]) < 1.5
                                 or abs(n["axial_range_mm"][0] - c["axial_range_mm"][1]) < 1.5)
            ]
            if any(n["diameter_mm"] > c["diameter_mm"] + 0.5 for n in neighbors):
                kind = "groove_or_relief"
        shaft_steps.append({
            "diameter_mm": c["diameter_mm"],
            "axial_range_mm": c["axial_range_mm"],
            "length_mm": c["length_mm"],
            "sweep_deg": c["total_sweep_deg"],
            "kind": kind,
        })

    # 聚合同一公称外径上的断续片段（例如螺旋齿顶圆分成很多个小圆柱面）
    by_dia: dict[float, list[dict[str, Any]]] = defaultdict(list)
    for c in coaxial_outers_sorted:
        by_dia[round(c["diameter_mm"], 2)].append(c)

    interrupted_envelopes: list[dict[str, Any]] = []
    for dia, items in sorted(by_dia.items(), key=lambda kv: -kv[0]):
        if len(items) >= 2:
            t0 = round(min(it["axial_range_mm"][0] for it in items), 4)
            t1 = round(max(it["axial_range_mm"][1] for it in items), 4)
            interrupted_envelopes.append({
                "diameter_mm": dia,
                "segment_count": len(items),
                "total_axial_range_mm": [t0, t1],
                "total_span_mm": round(abs(t1 - t0), 4),
                "total_area_mm2": round(sum(it["area_mm2"] for it in items), 3),
            })

    # 3. 垂直于主轴的平面端面聚类（可用于读取台阶精确轴向位置）
    end_clusters: list[dict[str, Any]] = []
    for pf in planar_faces:
        if abs(_vec_dot(pf["normal"], primary_axis)) < 0.999:
            continue
        pos = pf["axial_pos_mm"]
        hit = None
        for cl in end_clusters:
            if abs(cl["axial_pos_mm"] - pos) <= 0.05:
                hit = cl
                break
        if hit is None:
            end_clusters.append({
                "axial_pos_mm": pos,
                "total_area_mm2": pf["area_mm2"],
                "face_count": 1,
            })
        else:
            hit["total_area_mm2"] = round(hit["total_area_mm2"] + pf["area_mm2"], 3)
            hit["face_count"] += 1
    end_clusters.sort(key=lambda x: x["axial_pos_mm"])

    # 4. 完整孔特征（扫掠角 >= 270°）
    holes: list[dict[str, Any]] = []
    for c in merged_cylinders:
        if c["role"] == "hole" and c["total_sweep_deg"] >= 270.0:
            item = {
                "diameter_mm": c["diameter_mm"],
                "length_mm": c["length_mm"],
                "axis": c["axis"],
                "axis_point_mm": c["axis_point_mm"],
                "axial_range_mm": c["axial_range_mm"],
                "sweep_deg": c["total_sweep_deg"],
            }
            hint = _match_thread_hint(c["diameter_mm"])
            if hint:
                item["thread_hint"] = hint
            holes.append(item)

    # 5. 平键槽检测：寻找轴线与主轴垂直的内凹圆角柱面 (role == "hole", sweep <= 210°)
    perp_fillets = [
        c for c in raw_cylinders
        if c["role"] == "hole"
        and c["sweep_deg"] <= 210.0
        and abs(_vec_dot(c["axis"], primary_axis)) <= 0.05
    ]
    keyways: list[dict[str, Any]] = []
    used_kw = [False] * len(perp_fillets)
    for i, f1 in enumerate(perp_fillets):
        if used_kw[i]:
            continue
        for j in range(i + 1, len(perp_fillets)):
            if used_kw[j]:
                continue
            f2 = perp_fillets[j]
            if abs(f1["diameter_mm"] - f2["diameter_mm"]) > 0.08:
                continue
            if abs(_vec_dot(f1["axis"], f2["axis"])) < 0.999:
                continue
            if abs(f1["axial_range_mm"][0] - f2["axial_range_mm"][0]) > 0.15:
                continue
            if abs(f1["axial_range_mm"][1] - f2["axial_range_mm"][1]) > 0.15:
                continue
            # 两圆心连线沿主轴的投影间距
            c1 = f1["origin_mm"]
            c2 = f2["origin_mm"]
            diff = [c2[k] - c1[k] for k in range(3)]
            d_axial = abs(_vec_dot(diff, primary_axis))
            # 确保两圆角端头沿键槽宽度方向没有错位（垂直键槽深度与长度方向的横向距离接近 0）
            radial_axis = f1["axis"]
            width_dir = _unit_vec(_vec_cross(primary_axis, radial_axis))
            d_width = abs(_vec_dot(diff, width_dir))
            if d_axial < 0.5 or d_width > 0.25:
                continue

            used_kw[i] = True
            used_kw[j] = True
            width_mm = round(f1["diameter_mm"], 3)
            total_len_mm = round(d_axial + width_mm, 3)
            t_c1 = _vec_dot(c1, primary_axis)
            t_c2 = _vec_dot(c2, primary_axis)
            kw_t0 = round(min(t_c1, t_c2) - width_mm * 0.5, 4)
            kw_t1 = round(max(t_c1, t_c2) + width_mm * 0.5, 4)

            # 匹配键槽所在轴段外径
            host_dia = None
            for st in shaft_steps:
                if st["axial_range_mm"][0] - 0.5 <= (kw_t0 + kw_t1) * 0.5 <= st["axial_range_mm"][1] + 0.5:
                    if host_dia is None or st["diameter_mm"] > host_dia:
                        host_dia = st["diameter_mm"]

            # 利用 f1 沿自身轴线范围相对于主轴垂足的最小距离计算槽底距轴线半径
            r0, r1 = f1["axial_range_mm"]
            axis_ref_r = _vec_dot(primary_axis_pt, f1["axis"])
            d_to_axis_0 = abs(r0 - axis_ref_r)
            d_to_axis_1 = abs(r1 - axis_ref_r)
            slot_bottom_r = min(d_to_axis_0, d_to_axis_1)
            depth_from_od = (
                round(host_dia * 0.5 - slot_bottom_r, 3)
                if host_dia is not None and slot_bottom_r < host_dia * 0.5
                else round(f1["length_mm"], 3)
            )

            fb = f1["face_box_mm"]
            f_center = [0.5 * (fb[0] + fb[3]), 0.5 * (fb[1] + fb[4]), 0.5 * (fb[2] + fb[5])]
            rel_to_axis = [f_center[k] - primary_axis_pt[k] for k in range(3)]
            signed_radial = f1["axis"]
            if _vec_dot(rel_to_axis, signed_radial) < 0:
                signed_radial = [-c for c in signed_radial]

            keyways.append({
                "width_mm": width_mm,
                "total_length_mm": total_len_mm,
                "center_to_center_mm": round(d_axial, 3),
                "depth_from_od_mm": depth_from_od,
                "bottom_to_axis_mm": round(slot_bottom_r, 3),
                "axial_range_mm": [kw_t0, kw_t1],
                "radial_direction": signed_radial,
                "host_diameter_mm": host_dia,
                "gb_1095_check": _match_gb1095_keyway(host_dia, width_mm, depth_from_od),
            })
            break

    # 若识别出平键槽，自动将主视图朝向对准首个键槽开口方向（GB/T 4458.1 正视直接表达键槽）
    if is_rotational and keyways:
        kw_dir = keyways[0]["radial_direction"]
        if abs(_vec_dot(kw_dir, primary_axis)) < 0.05:
            front_eye = _unit_vec(kw_dir)
            front_x = list(primary_axis)
            front_up = _unit_vec(_vec_cross(front_eye, front_x))
            rec_proj = {
                "primary_axis_label": rec_proj.get("primary_axis_label", "X"),
                "front_view_dir": [round(0.0 if abs(v) < 1e-9 else v, 6) for v in front_eye],
                "front_x_dir": [round(0.0 if abs(v) < 1e-9 else v, 6) for v in front_x],
                "front_up_dir": [round(0.0 if abs(v) < 1e-9 else v, 6) for v in front_up],
                "description": "已自动将主视图对准键槽开口方向（GB/T 4458.1），主轴水平置于主视图",
            }

    # 6. 45° 倒角（把同一位置的 180° 半圆锥面合并去重）
    chamfers: list[dict[str, Any]] = []
    for c in cones:
        if not c["is_45_chamfer"]:
            continue
        hit = None
        for ch in chamfers:
            if (
                ch["role"] == c["role"]
                and abs(ch["axial_range_mm"][0] - c["axial_range_mm"][0]) <= 0.05
                and abs(ch["axial_range_mm"][1] - c["axial_range_mm"][1]) <= 0.05
                and abs(ch["min_diameter_mm"] - c["min_diameter_mm"]) <= 0.05
                and abs(ch["max_diameter_mm"] - c["max_diameter_mm"]) <= 0.05
            ):
                hit = ch
                break
        if hit is None:
            chamfers.append({
                "chamfer_size_mm": c["length_mm"],
                "half_angle_deg": c["half_angle_deg"],
                "min_diameter_mm": c["min_diameter_mm"],
                "max_diameter_mm": c["max_diameter_mm"],
                "axial_range_mm": c["axial_range_mm"],
                "role": c["role"],
                "face_count": 1,
            })
        else:
            hit["face_count"] += 1
    chamfers.sort(key=lambda ch: ch["axial_range_mm"][0])

    return {
        "primary_axis": primary_axis,
        "primary_axis_point_mm": primary_axis_pt,
        "is_rotational_part": is_rotational,
        "coaxial_area_ratio": coaxial_ratio,
        "recommended_projection": rec_proj,
        "shaft_steps": shaft_steps,
        "interrupted_od_envelopes": interrupted_envelopes,
        "planar_end_faces": end_clusters,
        "holes": holes,
        "keyways": keyways,
        "chamfers": chamfers,
    }


def collect_step_summary(
    shape: Any,
    *,
    source_path: str = "",
    load_meta: dict[str, Any] | None = None,
    include_brep: bool = True,
    max_cylinders: int = 400,
) -> dict[str, Any]:
    """从已加载的 STEP TopoDS_Shape 提取全量只读工程图所需几何与语义摘要。"""
    ocp = _import_ocp()
    bbox_tuple = _exact_bbox(ocp, shape)
    bbox = _bbox_dict(bbox_tuple)

    # 体积、表面积、质心、惯性主轴
    vprops = ocp["GProp_GProps"]()
    ocp["BRepGProp"].VolumeProperties_s(shape, vprops)
    sprops = ocp["GProp_GProps"]()
    ocp["BRepGProp"].SurfaceProperties_s(shape, sprops)
    com = vprops.CentreOfMass()
    principal_axes: list[list[float]] = []
    try:
        pp = vprops.PrincipalProperties()
        for getter in ("FirstAxisOfInertia", "SecondAxisOfInertia", "ThirdAxisOfInertia"):
            ax_dir = getattr(pp, getter)()
            principal_axes.append(_canonical_axis([ax_dir.X(), ax_dir.Y(), ax_dir.Z()]))
    except Exception:
        pass

    n_solids = _count_subshapes(ocp, shape, ocp["TopAbs_SOLID"])
    n_shells = _count_subshapes(ocp, shape, ocp["TopAbs_SHELL"])
    n_faces = _count_subshapes(ocp, shape, ocp["TopAbs_FACE"])
    n_edges = _count_subshapes(ocp, shape, ocp["TopAbs_EDGE"])

    # 遍历实体
    bodies: list[dict[str, Any]] = []
    solid_exp = ocp["TopExp_Explorer"](shape, ocp["TopAbs_SOLID"])
    idx = 0
    while solid_exp.More():
        idx += 1
        solid = ocp["TopoDS"].Solid_s(solid_exp.Current())
        sb = _bbox_dict(_exact_bbox(ocp, solid))
        svp = ocp["GProp_GProps"]()
        ocp["BRepGProp"].VolumeProperties_s(solid, svp)
        bodies.append({
            "name": f"Solid_{idx}",
            "bbox_mm": sb["min"] + sb["max"],
            "size_mm": sb["size"],
            "volume_mm3": round(float(svp.Mass()), 3),
        })
        solid_exp.Next()

    surf_map = {
        ocp["GeomAbs_Plane"]: "Plane",
        ocp["GeomAbs_Cylinder"]: "Cylinder",
        ocp["GeomAbs_Cone"]: "Cone",
        ocp["GeomAbs_Sphere"]: "Sphere",
        ocp["GeomAbs_Torus"]: "Torus",
        ocp["GeomAbs_BSplineSurface"]: "BSpline",
        ocp["GeomAbs_BezierSurface"]: "Bezier",
        ocp["GeomAbs_SurfaceOfRevolution"]: "Revolution",
        ocp["GeomAbs_SurfaceOfExtrusion"]: "Extrusion",
        ocp["GeomAbs_OtherSurface"]: "Other",
    }

    surface_counts: Counter[str] = Counter()
    raw_cylinders: list[dict[str, Any]] = []
    cones: list[dict[str, Any]] = []
    planar_faces: list[dict[str, Any]] = []

    if include_brep:
        face_exp = ocp["TopExp_Explorer"](shape, ocp["TopAbs_FACE"])
        while face_exp.More():
            face = ocp["TopoDS"].Face_s(face_exp.Current())
            surf = ocp["BRepAdaptor_Surface"](face, True)
            st = surf.GetType()
            surface_counts[surf_map.get(st, str(st))] += 1

            fprops = ocp["GProp_GProps"]()
            ocp["BRepGProp"].SurfaceProperties_s(face, fprops)
            area_mm2 = round(float(fprops.Mass()), 3)
            fbounds = _exact_bbox(ocp, face)
            face_box_mm = [round(v, 3) for v in fbounds]
            is_hole = bool(face.Orientation() == ocp["TopAbs_REVERSED"])
            role = "hole" if is_hole else "outer"

            if st == ocp["GeomAbs_Cylinder"] and len(raw_cylinders) < max_cylinders:
                cyl = surf.Cylinder()
                r = float(cyl.Radius())
                ax = cyl.Axis()
                loc = ax.Location()
                d = ax.Direction()
                axis = _canonical_axis([d.X(), d.Y(), d.Z()])
                origin_mm = [round(loc.X(), 3), round(loc.Y(), 3), round(loc.Z(), 3)]
                axis_pt = _point_line_perp_foot(origin_mm, axis)
                t0, t1 = _face_axial_span(ocp, face, axis, fbounds)
                u0 = float(surf.FirstUParameter())
                u1 = float(surf.LastUParameter())
                sweep_deg = round(min(360.0, abs(u1 - u0) * 180.0 / math.pi), 2)
                raw_cylinders.append({
                    "diameter_mm": round(2.0 * r, 4),
                    "radius_mm": round(r, 4),
                    "role": role,
                    "axis": axis,
                    "axis_point_mm": axis_pt,
                    "origin_mm": origin_mm,
                    "axial_range_mm": [t0, t1],
                    "length_mm": round(abs(t1 - t0), 4),
                    "sweep_deg": sweep_deg,
                    "face_box_mm": face_box_mm,
                    "area_mm2": area_mm2,
                })

            elif st == ocp["GeomAbs_Cone"] and len(cones) < max_cylinders:
                cone = surf.Cone()
                semi_rad = abs(float(cone.SemiAngle()))
                half_angle_deg = round(math.degrees(semi_rad), 3)
                ax = cone.Axis()
                loc = ax.Location()
                d = ax.Direction()
                axis = _canonical_axis([d.X(), d.Y(), d.Z()])
                origin_mm = [round(loc.X(), 3), round(loc.Y(), 3), round(loc.Z(), 3)]
                axis_pt = _point_line_perp_foot(origin_mm, axis)
                t0, t1 = _face_axial_span(ocp, face, axis, fbounds)
                length_mm = round(abs(t1 - t0), 4)
                # 通过锥顶点到 [t0, t1] 的轴向距离反推精确大小端直径
                apex = cone.Apex()
                t_apex = apex.X() * axis[0] + apex.Y() * axis[1] + apex.Z() * axis[2]
                tan_a = math.tan(semi_rad)
                d0 = 2.0 * abs(t0 - t_apex) * tan_a
                d1 = 2.0 * abs(t1 - t_apex) * tan_a
                cones.append({
                    "half_angle_deg": half_angle_deg,
                    "min_diameter_mm": round(min(d0, d1), 3),
                    "max_diameter_mm": round(max(d0, d1), 3),
                    "role": role,
                    "axis": axis,
                    "axis_point_mm": axis_pt,
                    "axial_range_mm": [t0, t1],
                    "length_mm": length_mm,
                    "is_45_chamfer": bool(abs(half_angle_deg - 45.0) <= 1.5),
                    "area_mm2": area_mm2,
                })

            elif st == ocp["GeomAbs_Plane"]:
                pln = surf.Plane()
                d = pln.Axis().Direction()
                normal = _canonical_axis([d.X(), d.Y(), d.Z()])
                loc = pln.Location()
                pos = round(loc.X() * normal[0] + loc.Y() * normal[1] + loc.Z() * normal[2], 4)
                planar_faces.append({
                    "normal": normal,
                    "axial_pos_mm": pos,
                    "area_mm2": area_mm2,
                })

            face_exp.Next()

    raw_cylinders.sort(key=lambda item: (-item["diameter_mm"], item["axial_range_mm"][0]))
    merged_cylinders = _merge_coaxial_cylinders(raw_cylinders) if include_brep else []
    detected = (
        _detect_features(
            bbox=bbox,
            raw_cylinders=raw_cylinders,
            merged_cylinders=merged_cylinders,
            cones=cones,
            planar_faces=planar_faces,
        )
        if include_brep
        else {}
    )

    meta = load_meta or {}
    header = meta.get("header") or {}
    src = Path(source_path) if source_path else Path(meta.get("source_path") or "model.step")

    return {
        "ok": True,
        "format": "STEP",
        "path": str(src),
        "title": src.stem,
        "doc_type": "assembly" if n_solids > 1 else "part",
        "step_schema": header.get("step_schema"),
        "originating_system": header.get("originating_system"),
        "ocp_version": _get_dist_version("cadquery-ocp"),
        "load_seconds": meta.get("load_seconds"),
        "bounding_box_mm": bbox,
        "mass_properties": {
            "volume_mm3": round(float(vprops.Mass()), 3),
            "surface_area_mm2": round(float(sprops.Mass()), 3),
            "center_of_mass_mm": [round(com.X(), 3), round(com.Y(), 3), round(com.Z(), 3)],
            "principal_axes": principal_axes,
        },
        "topology": {
            "solids": n_solids,
            "shells": n_shells,
            "faces": n_faces,
            "edges": n_edges,
            "surface_types": dict(surface_counts),
        },
        "bodies": bodies,
        "cylinders": raw_cylinders,
        "merged_cylinders": merged_cylinders,
        "cones": cones,
        "detected_features": detected,
        "summary_counts": {
            "bodies": len(bodies),
            "raw_cylinders": len(raw_cylinders),
            "merged_cylinders": len(merged_cylinders),
            "cones": len(cones),
            "holes": len(detected.get("holes", [])),
            "keyways": len(detected.get("keyways", [])),
            "chamfers": len(detected.get("chamfers", [])),
        },
    }


def _sample_curve_adaptive(
    ocp: dict[str, Any],
    curve: Any,
    chord_tol: float = 0.05,
    max_pts: int = 360,
) -> list[tuple[float, float, float]]:
    """使用曲率自适应偏转采样任意 3D B-Rep 曲线，保证螺旋线/样条顺滑无多边形折角。"""
    u0 = float(curve.FirstParameter())
    u1 = float(curve.LastParameter())
    if not (math.isfinite(u0) and math.isfinite(u1)):
        return []

    ctype = curve.GetType()
    if ctype == ocp["GeomAbs_Line"]:
        p0 = curve.Value(u0)
        p1 = curve.Value(u1)
        return [
            (float(p0.X()), float(p0.Y()), float(p0.Z())),
            (float(p1.X()), float(p1.Y()), float(p1.Z())),
        ]

    if ctype in (ocp["GeomAbs_Circle"], ocp["GeomAbs_Ellipse"]):
        span = abs(u1 - u0)
        n_pts = max(12, min(96, int(math.ceil(span * 36.0 / math.pi))))
        pts: list[tuple[float, float, float]] = []
        for k in range(n_pts):
            u = u0 + (u1 - u0) * (k / max(1, n_pts - 1))
            p = curve.Value(u)
            pts.append((float(p.X()), float(p.Y()), float(p.Z())))
        return pts

    try:
        algo = ocp["GCPnts_QuasiUniformDeflection"](curve, max(0.01, float(chord_tol)))
        if algo.IsDone() and algo.NbPoints() >= 2:
            n_raw = algo.NbPoints()
            step = max(1, n_raw // max_pts)
            indices = list(range(1, n_raw + 1, step))
            if indices[-1] != n_raw:
                indices.append(n_raw)
            pts = []
            for idx in indices:
                p = algo.Value(idx)
                pts.append((float(p.X()), float(p.Y()), float(p.Z())))
            if len(pts) >= 2:
                return pts
    except Exception:
        pass

    n_fallback = 48
    pts = []
    for k in range(n_fallback):
        u = u0 + (u1 - u0) * (k / (n_fallback - 1))
        p = curve.Value(u)
        pts.append((float(p.X()), float(p.Y()), float(p.Z())))
    return pts


def _sample_edge_polylines(
    ocp: dict[str, Any],
    shape: Any,
    chord_tol: float = 0.08,
) -> list[list[tuple[float, float, float]]]:
    """采样 TopoDS_Shape 的全部唯一 B-Rep 边为 3D 折线（供等轴测三维预览）。"""
    polylines: list[list[tuple[float, float, float]]] = []
    seen_hashes: set[int] = set()

    exp = ocp["TopExp_Explorer"](shape, ocp["TopAbs_EDGE"])
    while exp.More():
        edge = ocp["TopoDS"].Edge_s(exp.Current())
        try:
            eh = hash(edge)
            if eh in seen_hashes:
                exp.Next()
                continue
            seen_hashes.add(eh)
        except Exception:
            pass

        try:
            curve = ocp["BRepAdaptor_Curve"](edge)
            pts = _sample_curve_adaptive(ocp, curve, chord_tol=chord_tol)
            if len(pts) >= 2:
                polylines.append(pts)
        except Exception:
            pass
        exp.Next()
    return polylines


def _make_first_angle_view_axes(
    recommended_projection: dict[str, Any] | None = None,
) -> dict[str, tuple[list[float], list[float], list[float]]]:
    """依据 GB/T 14689 第一角投影构造各正交视图 (eye_dir, x_right_dir, y_up_dir)。"""
    rec = recommended_projection or {}
    raw_eye = rec.get("front_view_dir", [0.0, -1.0, 0.0])
    raw_x = rec.get("front_x_dir", [1.0, 0.0, 0.0])
    eye_f = _unit_vec(raw_eye)
    x_f = _unit_vec([raw_x[i] - _vec_dot(raw_x, eye_f) * eye_f[i] for i in range(3)])
    y_f = _unit_vec(_vec_cross(eye_f, x_f))

    views = {
        "front": (eye_f, x_f, y_f),
        "top": (y_f, x_f, [-eye_f[0], -eye_f[1], -eye_f[2]]),
        "left": ([-x_f[0], -x_f[1], -x_f[2]], eye_f, y_f),
        "right": (x_f, [-eye_f[0], -eye_f[1], -eye_f[2]], y_f),
    }
    for vname, (ve, vx, vy) in views.items():
        if abs(_vec_dot(_vec_cross(ve, vx), vy) - 1.0) > 1e-4:
            raise ValueError(f"视图 {vname} 投影坐标系非右手正交基: eye={ve}, x={vx}, y={vy}")
    return views


def _extract_hlr_primitives(
    ocp: dict[str, Any],
    compound: Any,
    *,
    chord_tol: float = 0.05,
) -> list[dict[str, Any]]:
    """将 HLR 投影输出的二维拓扑边集转化为真解析 DXF 图元（LINE / CIRCLE / ARC / POLYLINE）。"""
    if compound is None or compound.IsNull():
        return []

    ocp["BRepLib"].BuildCurves3d_s(compound)
    primitives: list[dict[str, Any]] = []
    seen_lines: set[tuple[float, float, float, float]] = set()
    seen_circles: set[tuple[float, float, float]] = set()

    exp = ocp["TopExp_Explorer"](compound, ocp["TopAbs_EDGE"])
    while exp.More():
        edge = ocp["TopoDS"].Edge_s(exp.Current())
        try:
            curve = ocp["BRepAdaptor_Curve"](edge)
            u0 = float(curve.FirstParameter())
            u1 = float(curve.LastParameter())
            if not (math.isfinite(u0) and math.isfinite(u1)) or abs(u1 - u0) < 1e-9:
                exp.Next()
                continue
            ctype = curve.GetType()

            if ctype == ocp["GeomAbs_Line"]:
                p0 = curve.Value(u0)
                p1 = curve.Value(u1)
                x1, y1 = float(p0.X()), float(p0.Y())
                x2, y2 = float(p1.X()), float(p1.Y())
                if math.hypot(x2 - x1, y2 - y1) < 1e-4:
                    exp.Next()
                    continue
                k1 = (round(x1, 3), round(y1, 3))
                k2 = (round(x2, 3), round(y2, 3))
                line_key = (k1[0], k1[1], k2[0], k2[1]) if k1 <= k2 else (k2[0], k2[1], k1[0], k1[1])
                if line_key not in seen_lines:
                    seen_lines.add(line_key)
                    primitives.append({
                        "type": "LINE",
                        "p1": (x1, y1),
                        "p2": (x2, y2),
                    })

            elif ctype == ocp["GeomAbs_Circle"]:
                circ = curve.Circle()
                r = float(circ.Radius())
                if r < 1e-4:
                    exp.Next()
                    continue
                loc = circ.Location()
                cx, cy = float(loc.X()), float(loc.Y())
                span = abs(u1 - u0)
                if span >= 2.0 * math.pi - 1e-3:
                    ckey = (round(cx, 3), round(cy, 3), round(r, 3))
                    if ckey not in seen_circles:
                        seen_circles.add(ckey)
                        primitives.append({
                            "type": "CIRCLE",
                            "center": (cx, cy),
                            "radius": r,
                        })
                else:
                    # 三点验向法：确保逆时针 [start_deg -> end_deg] 严格经过中点，避免优弧反转
                    p0 = curve.Value(u0)
                    pm = curve.Value(0.5 * (u0 + u1))
                    p1 = curve.Value(u1)
                    a0 = math.degrees(math.atan2(float(p0.Y()) - cy, float(p0.X()) - cx)) % 360.0
                    am = math.degrees(math.atan2(float(pm.Y()) - cy, float(pm.X()) - cx)) % 360.0
                    a1 = math.degrees(math.atan2(float(p1.Y()) - cy, float(p1.X()) - cx)) % 360.0
                    ccw_span = (a1 - a0) % 360.0
                    ccw_mid = (am - a0) % 360.0
                    if ccw_mid <= ccw_span + 1e-3:
                        start_deg, end_deg = a0, a1
                    else:
                        start_deg, end_deg = a1, a0
                    primitives.append({
                        "type": "ARC",
                        "center": (cx, cy),
                        "radius": r,
                        "start_deg": start_deg,
                        "end_deg": end_deg,
                    })

            else:
                pts3 = _sample_curve_adaptive(ocp, curve, chord_tol=chord_tol)
                if len(pts3) >= 2:
                    primitives.append({
                        "type": "POLYLINE",
                        "points": [(p[0], p[1]) for p in pts3],
                    })
        except Exception:
            pass
        exp.Next()

    return primitives


def _primitives_bbox(layers: dict[str, list[dict[str, Any]]]) -> list[float] | None:
    """计算二维图元字典集合的精确包围盒 [umin, vmin, umax, vmax]。"""
    xs: list[float] = []
    ys: list[float] = []
    for prims in layers.values():
        for pr in prims:
            pt = pr["type"]
            if pt == "LINE":
                xs.extend([pr["p1"][0], pr["p2"][0]])
                ys.extend([pr["p1"][1], pr["p2"][1]])
            elif pt == "CIRCLE":
                cx, cy = pr["center"]
                r = pr["radius"]
                xs.extend([cx - r, cx + r])
                ys.extend([cy - r, cy + r])
            elif pt == "ARC":
                cx, cy = pr["center"]
                r = pr["radius"]
                a0 = pr["start_deg"] % 360.0
                a1 = pr["end_deg"] % 360.0
                span = (a1 - a0) % 360.0
                for deg in (a0, a1):
                    rad = math.radians(deg)
                    xs.append(cx + r * math.cos(rad))
                    ys.append(cy + r * math.sin(rad))
                for qdeg in (0.0, 90.0, 180.0, 270.0):
                    if ((qdeg - a0) % 360.0) <= span + 1e-4:
                        rad = math.radians(qdeg)
                        xs.append(cx + r * math.cos(rad))
                        ys.append(cy + r * math.sin(rad))
            elif pt == "POLYLINE":
                for px, py in pr["points"]:
                    xs.append(px)
                    ys.append(py)
    if not xs or not ys:
        return None
    return [min(xs), min(ys), max(xs), max(ys)]


def _build_view_centerlines(
    view_bbox: list[float] | None,
    eye_dir: Sequence[float],
    x_right_dir: Sequence[float],
    y_up_dir: Sequence[float],
    summary: dict[str, Any] | None,
    *,
    overhang_mm: float = 5.0,
) -> list[dict[str, Any]]:
    """根据主回转轴（及正交孔特征）在二维投影平面生成国标细点画中心线。"""
    if view_bbox is None or summary is None:
        return []
    det = summary.get("detected_features") or {}
    if not det.get("is_rotational_part"):
        return []
    axis = det.get("primary_axis")
    axis_pt = det.get("primary_axis_point_mm") or [0.0, 0.0, 0.0]
    if not axis:
        return []

    umin, vmin, umax, vmax = view_bbox
    u0 = _vec_dot(axis_pt, x_right_dir)
    v0 = _vec_dot(axis_pt, y_up_dir)
    au = _vec_dot(axis, x_right_dir)
    av = _vec_dot(axis, y_up_dir)
    mag = math.hypot(au, av)

    lines: list[dict[str, Any]] = []
    if mag < 0.05:
        # 主轴垂直于当前视图平面（端视图）：画十字中心线
        lines.append({"type": "LINE", "p1": (umin - overhang_mm, v0), "p2": (umax + overhang_mm, v0)})
        lines.append({"type": "LINE", "p1": (u0, vmin - overhang_mm), "p2": (u0, vmax + overhang_mm)})
    else:
        du, dv = au / mag, av / mag
        x0, y0, x1, y1 = umin - overhang_mm, vmin - overhang_mm, umax + overhang_mm, vmax + overhang_mm
        t_hits: list[float] = []
        if abs(du) > 1e-6:
            for xb in (x0, x1):
                t = (xb - u0) / du
                yv = v0 + t * dv
                if y0 - 1e-3 <= yv <= y1 + 1e-3:
                    t_hits.append(t)
        if abs(dv) > 1e-6:
            for yb in (y0, y1):
                t = (yb - v0) / dv
                xu = u0 + t * du
                if x0 - 1e-3 <= xu <= x1 + 1e-3:
                    t_hits.append(t)
        if len(t_hits) >= 2:
            tmin, tmax = min(t_hits), max(t_hits)
            if tmax - tmin > 1.0:
                lines.append({
                    "type": "LINE",
                    "p1": (u0 + tmin * du, v0 + tmin * dv),
                    "p2": (u0 + tmax * du, v0 + tmax * dv),
                })
    return lines


def project_shape_hlr(
    shape: Any,
    eye_dir: Sequence[float],
    x_right_dir: Sequence[float],
    *,
    include_hidden: bool = False,
    include_smooth: bool = False,
    chord_tol: float = 0.05,
    summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """对 TopoDS_Shape 执行 OpenCASCADE HLRBRep_Algo 精确消隐投影并提取分层二维图元。"""
    ocp = _import_ocp()
    t0 = time.monotonic()

    ax2 = ocp["gp_Ax2"](
        ocp["gp_Pnt"](0.0, 0.0, 0.0),
        ocp["gp_Dir"](float(eye_dir[0]), float(eye_dir[1]), float(eye_dir[2])),
        ocp["gp_Dir"](float(x_right_dir[0]), float(x_right_dir[1]), float(x_right_dir[2])),
    )
    hlr = ocp["HLRBRep_Algo"]()
    hlr.Add(shape)
    hlr.Projector(ocp["HLRAlgo_Projector"](ax2))
    hlr.Update()
    hlr.Hide()

    to_shape = ocp["HLRBRep_HLRToShape"](hlr)

    outline_prims: list[dict[str, Any]] = []
    outline_prims.extend(_extract_hlr_primitives(ocp, to_shape.VCompound(), chord_tol=chord_tol))
    outline_prims.extend(_extract_hlr_primitives(ocp, to_shape.OutLineVCompound(), chord_tol=chord_tol))

    hidden_prims: list[dict[str, Any]] = []
    if include_hidden:
        hidden_prims.extend(_extract_hlr_primitives(ocp, to_shape.HCompound(), chord_tol=chord_tol))
        hidden_prims.extend(_extract_hlr_primitives(ocp, to_shape.OutLineHCompound(), chord_tol=chord_tol))

    smooth_prims: list[dict[str, Any]] = []
    if include_smooth:
        smooth_prims.extend(_extract_hlr_primitives(ocp, to_shape.Rg1LineVCompound(), chord_tol=chord_tol))

    layers: dict[str, list[dict[str, Any]]] = {
        "OUTLINE": outline_prims,
        "HIDDEN": hidden_prims,
        "THIN": smooth_prims,
    }
    geom_bbox = _primitives_bbox(layers)
    y_up_dir = _unit_vec(_vec_cross(eye_dir, x_right_dir))
    layers["CENTER"] = _build_view_centerlines(geom_bbox, eye_dir, x_right_dir, y_up_dir, summary)

    elapsed = round(time.monotonic() - t0, 3)
    return {
        "layers": layers,
        "bbox_2d": [round(v, 4) for v in geom_bbox] if geom_bbox else None,
        "elapsed_s": elapsed,
        "counts": {k: len(v) for k, v in layers.items()},
    }


def _extract_section_hatch_loops(
    ocp: dict[str, Any],
    cut_shape: Any,
    cut_origin: Sequence[float],
    eye_unit: Sequence[float],
    x_unit: Sequence[float],
    y_unit: Sequence[float],
    *,
    chord_tol: float = 0.05,
) -> list[list[tuple[float, float]]]:
    """从剖切后的 3D 实体中提取所有落于剖切平面上的截面封闭 Wire 环（用于 2D 偶奇扫描剖面线填充）。"""
    loops: list[list[tuple[float, float]]] = []
    face_exp = ocp["TopExp_Explorer"](cut_shape, ocp["TopAbs_FACE"])
    while face_exp.More():
        face = ocp["TopoDS"].Face_s(face_exp.Current())
        surf = ocp["BRepAdaptor_Surface"](face, True)
        if surf.GetType() == ocp["GeomAbs_Plane"]:
            pln = surf.Plane()
            n_dir = pln.Axis().Direction()
            n_vec = [float(n_dir.X()), float(n_dir.Y()), float(n_dir.Z())]
            if face.Orientation() == ocp["TopAbs_REVERSED"]:
                n_vec = [-n_vec[0], -n_vec[1], -n_vec[2]]
            if _vec_dot(n_vec, eye_unit) > 0.999:
                loc = pln.Location()
                dist_to_cut = abs(
                    _vec_dot(
                        [float(loc.X()) - float(cut_origin[0]), float(loc.Y()) - float(cut_origin[1]), float(loc.Z()) - float(cut_origin[2])],
                        eye_unit,
                    )
                )
                if dist_to_cut <= 0.05:
                    wire_exp = ocp["TopExp_Explorer"](face, ocp["TopAbs_WIRE"])
                    while wire_exp.More():
                        wire = ocp["TopoDS"].Wire_s(wire_exp.Current())
                        w_exp = ocp["BRepTools_WireExplorer"](wire, face)
                        ring_2d: list[tuple[float, float]] = []
                        while w_exp.More():
                            edge = w_exp.Current()
                            cur_ori = w_exp.Orientation()
                            adaptor = ocp["BRepAdaptor_Curve"](edge)
                            pts_3d = _sample_curve_adaptive(ocp, adaptor, chord_tol=chord_tol)
                            if cur_ori == ocp["TopAbs_REVERSED"]:
                                pts_3d = list(reversed(pts_3d))
                            for p3 in pts_3d:
                                p2 = (
                                    round(_vec_dot(p3, x_unit), 4),
                                    round(_vec_dot(p3, y_unit), 4),
                                )
                                if not ring_2d or math.hypot(p2[0] - ring_2d[-1][0], p2[1] - ring_2d[-1][1]) > 1e-4:
                                    ring_2d.append(p2)
                            w_exp.Next()
                        if len(ring_2d) >= 2 and math.hypot(ring_2d[0][0] - ring_2d[-1][0], ring_2d[0][1] - ring_2d[-1][1]) <= 1e-3:
                            ring_2d.pop()
                        if len(ring_2d) >= 3:
                            loops.append(ring_2d)
                        wire_exp.Next()
        face_exp.Next()
    return loops


def project_section_hlr(
    shape: Any,
    eye_dir: Sequence[float],
    x_right_dir: Sequence[float],
    *,
    cut_origin: Sequence[float] | None = None,
    include_hidden: bool = False,
    include_smooth: bool = False,
    chord_tol: float = 0.05,
    summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    对 3D STEP 实体执行单一平面全剖布尔切割，并对剖后实体运行 HLR 消隐投影：
    自动产出包含剖切截面轮廓及后方通孔/沉孔端面可见粗实线的 OUTLINE 图层与精确剖面环 hatch_loops。
    """
    ocp = _import_ocp()
    t0 = time.monotonic()

    bounds = _exact_bbox(ocp, shape)
    cx = 0.5 * (bounds[0] + bounds[3])
    cy = 0.5 * (bounds[1] + bounds[4])
    cz = 0.5 * (bounds[2] + bounds[5])
    span = max(10.0, bounds[3] - bounds[0], bounds[4] - bounds[1], bounds[5] - bounds[2])

    if cut_origin is None:
        pt_default = (summary or {}).get("detected_features", {}).get("primary_axis_point_mm")
        origin = [float(pt_default[0]), float(pt_default[1]), float(pt_default[2])] if pt_default and len(pt_default) == 3 else [cx, cy, cz]
    else:
        origin = [float(cut_origin[0]), float(cut_origin[1]), float(cut_origin[2])]

    eye_unit = _unit_vec(eye_dir)
    x_unit = _unit_vec(x_right_dir)
    y_unit = _unit_vec(_vec_cross(eye_unit, x_unit))

    # 构造覆盖 +eye_dir 前半空间的切割盒并切除，保留剖切面后方实体
    half_s = span * 3.0
    local_box = ocp["BRepPrimAPI_MakeBox"](
        ocp["gp_Pnt"](-half_s, -half_s, 0.0),
        ocp["gp_Pnt"](half_s, half_s, half_s),
    ).Shape()

    world_ax3 = ocp["gp_Ax3"](
        ocp["gp_Pnt"](0.0, 0.0, 0.0),
        ocp["gp_Dir"](0.0, 0.0, 1.0),
        ocp["gp_Dir"](1.0, 0.0, 0.0),
    )
    cut_ax3 = ocp["gp_Ax3"](
        ocp["gp_Pnt"](origin[0], origin[1], origin[2]),
        ocp["gp_Dir"](eye_unit[0], eye_unit[1], eye_unit[2]),
        ocp["gp_Dir"](x_unit[0], x_unit[1], x_unit[2]),
    )
    trsf = ocp["gp_Trsf"]()
    trsf.SetDisplacement(world_ax3, cut_ax3)
    cut_box = ocp["BRepBuilderAPI_Transform"](local_box, trsf, True).Shape()

    cutter = ocp["BRepAlgoAPI_Cut"](shape, cut_box)
    cutter.Build()
    if not cutter.IsDone():
        raise RuntimeError("OCP 三维布尔剖切失败，请检查剖切原点与实体拓扑")
    cut_shape = cutter.Shape()

    hlr_res = project_shape_hlr(
        cut_shape,
        eye_unit,
        x_unit,
        include_hidden=include_hidden,
        include_smooth=include_smooth,
        chord_tol=chord_tol,
        summary=summary,
    )
    hatch_loops = _extract_section_hatch_loops(
        ocp,
        cut_shape,
        origin,
        eye_unit,
        x_unit,
        y_unit,
        chord_tol=chord_tol,
    )
    hlr_res["hatch_loops"] = hatch_loops
    hlr_res["cut_origin_mm"] = [round(v, 4) for v in origin]
    hlr_res["elapsed_s"] = round(time.monotonic() - t0, 3)
    return hlr_res


def _offset_primitive(pr: dict[str, Any], dx: float, dy: float) -> dict[str, Any]:
    pt = pr["type"]
    if pt == "LINE":
        return {"type": "LINE", "p1": (pr["p1"][0] + dx, pr["p1"][1] + dy), "p2": (pr["p2"][0] + dx, pr["p2"][1] + dy)}
    if pt in ("CIRCLE", "ARC"):
        out = dict(pr)
        out["center"] = (pr["center"][0] + dx, pr["center"][1] + dy)
        return out
    return {"type": "POLYLINE", "points": [(p[0] + dx, p[1] + dy) for p in pr["points"]]}


def export_step_hlr_dxf(
    shape: Any,
    dxf_path: str | Path,
    *,
    summary: dict[str, Any] | None = None,
    views: Sequence[str] = ("front", "top", "left"),
    include_hidden: bool = False,
    include_smooth: bool = False,
    include_centerlines: bool = True,
    view_gap_mm: float | None = None,
    chord_tol: float = 0.05,
    hlr_cache: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """导出按国标第一角投影与标准图层组织的 1:1 真尺寸 HLR 消隐 DXF 文件。"""
    import ezdxf

    rec_proj = (summary or {}).get("detected_features", {}).get("recommended_projection")
    view_axes = _make_first_angle_view_axes(rec_proj)

    req_views = [v.strip().lower() for v in views if v and v.strip()]
    if not req_views:
        req_views = ["front", "top", "left"]
    for vname in req_views:
        if vname not in view_axes:
            raise ValueError(f"不支持的视图名: {vname}（可选: {', '.join(view_axes.keys())}）")

    cache = hlr_cache if hlr_cache is not None else {}
    projected: dict[str, dict[str, Any]] = {}
    for vname in req_views:
        if vname not in cache:
            eye_d, x_d, _ = view_axes[vname]
            cache[vname] = project_shape_hlr(
                shape,
                eye_d,
                x_d,
                include_hidden=include_hidden,
                include_smooth=include_smooth,
                chord_tol=chord_tol,
                summary=summary,
            )
        projected[vname] = cache[vname]

    # 计算视图间安全间距（避免相邻视图与中心线出头发生碰撞）
    ref_v = "front" if "front" in projected else req_views[0]
    ref_bb = projected[ref_v]["bbox_2d"] or [0.0, 0.0, 100.0, 100.0]
    ref_w = max(10.0, ref_bb[2] - ref_bb[0])
    ref_h = max(10.0, ref_bb[3] - ref_bb[1])
    gap = float(view_gap_mm) if view_gap_mm is not None else round(max(35.0, min(80.0, max(ref_w, ref_h) * 0.22)), 1)

    # 第一角投影定位：front 左下角落在 (0, 0)，top 在正下方长对正，left 在正右侧高平齐
    offsets: dict[str, tuple[float, float]] = {}
    if "front" in projected and projected["front"]["bbox_2d"]:
        fbb = projected["front"]["bbox_2d"]
        ox_f, oy_f = -fbb[0], -fbb[1]
        offsets["front"] = (ox_f, oy_f)
        fw = fbb[2] - fbb[0]
        if "top" in projected and projected["top"]["bbox_2d"]:
            tbb = projected["top"]["bbox_2d"]
            offsets["top"] = (ox_f, -gap - tbb[3])
        if "left" in projected and projected["left"]["bbox_2d"]:
            lbb = projected["left"]["bbox_2d"]
            offsets["left"] = (fw + gap - lbb[0], oy_f)
        if "right" in projected and projected["right"]["bbox_2d"]:
            rbb = projected["right"]["bbox_2d"]
            offsets["right"] = (-gap - rbb[2], oy_f)
    else:
        cursor_x = 0.0
        for vname in req_views:
            vbb = projected[vname]["bbox_2d"]
            if not vbb:
                offsets[vname] = (0.0, 0.0)
                continue
            offsets[vname] = (cursor_x - vbb[0], -vbb[1])
            cursor_x += (vbb[2] - vbb[0]) + gap

    doc = ezdxf.new("R2010", setup=True)
    doc.header["$INSUNITS"] = 4  # 毫米
    msp = doc.modelspace()

    layer_specs = {
        "OUTLINE": (7, "CONTINUOUS", 50),
        "HIDDEN": (4, "DASHED", 25),
        "CENTER": (1, "CENTER", 20),
        "THIN": (3, "CONTINUOUS", 25),
    }
    for lname, (aci, ltype, lw) in layer_specs.items():
        eff_lt = ltype if ltype in doc.linetypes else "CONTINUOUS"
        if lname not in doc.layers:
            doc.layers.add(lname, color=aci, linetype=eff_lt, lineweight=lw)

    views_meta: dict[str, Any] = {}
    for vname in req_views:
        pdata = projected[vname]
        dx, dy = offsets.get(vname, (0.0, 0.0))
        view_layers: dict[str, list[dict[str, Any]]] = {}
        for lname in ("OUTLINE", "HIDDEN", "THIN", "CENTER"):
            if lname == "CENTER" and not include_centerlines:
                continue
            prims = pdata["layers"].get(lname) or []
            shifted = [_offset_primitive(pr, dx, dy) for pr in prims]
            view_layers[lname] = shifted
            for pr in shifted:
                pt = pr["type"]
                if pt == "LINE":
                    msp.add_line(pr["p1"], pr["p2"], dxfattribs={"layer": lname})
                elif pt == "CIRCLE":
                    msp.add_circle(pr["center"], pr["radius"], dxfattribs={"layer": lname})
                elif pt == "ARC":
                    msp.add_arc(
                        pr["center"],
                        pr["radius"],
                        pr["start_deg"],
                        pr["end_deg"],
                        dxfattribs={"layer": lname},
                    )
                elif pt == "POLYLINE":
                    msp.add_lwpolyline(pr["points"], dxfattribs={"layer": lname})

        raw_bb = pdata["bbox_2d"]
        placed_bb = (
            [round(raw_bb[0] + dx, 4), round(raw_bb[1] + dy, 4), round(raw_bb[2] + dx, 4), round(raw_bb[3] + dy, 4)]
            if raw_bb
            else None
        )
        clip_bb = _primitives_bbox(view_layers)
        views_meta[vname] = {
            "bbox_mm": placed_bb,
            "clip_box_mm": [round(v, 4) for v in clip_bb] if clip_bb else placed_bb,
            "offset_mm": [round(dx, 4), round(dy, 4)],
            "elapsed_s": pdata["elapsed_s"],
            "entity_counts": {k: len(v) for k, v in view_layers.items()},
        }

    out_path = Path(dxf_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(out_path))

    return {
        "dxf_path": str(out_path.resolve()),
        "projection_standard": "GB/T 14689 第一角投影",
        "include_hidden": include_hidden,
        "include_smooth": include_smooth,
        "view_gap_mm": gap,
        "views": views_meta,
    }


def _sample_mesh_triangles(
    ocp: dict[str, Any],
    shape: Any,
    deflection: float,
) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
    """触发 BRepMesh 离散并提取去重后的三角面片，用于淡灰实体着色。"""
    ocp["BRepMesh_IncrementalMesh"](shape, max(0.05, deflection), False, 0.5, True)
    verts: list[tuple[float, float, float]] = []
    tris: list[tuple[int, int, int]] = []
    loc = ocp["TopLoc_Location"]()

    exp = ocp["TopExp_Explorer"](shape, ocp["TopAbs_FACE"])
    while exp.More():
        face = ocp["TopoDS"].Face_s(exp.Current())
        tri = ocp["BRep_Tool"].Triangulation_s(face, loc)
        if tri is not None:
            trsf = loc.Transformation()
            base_idx = len(verts)
            n_nodes = tri.NbNodes()
            n_tris = tri.NbTriangles()
            for i in range(1, n_nodes + 1):
                p = tri.Node(i)
                if not loc.IsIdentity():
                    p = p.Transformed(trsf)
                verts.append((float(p.X()), float(p.Y()), float(p.Z())))
            for j in range(1, n_tris + 1):
                t = tri.Triangle(j)
                i1, i2, i3 = t.Get()
                tris.append((base_idx + i1 - 1, base_idx + i2 - 1, base_idx + i3 - 1))
        exp.Next()
    return verts, tris


def _configure_preview_fonts(matplotlib: Any) -> None:
    """配置 matplotlib 中文字体回退，避免预览图中文乱码方块。"""
    matplotlib.rcParams["axes.unicode_minus"] = False
    matplotlib.rcParams["font.sans-serif"] = [
        "Microsoft YaHei",
        "SimHei",
        "FangSong",
        "Noto Sans CJK SC",
        "WenQuanYi Micro Hei",
        "DejaVu Sans",
    ]


def _build_view_basis(
    view_dir: Sequence[float],
    up_hint: Sequence[float],
) -> tuple[list[float], list[float], list[float]]:
    """构造正交投影基向量 (u_right, v_up, n_towards_eye)。"""
    n = _unit_vec(view_dir)
    # 若 view_dir 与 up_hint 共线，改用备选参考向量
    if abs(_vec_dot(n, _unit_vec(up_hint))) > 0.99:
        up_hint = [0.0, 1.0, 0.0] if abs(n[1]) < 0.9 else [1.0, 0.0, 0.0]
    u = _unit_vec(_vec_cross(up_hint, n))
    v = _unit_vec(_vec_cross(n, u))
    return u, v, n


def _primitive_to_segments(pr: dict[str, Any], *, arc_step_deg: float = 4.0) -> list[tuple[float, float]]:
    """将 DXF 解析图元转为供 matplotlib 预览绘制的高精度 2D 点列。"""
    pt = pr["type"]
    if pt == "LINE":
        return [pr["p1"], pr["p2"]]
    if pt == "CIRCLE":
        cx, cy = pr["center"]
        r = pr["radius"]
        n = 90
        return [
            (cx + r * math.cos(2.0 * math.pi * k / n), cy + r * math.sin(2.0 * math.pi * k / n))
            for k in range(n + 1)
        ]
    if pt == "ARC":
        cx, cy = pr["center"]
        r = pr["radius"]
        a0 = pr["start_deg"] % 360.0
        a1 = pr["end_deg"] % 360.0
        span = (a1 - a0) % 360.0
        if span < 1e-4:
            span = 360.0
        n = max(12, int(math.ceil(span / arc_step_deg)) + 1)
        return [
            (
                cx + r * math.cos(math.radians(a0 + span * k / (n - 1))),
                cy + r * math.sin(math.radians(a0 + span * k / (n - 1))),
            )
            for k in range(n)
        ]
    return list(pr["points"])


def _draw_triad(ax: Any, u: Sequence[float], v: Sequence[float], umin: float, vmin: float, pad_u: float, pad_v: float, span_u: float, span_v: float) -> None:
    triad_len = min(span_u, span_v) * 0.12
    ox = umin - pad_u * 0.45
    oy = vmin - pad_v * 0.45
    for label, axis_3, col in (
        ("X", [1.0, 0.0, 0.0], "#DC2626"),
        ("Y", [0.0, 1.0, 0.0], "#16A34A"),
        ("Z", [0.0, 0.0, 1.0], "#2563EB"),
    ):
        du = _vec_dot(axis_3, u) * triad_len
        dv = _vec_dot(axis_3, v) * triad_len
        if math.hypot(du, dv) > 1e-3:
            ax.annotate(
                "",
                xy=(ox + du, oy + dv),
                xytext=(ox, oy),
                arrowprops=dict(arrowstyle="->", color=col, lw=1.2),
                zorder=5,
            )
            ax.text(ox + du * 1.18, oy + dv * 1.18, label, fontsize=7.5, color=col, fontweight="bold", ha="center", va="center", zorder=5)


def export_step_previews(
    shape: Any,
    preview_dir: str | Path,
    *,
    summary: dict[str, Any] | None = None,
    include_hidden: bool = False,
    include_smooth: bool = False,
    hlr_cache: dict[str, dict[str, Any]] | None = None,
    dpi: int = 180,
) -> dict[str, str]:
    """离屏渲染 4 视图（主/俯/左采用精确 HLR 消隐，等轴测采用着色+自适应高精度边线）。"""
    ocp = _import_ocp()
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection, PolyCollection
    import numpy as np

    _configure_preview_fonts(matplotlib)

    out_dir = Path(preview_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    bounds = _exact_bbox(ocp, shape)
    dx = max(1e-3, bounds[3] - bounds[0])
    dy = max(1e-3, bounds[4] - bounds[1])
    dz = max(1e-3, bounds[5] - bounds[2])
    diag = math.sqrt(dx * dx + dy * dy + dz * dz)

    rec = (summary or {}).get("detected_features", {}).get("recommended_projection")
    view_axes = _make_first_angle_view_axes(rec)
    cache = hlr_cache if hlr_cache is not None else {}

    ortho_specs = [
        ("front", "主视图 (Front · 第一角 HLR)"),
        ("top", "俯视图 (Top · HLR)"),
        ("left", "左视图 (Left · HLR)"),
    ]
    for vkey, _ in ortho_specs:
        if vkey not in cache:
            eye_d, x_d, _ = view_axes[vkey]
            cache[vkey] = project_shape_hlr(
                shape,
                eye_d,
                x_d,
                include_hidden=include_hidden,
                include_smooth=include_smooth,
                summary=summary,
            )

    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.5), dpi=dpi)
    fig.patch.set_facecolor("#F8FAFC")

    title_str = (summary or {}).get("title") or "STEP Model"
    fig.suptitle(
        f"STEP 工程预览 (HLR 消隐) — {title_str}  (外形: {dx:.2f} × {dy:.2f} × {dz:.2f} mm)",
        fontsize=13,
        fontweight="bold",
        color="#0F172A",
        y=0.975,
    )

    # 1. 前三个正交工程视图：严格使用 HLR 消隐分层图元
    for ax, (vkey, vtitle) in zip(axes.flat[:3], ortho_specs):
        ax.set_facecolor("#FFFFFF")
        eye_d, x_d, y_d = view_axes[vkey]
        pdata = cache[vkey]
        layers = pdata["layers"]

        layer_styles = [
            ("HIDDEN", "#64748B", 0.50, (0, (4, 2.5)), 0.85, 1),
            ("THIN", "#94A3B8", 0.40, "-", 0.70, 1),
            ("CENTER", "#DC2626", 0.55, (0, (10, 2.5, 2, 2.5)), 0.85, 2),
            ("OUTLINE", "#0F172A", 0.95, "-", 0.98, 3),
        ]
        for lname, col, lw, ls, alpha, zord in layer_styles:
            prims = layers.get(lname) or []
            if not prims:
                continue
            segs = []
            for pr in prims:
                pts = _primitive_to_segments(pr)
                if len(pts) >= 2:
                    segs.append(np.asarray(pts, dtype=float))
            if segs:
                lc = LineCollection(segs, colors=col, linewidths=lw, linestyles=ls, alpha=alpha, zorder=zord)
                ax.add_collection(lc)

        bb = pdata["bbox_2d"]
        if bb:
            umin, vmin, umax, vmax = bb
            span_u = max(1.0, umax - umin)
            span_v = max(1.0, vmax - vmin)
            pad_u = span_u * 0.14
            pad_v = span_v * 0.16
            ax.set_xlim(umin - pad_u, umax + pad_u)
            ax.set_ylim(vmin - pad_v, vmax + pad_v)
            ax.set_aspect("equal", adjustable="box")
            _draw_triad(ax, x_d, y_d, umin, vmin, pad_u, pad_v, span_u, span_v)
            ax.set_title(f"{vtitle}  [{span_u:.1f} × {span_v:.1f} mm]", fontsize=10, color="#1E293B", pad=6)
        else:
            ax.set_title(vtitle, fontsize=10)

        ax.grid(True, linestyle=":", linewidth=0.5, color="#CBD5E1", alpha=0.65)
        ax.tick_params(labelsize=7.5, colors="#475569")
        ax.set_xlabel("mm", fontsize=8, color="#64748B")

    # 2. 第四格：等轴测实体着色 + 高精度自适应边线
    ax_iso = axes.flat[3]
    ax_iso.set_facecolor("#FFFFFF")
    eye_f, x_f, y_f = view_axes["front"]
    iso_eye = _unit_vec([x_f[i] * 0.65 - eye_f[i] * 0.60 + y_f[i] * 0.46 for i in range(3)])
    u, v, n = _build_view_basis(iso_eye, y_f)
    u_np = np.asarray(u, dtype=float)
    v_np = np.asarray(v, dtype=float)
    n_np = np.asarray(n, dtype=float)

    polylines = _sample_edge_polylines(ocp, shape, chord_tol=max(0.05, diag * 0.0012))
    verts, tris = _sample_mesh_triangles(ocp, shape, deflection=max(0.1, diag * 0.0025))
    verts_np = np.asarray(verts, dtype=float) if verts else np.zeros((0, 3), dtype=float)
    tris_np = np.asarray(tris, dtype=int) if tris else np.zeros((0, 3), dtype=int)

    if len(verts_np) > 0 and len(tris_np) > 0:
        pts2d = np.column_stack((verts_np @ u_np, verts_np @ v_np))
        tri_pts = pts2d[tris_np]
        v0, v1, v2 = tri_pts[:, 0, :], tri_pts[:, 1, :], tri_pts[:, 2, :]
        cross2d = (v1[:, 0] - v0[:, 0]) * (v2[:, 1] - v0[:, 1]) - (v1[:, 1] - v0[:, 1]) * (v2[:, 0] - v0[:, 0])
        front_mask = cross2d > 1e-6
        if np.any(front_mask):
            tri_front = tri_pts[front_mask]
            tris_idx_f = tris_np[front_mask]
            depths = (verts_np[tris_idx_f] @ n_np).mean(axis=1)
            order = np.argsort(depths)
            tri_sorted = tri_front[order]
            p0_3 = verts_np[tris_idx_f[order, 0]]
            p1_3 = verts_np[tris_idx_f[order, 1]]
            p2_3 = verts_np[tris_idx_f[order, 2]]
            normals = np.cross(p1_3 - p0_3, p2_3 - p0_3)
            norms = np.linalg.norm(normals, axis=1, keepdims=True)
            normals = np.divide(normals, np.maximum(norms, 1e-9))
            light_dir = _unit_vec([0.35 * u[i] + 0.55 * v[i] + 0.75 * n[i] for i in range(3)])
            lambert = np.clip(normals @ np.asarray(light_dir), 0.15, 1.0)
            shades = 0.72 + 0.22 * lambert
            colors = np.column_stack((shades * 0.92, shades * 0.95, shades * 0.98, np.full_like(shades, 0.85)))
            ax_iso.add_collection(PolyCollection(tri_sorted, facecolors=colors, edgecolors="none", antialiased=False, zorder=1))

    segs = []
    all_u: list[float] = []
    all_v: list[float] = []
    for poly in polylines:
        arr = np.asarray(poly, dtype=float)
        pu = arr @ u_np
        pv = arr @ v_np
        segs.append(np.column_stack((pu, pv)))
        all_u.extend(pu.tolist())
        all_v.extend(pv.tolist())
    if segs:
        ax_iso.add_collection(LineCollection(segs, colors="#1E293B", linewidths=0.60, alpha=0.90, zorder=2))

    if all_u and all_v:
        umin, umax = min(all_u), max(all_u)
        vmin, vmax = min(all_v), max(all_v)
        span_u = max(1.0, umax - umin)
        span_v = max(1.0, vmax - vmin)
        pad_u = span_u * 0.12
        pad_v = span_v * 0.14
        ax_iso.set_xlim(umin - pad_u, umax + pad_u)
        ax_iso.set_ylim(vmin - pad_v, vmax + pad_v)
        ax_iso.set_aspect("equal", adjustable="box")
        _draw_triad(ax_iso, u, v, umin, vmin, pad_u, pad_v, span_u, span_v)
        ax_iso.set_title(f"等轴测图 (Isometric)  [{span_u:.1f} × {span_v:.1f} mm]", fontsize=10, color="#1E293B", pad=6)

    ax_iso.grid(True, linestyle=":", linewidth=0.5, color="#CBD5E1", alpha=0.65)
    ax_iso.tick_params(labelsize=7.5, colors="#475569")
    ax_iso.set_xlabel("mm", fontsize=8, color="#64748B")

    fig.tight_layout(rect=(0.0, 0.0, 1.0, 0.945))
    overview_path = out_dir / "overview_4view.png"
    fig.savefig(overview_path, dpi=dpi)
    plt.close(fig)

    return {
        "overview_4view": str(overview_path),
    }


def read_step_part(
    file_path: str | Path,
    *,
    preview_dir: str | Path | None = None,
    dxf_out: str | Path | None = None,
    views: Sequence[str] = ("front", "top", "left"),
    include_hidden: bool = False,
    include_smooth: bool = False,
    include_brep: bool = True,
    max_cylinders: int = 400,
) -> dict[str, Any]:
    """一次性只读解析 .step / .stp 文件，返回几何摘要并按需导出 HLR DXF 底图与 4 视图预览图。"""
    shape, load_meta = load_step_shape(file_path)
    summary = collect_step_summary(
        shape,
        source_path=load_meta["source_path"],
        load_meta=load_meta,
        include_brep=include_brep,
        max_cylinders=max_cylinders,
    )
    hlr_cache: dict[str, dict[str, Any]] = {}
    if dxf_out is not None:
        summary["hlr_dxf"] = export_step_hlr_dxf(
            shape,
            dxf_out,
            summary=summary,
            views=views,
            include_hidden=include_hidden,
            include_smooth=include_smooth,
            hlr_cache=hlr_cache,
        )
    if preview_dir is not None:
        summary["preview_images"] = export_step_previews(
            shape,
            preview_dir,
            summary=summary,
            include_hidden=include_hidden,
            include_smooth=include_smooth,
            hlr_cache=hlr_cache,
        )
    return summary


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="只读解析 STEP (.step / .stp) 零件/装配体特征，生成 HLR 消隐分层 DXF 与 4 视图预览图"
    )
    parser.add_argument("path", nargs="?", help="输入 .step 或 .stp 文件路径")
    parser.add_argument("--check-env", action="store_true", help="仅检测 OCP / STEP 解析环境是否就绪")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    parser.add_argument("--out", help="将提取的 JSON 摘要写入指定路径")
    parser.add_argument("--preview-dir", help="导出无头 4 视图预览 PNG 到指定目录")
    parser.add_argument("--dxf-out", help="导出第一角 HLR 消隐分层真尺寸 DXF 到指定路径")
    parser.add_argument("--views", default="front,top,left", help="导出的正交视图列表，逗号分隔 (默认 front,top,left)")
    parser.add_argument("--with-hidden", action="store_true", help="在 HLR 投影与预览中包含隐藏轮廓虚线 (HIDDEN 层)")
    parser.add_argument("--with-smooth", action="store_true", help="在 HLR 投影与预览中包含相切平滑过渡边 (THIN 层)")
    parser.add_argument("--no-brep", action="store_true", help="跳过 B-Rep 圆柱/圆锥/键槽深度遍历")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.check_env:
        env_info = check_step_environment()
        if args.out:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(env_info, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.json:
            print(json.dumps(env_info, ensure_ascii=False, indent=2))
        else:
            print(
                f"can_read_step={env_info['can_read_step']} "
                f"ocp_version={env_info['ocp_version']} "
                f"python_supports_ocp={env_info['python_supports_ocp']}"
            )
            if env_info.get("step_python_env_warning"):
                print(f"warning={env_info['step_python_env_warning']}")
            if env_info.get("discovered_ocp_python"):
                print(f"discovered_ocp_python={env_info['discovered_ocp_python']}")
            if env_info["remediation"]:
                print(env_info["remediation"])
        return 0

    if not args.path:
        parser.error("请提供输入 STEP 文件路径，或使用 --check-env 检测运行环境。")

    view_list = [v.strip() for v in str(args.views).split(",") if v.strip()]
    try:
        result = read_step_part(
            args.path,
            preview_dir=args.preview_dir,
            dxf_out=args.dxf_out,
            views=view_list,
            include_hidden=bool(args.with_hidden),
            include_smooth=bool(args.with_smooth),
            include_brep=not args.no_brep,
        )
    except StepUnavailableError as exc:
        err_payload = exc.to_dict()
        if args.out:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(err_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.json:
            print(json.dumps(err_payload, ensure_ascii=False, indent=2))
        else:
            print(str(exc), file=sys.stderr)
        return 2

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        bb = result["bounding_box_mm"]
        print(f"文件: {result['path']} ({result['step_schema']})")
        print(f"包围盒: {bb['size'][0]} x {bb['size'][1]} x {bb['size'][2]} mm")
        print(f"体积: {result['mass_properties']['volume_mm3']} mm^3")
        det = result.get("detected_features", {})
        print(f"主轴: {det.get('primary_axis')} (回转体={det.get('is_rotational_part')})")
        print(f"合并圆柱: {len(result.get('merged_cylinders', []))} | 孔: {len(det.get('holes', []))} | 键槽: {len(det.get('keyways', []))} | 倒角: {len(det.get('chamfers', []))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
