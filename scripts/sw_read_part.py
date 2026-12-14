# -*- coding: utf-8 -*-
"""SolidWorks 零件/装配体只读信息提取脚本（供 gb-drawing-kit 跨客户端直读）。

特点：
1. 延迟导入 pywin32/pythoncom，确保跨平台环境可安全导入与测试；
2. 优先复用运行中的 SolidWorks，全部采用纯动态 COM 代理（规避 gencache/gen_py 强类型坑）；
3. 以只读静默模式打开模型，提取基础信息、自定义属性、精确/近似包围盒、质量属性、
   实体与 B-Rep 圆柱/圆锥面、特征树（含草图子特征）全量尺寸、多视角预览图与可选 STEP；
4. 用完仅关闭本脚本新打开的文档，绝不关闭用户原本已打开的文档，绝不修改原模型或写回尺寸。
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Any, Iterable, Sequence

try:
    from ._gb_common import canonical_axis as _canonical_axis, has_module as _has_module
except ImportError:
    from _gb_common import canonical_axis as _canonical_axis, has_module as _has_module

_UNSET = object()

_DEFAULT_FALLBACK_OPTIONS: tuple[str, ...] = (
    "导出或提供 .DXF 底图后走叠加国标标注流程",
    "提供零件关键尺寸/公差/材质文字参数，使用内置参数化模板出图",
    "提供工程图或模型三视图截图 / PDF，走跨平台审图或抄图出图流程",
)


class SolidWorksUnavailableError(RuntimeError):
    """SolidWorks 或 Windows COM 环境不可用时的结构化降级异常。"""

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


def _is_sw_progid_registered() -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg  # type: ignore[import-not-found]

        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "SldWorks.Application"):
            return True
    except OSError:
        return False


def check_environment() -> dict[str, Any]:
    """纯只读检测当前机器是否具备直读 .SLDPRT/.SLDASM 能力（绝不启动或连接 COM）。"""
    is_windows = os.name == "nt"
    pywin32_installed = _has_module("win32com") and _has_module("pythoncom")
    pillow_installed = _has_module("PIL")
    sw_registered = _is_sw_progid_registered() if is_windows else False
    can_read = bool(is_windows and pywin32_installed and sw_registered)

    remediation = ""
    if not is_windows:
        remediation = (
            "当前为非 Windows 系统，无法通过本地 COM 直读 .SLDPRT/.SLDASM；"
            "请改用 .DXF 底图、尺寸参数说明或三视图截图/PDF 走跨平台离线出图与审图。"
        )
    elif not pywin32_installed:
        remediation = "缺少 pywin32 依赖：请先运行 python -m pip install pywin32，然后重试读取 .SLDPRT。"
    elif not sw_registered:
        remediation = (
            "本机注册表未检测到 SolidWorks (SldWorks.Application)；"
            "请改用 .DXF 底图、参数说明或三视图截图出图，严禁切去桌面 GUI 操控。"
        )

    return {
        "ok": True,
        "platform": sys.platform,
        "is_windows": is_windows,
        "pywin32_installed": pywin32_installed,
        "pillow_installed": pillow_installed,
        "solidworks_progid_registered": sw_registered,
        "can_read_sldprt": can_read,
        "remediation": remediation,
        "fallback_options": list(_DEFAULT_FALLBACK_OPTIONS) if not can_read else [],
    }

STANDARD_VIEWS: dict[str, int] = {
    "front": 1,
    "back": 2,
    "left": 3,
    "right": 4,
    "top": 5,
    "bottom": 6,
    "isometric": 7,
    "trimetric": 8,
    "dimetric": 9,
}

_DOC_TYPE_MAP: dict[str, int] = {
    ".sldprt": 1,
    ".sldasm": 2,
    ".slddrw": 3,
}

_DOC_TYPE_LABELS: dict[int, str] = {
    1: "part",
    2: "assembly",
    3: "drawing",
}

_FOLDER_TYPES: set[str] = {
    "FavoriteFolder",
    "HistoryFolder",
    "SelectionSetFolder",
    "SensorFolder",
    "DocsFolder",
    "DetailCabinet",
    "InkMarkupFolder",
    "EnvFolder",
    "SolidBodyFolder",
    "SurfaceBodyFolder",
    "CommentsFolder",
    "EqnFolder",
    "MaterialFolder",
    "RefPlane",
    "OriginProfileFeature",
    "ConfigTableFolder",
    "Tables",
}


def _import_com_dependencies():
    """延迟导入 Windows COM 依赖，避免非 Windows 环境导入模块即失败。"""
    if os.name != "nt":
        raise SolidWorksUnavailableError(
            "UNSUPPORTED_OS",
            f"当前系统 ({sys.platform}) 不支持 SolidWorks Windows COM 直读。",
            remediation="请改用 .DXF 底图、尺寸参数说明或三视图截图/PDF 走跨平台离线出图。",
        )
    try:
        import pythoncom  # type: ignore[import-not-found]
        import win32com.client  # type: ignore[import-not-found]
        import win32com.client.dynamic  # type: ignore[import-not-found]
        from win32com.client import VARIANT  # type: ignore[import-not-found]
    except ImportError as exc:
        raise SolidWorksUnavailableError(
            "MISSING_PYWIN32",
            f"缺少 Windows COM 依赖 pywin32: {exc}",
            remediation="请先运行 python -m pip install pywin32（或 pip install pywin32），然后重试读取 .SLDPRT。",
        ) from exc

    return pythoncom, win32com.client, VARIANT


def _wrap_com_result(value: Any, win32com_client: Any = None) -> Any:
    """将带 _oleobj_ 的子 COM 对象转为纯动态代理，防止 gen_py 污染。"""
    if value is None:
        return None
    if getattr(value, "_oleobj_", None) is None:
        return value
    if win32com_client is None:
        _, win32com_client, _ = _import_com_dependencies()
    cdispatch_cls = getattr(getattr(win32com_client, "dynamic", None), "CDispatch", None)
    if isinstance(cdispatch_cls, type) and isinstance(value, cdispatch_cls):
        return value
    return _to_dynamic_dispatch(value, "SldWorks.Dispatch", win32com_client)


def get_com_member(obj: Any, attr_name: str, *args: Any, default: Any = _UNSET) -> Any:
    """兼容 pywin32 动态代理与强类型代理下属性/方法/伪可调用属性的差异。"""
    try:
        member = getattr(obj, attr_name)
    except AttributeError:
        if default is not _UNSET:
            return default
        raise

    if args:
        return _wrap_com_result(member(*args))
    try:
        res = member() if callable(member) else member
        return _wrap_com_result(res)
    except Exception as exc:
        message = str(exc)
        if "-2147352573" in message or "找不到成员" in message or "Member not found" in message:
            return _wrap_com_result(member)
        if default is not _UNSET:
            return default
        raise


def _to_dynamic_dispatch(
    obj: Any,
    prog_id: str = "SldWorks.Application",
    win32com_client: Any = None,
) -> Any:
    """将 COM 对象转为纯动态 DumbDispatch 代理，绕开 gen_py 强类型 [out] 参数报错。"""
    if obj is None:
        return None
    ole_object = getattr(obj, "_oleobj_", None)
    if ole_object is None:
        return obj
    if win32com_client is None:
        _, win32com_client, _ = _import_com_dependencies()
    try:
        return win32com_client.dynamic.DumbDispatch(ole_object, prog_id)
    except Exception:
        return obj


def _is_solidworks_process_running() -> bool:
    """纯只读检测 Windows 上是否有 sldworks.exe 正在运行（不触发 COM 启动）。"""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        TH32CS_SNAPPROCESS = 0x00000002
        INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260),
            ]

        kernel32 = ctypes.windll.kernel32
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
        kernel32.Process32FirstW.restype = wintypes.BOOL
        kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
        kernel32.Process32NextW.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

        snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if not snap or snap == INVALID_HANDLE_VALUE:
            return False
        try:
            entry = PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                if str(entry.szExeFile).strip().lower() == "sldworks.exe":
                    return True
                ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
            return False
        finally:
            kernel32.CloseHandle(snap)
    except Exception:
        return False


def _safe_float(value: Any) -> float | None:
    try:
        num = float(value)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def _round_list(values: Iterable[Any], factor: float = 1.0, digits: int = 4) -> list[float]:
    out: list[float] = []
    for item in values:
        val = _safe_float(item)
        if val is None:
            return []
        out.append(round(val * factor, digits))
    return out


def _connect_solidworks(
    *,
    start_if_needed: bool = True,
    wait_timeout: float = 30.0,
    pythoncom: Any = None,
    win32com_client: Any = None,
) -> Any:
    """连接运行中的 SolidWorks，必要时以纯动态 Dispatch 附着或启动并等待就绪。"""
    if pythoncom is None or win32com_client is None:
        pythoncom, win32com_client, _ = _import_com_dependencies()

    try:
        pythoncom.CoInitialize()
    except Exception:
        pass

    sw = None
    try:
        sw = win32com_client.GetActiveObject("SldWorks.Application")
    except Exception:
        sw = None

    if sw is None:
        sw_running = _is_solidworks_process_running()
        if not start_if_needed and not sw_running:
            raise SolidWorksUnavailableError(
                "SW_NOT_RUNNING",
                "未检测到正在运行的 SolidWorks 实例，且禁止自动启动 (--no-start / --active)。",
                remediation="请先手动打开 SolidWorks 或去掉 --no-start 参数后重试；如未安装 SolidWorks，请改用 .DXF/参数/截图出图。",
            )
        try:
            # SolidWorks COM 为单实例 LocalServer：即使 GetActiveObject 因双 TypeLib 失败，
            # 只要 sldworks.exe 已运行，dynamic.Dispatch 也会安全附着到现有实例。
            sw = win32com_client.dynamic.Dispatch("SldWorks.Application")
        except Exception as exc:
            msg = str(exc)
            lowered = msg.lower()
            if (
                "invalid class string" in lowered
                or "无效的类字符串" in msg
                or "-2147221005" in msg
                or "-2147221164" in msg
                or "0x800401f3" in lowered
                or "co_e_classstring" in lowered
                or "type_e_elementnotfound" in lowered
                or "0x8002802b" in lowered
            ):
                raise SolidWorksUnavailableError(
                    "SW_NOT_INSTALLED_OR_UNAVAILABLE",
                    f"未检测到可用或已正确注册的 SolidWorks COM 组件: {exc}",
                    remediation="本机未检测到可用 SolidWorks COM 组件，请改用 .DXF 底图、参数说明或三视图截图出图，严禁切去桌面 GUI 操控。",
                ) from exc
            raise
        if start_if_needed and not sw_running:
            try:
                sw.Visible = True
            except Exception:
                pass

    sw = _to_dynamic_dispatch(sw, "SldWorks.Application", win32com_client)

    deadline = time.monotonic() + max(0.5, float(wait_timeout))
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            rev = get_com_member(sw, "RevisionNumber")
            if rev is not None:
                return sw
        except Exception as exc:
            last_err = exc
        time.sleep(0.15)

    raise RuntimeError(f"SolidWorks COM 实例在 {wait_timeout:.1f}s 内未就绪: {last_err}")


def _norm_win_path(path: str | Path) -> str:
    # SolidWorks 文档路径按 Windows 大小写不敏感语义匹配；显式统一分隔符并转小写以兼容 POSIX 单测
    return os.path.normcase(os.path.abspath(str(path))).replace("\\", "/").lower()


def _find_open_document(sw: Any, abs_path: str, win32com_client: Any = None) -> Any:
    """在已打开文档中查找匹配路径（先 GetOpenDocumentByName，再兜底 ActiveDoc / GetDocuments）。"""
    try:
        existing = get_com_member(sw, "GetOpenDocumentByName", abs_path, default=None)
    except Exception:
        existing = None
    if existing is not None:
        return _to_dynamic_dispatch(existing, "SldWorks.ModelDoc2", win32com_client)

    target_norm = _norm_win_path(abs_path)
    candidates: list[Any] = []
    active = get_com_member(sw, "ActiveDoc", default=None)
    if active is not None:
        candidates.append(active)
    try:
        docs = get_com_member(sw, "GetDocuments", default=None) or ()
        if isinstance(docs, (list, tuple)):
            candidates.extend(docs)
    except Exception:
        pass

    for doc in candidates:
        dyn_doc = _to_dynamic_dispatch(doc, "SldWorks.ModelDoc2", win32com_client)
        doc_path = str(get_com_member(dyn_doc, "GetPathName", default="") or "").strip()
        if doc_path and _norm_win_path(doc_path) == target_norm:
            return dyn_doc
    return None


def _get_active_document(sw: Any, *, win32com_client: Any = None) -> Any:
    """获取当前 SolidWorks 中处于活动或已打开的零件/装配体文档。"""
    active = get_com_member(sw, "ActiveDoc", default=None)
    if active is not None:
        dyn_active = _to_dynamic_dispatch(active, "SldWorks.ModelDoc2", win32com_client)
        doc_type_id = get_com_member(dyn_active, "GetType", default=None)
        if doc_type_id in (1, 2):
            return dyn_active

    docs = get_com_member(sw, "GetDocuments", default=None) or ()
    for doc in docs:
        dyn_doc = _to_dynamic_dispatch(doc, "SldWorks.ModelDoc2", win32com_client)
        doc_type_id = get_com_member(dyn_doc, "GetType", default=None)
        if doc_type_id in (1, 2):
            return dyn_doc

    raise SolidWorksUnavailableError(
        "SW_NO_ACTIVE_DOCUMENT",
        "SolidWorks 中未检测到已打开的零件或装配体文档。",
        remediation="请先在 SolidWorks 中打开目标 .SLDPRT/.SLDASM，或改传具体文件路径；也可改用 .DXF 底图或参数出图。",
    )


def _open_document_readonly(
    sw: Any,
    file_path: str | Path,
    *,
    pythoncom: Any = None,
    win32com_client: Any = None,
    VARIANT: Any = None,
) -> tuple[Any, bool]:
    """只读静默打开 SolidWorks 文档；若已打开则直接复用。

    返回 (model, was_already_open)。
    """
    if pythoncom is None or win32com_client is None or VARIANT is None:
        pythoncom, win32com_client, VARIANT = _import_com_dependencies()

    abs_path = os.path.abspath(os.path.expandvars(os.path.expanduser(str(file_path))))
    if not os.path.exists(abs_path):
        raise FileNotFoundError(f"CAD 文件不存在: {abs_path}")

    ext = os.path.splitext(abs_path)[1].lower()
    doc_type = _DOC_TYPE_MAP.get(ext)
    if doc_type is None:
        raise ValueError(f"不支持的 SolidWorks 文件后缀: {ext} (仅支持 .SLDPRT / .SLDASM / .SLDDRW)")

    existing = _find_open_document(sw, abs_path, win32com_client)
    if existing is not None:
        return existing, True

    errors = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    warnings = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    options = 1 | 2  # swOpenDocOptions_Silent | swOpenDocOptions_ReadOnly

    try:
        model = sw.OpenDoc6(abs_path, doc_type, options, "", errors, warnings)
    except TypeError:
        dyn_sw = _to_dynamic_dispatch(sw, "SldWorks.Application", win32com_client)
        model = dyn_sw.OpenDoc6(abs_path, doc_type, options, "", errors, warnings)

    if isinstance(model, (tuple, list)):
        values = list(model)
        model = values[0] if values else None
        if len(values) > 1 and values[1] is not None:
            errors.value = int(values[1])
        if len(values) > 2 and values[2] is not None:
            warnings.value = int(values[2])

    if model is None:
        raise RuntimeError(
            f"OpenDoc6 打开失败: path={abs_path}, errors={errors.value}, warnings={warnings.value}"
        )
    return _to_dynamic_dispatch(model, "SldWorks.ModelDoc2", win32com_client), False


def _read_custom_properties(ext: Any, config_name: str = "") -> dict[str, str]:
    """只读读取文档级或配置级自定义属性。"""
    props: dict[str, str] = {}
    if ext is None:
        return props
    mgr = get_com_member(ext, "CustomPropertyManager", config_name, default=None)
    if mgr is None:
        return props
    names = get_com_member(mgr, "GetNames", default=None) or ()
    for raw_name in names:
        name = str(raw_name or "").strip()
        if not name:
            continue
        val_text = ""
        # 优先使用简单 Get(name)，再兼容 Get4/Get5/Get6 返回值元组
        try:
            direct = get_com_member(mgr, "Get", name, default=None)
            if direct is not None and not isinstance(direct, (tuple, list)):
                val_text = str(direct)
        except Exception:
            val_text = ""

        if not val_text:
            for method_name, argc in (("Get6", 6), ("Get5", 5), ("Get4", 4)):
                try:
                    method = getattr(mgr, method_name)
                except AttributeError:
                    continue
                try:
                    if argc == 6:
                        res = method(name, False, "", "", False, False)
                    elif argc == 5:
                        res = method(name, False, "", "", False)
                    else:
                        res = method(name, False, "", "")
                    if isinstance(res, (tuple, list)):
                        # 通常返回 (status, valOut, resolvedValOut, ...)
                        resolved = res[2] if len(res) > 2 and res[2] else (res[1] if len(res) > 1 else "")
                        if resolved is not None:
                            val_text = str(resolved)
                            break
                except Exception:
                    continue
        props[name] = val_text
    return props


def _format_bbox(coords_mm: Sequence[float], method: str) -> dict[str, Any] | None:
    if len(coords_mm) < 6:
        return None
    mins = [round(float(coords_mm[i]), 4) for i in range(3)]
    maxs = [round(float(coords_mm[i]), 4) for i in range(3, 6)]
    if any(mins[i] > maxs[i] for i in range(3)):
        return None
    size = [round(abs(maxs[i] - mins[i]), 4) for i in range(3)]
    diag = round(math.sqrt(sum(v * v for v in size)), 4)
    return {
        "method": method,
        "units": "mm",
        "min_corner_mm": mins,
        "max_corner_mm": maxs,
        "size_mm": size,
        "diagonal_mm": diag,
    }


def _extract_bounding_boxes(model: Any, doc_type: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """分别计算精确极值包围盒（仅零件）和近似包围盒（mm）。"""
    exact_box: dict[str, Any] | None = None
    approx_box: dict[str, Any] | None = None

    if doc_type == "part":
        try:
            bodies = get_com_member(model, "GetBodies2", 0, False, default=None) or ()
            if bodies:
                bounds_m: list[float] = []
                for sign, reducer in ((-1.0, min), (1.0, max)):
                    for axis in range(3):
                        direction = [sign if idx == axis else 0.0 for idx in range(3)]
                        coords: list[float] = []
                        for body in bodies:
                            res = get_com_member(body, "GetExtremePoint", *direction, 0.0, 0.0, 0.0)
                            if isinstance(res, (tuple, list)) and len(res) >= 4 and res[0]:
                                coord = _safe_float(res[1 + axis])
                                if coord is None:
                                    raise ValueError("GetExtremePoint returned non-finite coordinate")
                                coords.append(coord)
                            else:
                                raise ValueError("GetExtremePoint failed")
                        bounds_m.append(reducer(coords))
                exact_box = _format_bbox([v * 1000.0 for v in bounds_m], "exact")
        except Exception:
            exact_box = None

    try:
        raw_box = (
            get_com_member(model, "GetPartBox", True, default=None)
            if doc_type == "part"
            else get_com_member(model, "GetBox", 0, default=None)
        )
        if raw_box is not None and len(raw_box) >= 6:
            approx_box = _format_bbox([float(v) * 1000.0 for v in raw_box[:6]], "approx")
    except Exception:
        approx_box = None

    return exact_box, approx_box


def _extract_mass_properties(ext: Any) -> dict[str, Any]:
    """只读获取质量属性（绝不修改文档密度设置）。"""
    out: dict[str, Any] = {
        "mass_g": None,
        "volume_mm3": None,
        "surface_area_mm2": None,
        "center_of_mass_mm": None,
    }
    if ext is None:
        return out
    mp = get_com_member(ext, "CreateMassProperty", default=None)
    if mp is None:
        return out

    mass_kg = _safe_float(get_com_member(mp, "Mass", default=None))
    vol_m3 = _safe_float(get_com_member(mp, "Volume", default=None))
    area_m2 = _safe_float(get_com_member(mp, "SurfaceArea", default=None))
    com = get_com_member(mp, "CenterOfMass", default=None)

    if mass_kg is not None:
        out["mass_g"] = round(mass_kg * 1000.0, 4)
    if vol_m3 is not None:
        out["volume_mm3"] = round(vol_m3 * 1e9, 4)
    if area_m2 is not None:
        out["surface_area_mm2"] = round(area_m2 * 1e6, 4)
    if com is not None and len(com) >= 3:
        out["center_of_mass_mm"] = _round_list(list(com)[:3], factor=1000.0, digits=4)
    return out


def _extract_bodies_and_brep(
    model: Any,
    *,
    include_brep: bool = True,
    max_cylinders: int = 200,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """提取实体列表以及圆柱面/圆锥面几何摘要。"""
    bodies_info: list[dict[str, Any]] = []
    cylinders: list[dict[str, Any]] = []
    cones: list[dict[str, Any]] = []
    seen_cyl_keys: set[tuple[Any, ...]] = set()
    seen_cone_keys: set[tuple[Any, ...]] = set()

    raw_bodies = get_com_member(model, "GetBodies2", 0, False, default=None) or ()
    for idx, body in enumerate(raw_bodies):
        bname = str(get_com_member(body, "Name", default="") or f"Body{idx + 1}")
        bbox_mm: list[float] = []
        size_mm: list[float] = []
        raw_box = get_com_member(body, "GetBodyBox", default=None)
        if raw_box is not None and len(raw_box) >= 6:
            bbox_mm = _round_list(list(raw_box)[:6], factor=1000.0, digits=4)
            if len(bbox_mm) == 6:
                size_mm = [round(abs(bbox_mm[i + 3] - bbox_mm[i]), 4) for i in range(3)]
        bodies_info.append({"name": bname, "bbox_mm": bbox_mm, "size_mm": size_mm})

        if not include_brep:
            continue

        faces = get_com_member(body, "GetFaces", default=None) or ()
        for face in faces:
            surf = get_com_member(face, "GetSurface", default=None)
            if surf is None:
                continue

            is_cyl = bool(get_com_member(surf, "IsCylinder", default=False))
            is_cone = bool(get_com_member(surf, "IsCone", default=False))
            if not is_cyl and not is_cone:
                continue

            face_box_raw = get_com_member(face, "GetBox", default=None)
            face_box_mm = (
                _round_list(list(face_box_raw)[:6], factor=1000.0, digits=3)
                if face_box_raw is not None and len(face_box_raw) >= 6
                else []
            )
            area_m2 = _safe_float(get_com_member(face, "GetArea", default=None))
            area_mm2 = round(area_m2 * 1e6, 3) if area_m2 is not None else None
            sense_raw = get_com_member(face, "FaceInSurfaceSense", default=None)
            sense = bool(sense_raw) if sense_raw is not None else None

            if is_cyl and len(cylinders) < max_cylinders:
                params = get_com_member(surf, "CylinderParams", default=None)
                if params is not None and len(params) >= 7:
                    radius_m = abs(float(params[6]))
                    diameter_mm = round(2.0 * radius_m * 1000.0, 4)
                    radius_mm = round(radius_m * 1000.0, 4)
                    origin_mm = _round_list(list(params)[:3], factor=1000.0, digits=3)
                    axis = _canonical_axis([float(params[3]), float(params[4]), float(params[5])])
                    dedup_key = (
                        diameter_mm,
                        tuple(round(v, 4) for v in axis),
                        tuple(round(v, 2) for v in origin_mm),
                        tuple(round(v, 2) for v in face_box_mm),
                    )
                    if dedup_key not in seen_cyl_keys:
                        seen_cyl_keys.add(dedup_key)
                        cylinders.append({
                            "body": bname,
                            "diameter_mm": diameter_mm,
                            "radius_mm": radius_mm,
                            "axis": axis,
                            "origin_mm": origin_mm,
                            "face_box_mm": face_box_mm,
                            "area_mm2": area_mm2,
                            "sense": sense,
                        })
            elif is_cone and len(cones) < max_cylinders:
                params = get_com_member(surf, "ConeParams", default=None)
                if params is not None and len(params) >= 7:
                    half_angle_deg = round(math.degrees(abs(float(params[6]))), 4)
                    origin_mm = _round_list(list(params)[:3], factor=1000.0, digits=3)
                    axis = _canonical_axis([float(params[3]), float(params[4]), float(params[5])])
                    dedup_key = (
                        half_angle_deg,
                        tuple(round(v, 4) for v in axis),
                        tuple(round(v, 2) for v in origin_mm),
                    )
                    if dedup_key not in seen_cone_keys:
                        seen_cone_keys.add(dedup_key)
                        cones.append({
                            "body": bname,
                            "half_angle_deg": half_angle_deg,
                            "axis": axis,
                            "origin_mm": origin_mm,
                            "face_box_mm": face_box_mm,
                            "area_mm2": area_mm2,
                            "sense": sense,
                        })

    cylinders.sort(key=lambda item: item["diameter_mm"], reverse=True)
    return bodies_info, cylinders, cones


def _next_feature(feat: Any) -> Any:
    nxt = get_com_member(feat, "GetNextFeature", default=_UNSET)
    if nxt is _UNSET:
        nxt = get_com_member(feat, "NextFeature", default=None)
    return nxt


def _iter_features_with_subfeatures(model: Any):
    """遍历特征树及子特征（含草图），基于特征 ID/名称类型去重。"""
    seen_keys: set[tuple[Any, ...]] = set()

    def walk(feat: Any, parent_name: str | None) -> Any:
        while feat is not None:
            fname = str(get_com_member(feat, "Name", default="") or "")
            ftype = str(get_com_member(feat, "GetTypeName2", default="") or "")
            fid = get_com_member(feat, "GetID", default=None)
            key = ("id", fid) if fid not in (None, 0) else ("nt", fname, ftype, parent_name)
            if key not in seen_keys:
                seen_keys.add(key)
                yield feat, fname, ftype, parent_name
                sub = get_com_member(feat, "GetFirstSubFeature", default=None)
                if sub is not None:
                    yield from walk(sub, fname)
            feat = (
                get_com_member(feat, "GetNextSubFeature", default=None)
                if parent_name is not None
                else _next_feature(feat)
            )

    first = get_com_member(model, "FirstFeature", default=None)
    yield from walk(first, None)


def _read_feature_suppressed(feat: Any) -> bool | None:
    try:
        res = get_com_member(feat, "IsSuppressed2", 1, None, default=_UNSET)
        if res is not _UNSET and res is not None:
            if isinstance(res, (tuple, list)):
                return bool(res[0])
            return bool(res)
    except Exception:
        pass
    val = get_com_member(feat, "IsSuppressed", default=None)
    return bool(val) if val is not None else None


def _extract_dimensions_and_features(
    model: Any,
    *,
    max_dimensions: int = 500,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool]:
    """提取非文件夹特征及全量显示尺寸（mm / deg）。"""
    features: list[dict[str, Any]] = []
    dimensions: list[dict[str, Any]] = []
    seen_dims: set[str] = set()
    truncated = False

    for feat, fname, ftype, parent_name in _iter_features_with_subfeatures(model):
        if ftype in _FOLDER_TYPES:
            continue
        features.append({
            "name": fname,
            "type": ftype,
            "parent": parent_name,
            "suppressed": _read_feature_suppressed(feat),
        })

        disp_dim = get_com_member(feat, "GetFirstDisplayDimension", default=None)
        while disp_dim is not None:
            if len(dimensions) >= max_dimensions:
                truncated = True
                break

            sel_name = str(get_com_member(disp_dim, "GetNameForSelection", default="") or "")
            dim = get_com_member(disp_dim, "GetDimension2", 0, default=None)
            if dim is None and sel_name:
                dim = get_com_member(model, "Parameter", sel_name, default=None)

            dim_full_name = sel_name
            if not dim_full_name and dim is not None:
                dim_full_name = str(get_com_member(dim, "FullName", default="") or "")
            if not dim_full_name:
                dim_full_name = f"{fname}_dim_{len(dimensions) + 1}"

            if dim_full_name not in seen_dims and dim is not None:
                sys_val = _safe_float(get_com_member(dim, "SystemValue", default=None))
                if sys_val is not None:
                    dim_type = get_com_member(dim, "GetType", default=None)
                    is_angle = dim_type == 1
                    scale = 180.0 / math.pi if is_angle else 1000.0
                    unit = "deg" if is_angle else "mm"
                    value = round(sys_val * scale, 4)

                    prefix = str(get_com_member(disp_dim, "GetText", 1, default="") or "").strip()
                    suffix = str(get_com_member(disp_dim, "GetText", 2, default="") or "").strip()

                    tol_info = None
                    tol_type = get_com_member(dim, "GetToleranceType", default=None)
                    tol_vals = get_com_member(dim, "GetToleranceValues", default=None)
                    if tol_vals is not None and len(tol_vals) >= 2:
                        tmin = _safe_float(tol_vals[0])
                        tmax = _safe_float(tol_vals[1])
                        if (tmin is not None and abs(tmin) > 1e-12) or (tmax is not None and abs(tmax) > 1e-12):
                            tol_info = {
                                "type": tol_type,
                                "min": round((tmin or 0.0) * scale, 4),
                                "max": round((tmax or 0.0) * scale, 4),
                            }

                    seen_dims.add(dim_full_name)
                    entry: dict[str, Any] = {
                        "name": dim_full_name,
                        "value": value,
                        "unit": unit,
                        "feature": fname,
                        "feature_type": ftype,
                    }
                    if prefix:
                        entry["prefix"] = prefix
                    if suffix:
                        entry["suffix"] = suffix
                    if tol_info is not None:
                        entry["tolerance"] = tol_info
                    dimensions.append(entry)

            disp_dim = get_com_member(feat, "GetNextDisplayDimension", disp_dim, default=None)

        if truncated:
            break

    return features, dimensions, truncated


def _analyze_feature_alerts(
    cylinders: Sequence[dict[str, Any]],
    cones: Sequence[dict[str, Any]],
    features: Sequence[dict[str, Any]],
    bounding_box_mm: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """识别易被简化的窄退刀/卡簧槽及螺旋/扫描/键槽特征，输出强制 HLR 路由提醒。"""
    # 1. 按归一化轴向统计最大圆柱直径，用于识别窄小直径凹槽
    max_dia_by_axis: dict[tuple[float, float, float], float] = {}
    global_max_dia = 0.0
    for cyl in cylinders:
        dia = float(cyl.get("diameter_mm") or 0.0)
        global_max_dia = max(global_max_dia, dia)
        axis = cyl.get("axis") or [0.0, 0.0, 0.0]
        if len(axis) == 3:
            akey = (round(float(axis[0]), 2), round(float(axis[1]), 2), round(float(axis[2]), 2))
            max_dia_by_axis[akey] = max(max_dia_by_axis.get(akey, 0.0), dia)

    narrow_grooves: list[dict[str, Any]] = []
    seen_grooves: set[tuple[Any, ...]] = set()
    for cyl in cylinders:
        fbox = cyl.get("face_box_mm") or []
        axis = cyl.get("axis") or []
        dia = float(cyl.get("diameter_mm") or 0.0)
        if len(fbox) != 6 or len(axis) != 3 or dia <= 0.0:
            continue
        akey = (round(float(axis[0]), 2), round(float(axis[1]), 2), round(float(axis[2]), 2))
        ref_max = max_dia_by_axis.get(akey, global_max_dia)
        axial_len = round(
            sum(abs(float(axis[i])) * abs(float(fbox[i + 3]) - float(fbox[i])) for i in range(3)),
            4,
        )
        if 0.2 <= axial_len <= 6.0 and dia < ref_max - 0.5:
            gkey = (round(dia, 2), round(axial_len, 2), akey)
            if gkey in seen_grooves:
                continue
            seen_grooves.add(gkey)
            narrow_grooves.append({
                "body": cyl.get("body"),
                "diameter_mm": dia,
                "axial_length_mm": axial_len,
                "axis": list(axis),
                "face_box_mm": list(fbox),
                "note": "窄圆柱槽（疑似退刀槽/卡簧槽/越程槽），阶梯段合并时切勿忽略，建议配局部放大图",
            })

    # 2. 扫描未压缩特征中的强螺旋/自由曲面/键槽等复杂特征（普通螺纹按国标简化画法，齿轮/花键已有专用参数模板，不强推 STEP）
    helical_kw = ("helix", "spiral", "worm", "螺旋", "蜗杆")
    loft_kw = ("loft", "boundary", "surface", "freeform", "放样", "边界曲面")
    keyway_kw = ("keyway", "slot", "键槽", "腰槽", "槽口")

    complex_features: list[dict[str, Any]] = []
    has_helical = False
    has_loft = False
    has_keyway = False
    for feat in features:
        if feat.get("suppressed") is True:
            continue
        fname = str(feat.get("name") or "")
        ftype = str(feat.get("type") or "")
        combined = f"{fname} {ftype}".lower()

        cat = None
        if any(k in combined for k in helical_kw):
            cat = "helical_or_worm"
            has_helical = True
        elif any(k in combined for k in loft_kw):
            cat = "loft_or_freeform"
            has_loft = True
        elif any(k in combined for k in keyway_kw) or (
            "cut" in ftype.lower() and "花键" not in fname and ("键" in fname or "槽" in fname or "key" in fname.lower())
        ):
            cat = "keyway_or_slot_cut"
            has_keyway = True

        if cat is not None:
            complex_features.append({
                "name": fname,
                "type": ftype,
                "category": cat,
                "parent": feat.get("parent"),
            })

    optional_hlr = bool(has_helical or has_loft)
    warnings: list[str] = []
    if has_helical:
        warnings.append(
            "检测到强螺旋/蜗杆特征：请结合尺寸、预览图与 gb_tables 参数表或梯形齿槽参数精细绘制，"
            "切勿退化为光圆柱矩形块；若环境已具备 Python 3.10~3.12 OCP，也可选配 --export-step 接力 step_read_part.py 生成 HLR 真实齿廓底图（或从 SW 导出 DXF 叠标）。"
        )
    if has_loft:
        warnings.append(
            "检测到放样/自由曲面特征：可结合多视角预览图与参数精细绘制；"
            "若环境已具备 Python 3.10~3.12 OCP，也可选配 --export-step 接力 step_read_part.py 生成 HLR 投影底图（或从 SW 导出 DXF 叠标）。"
        )
    if has_keyway:
        warnings.append("检测到平键槽/槽口特征：主视图须呈现真实键槽投影并标注轴向长度与定位，移出断面须在主视图配对剖切符号。")
    if narrow_grooves:
        desc = ", ".join(f"Φ{g['diameter_mm']:g}×{g['axial_length_mm']:g}mm" for g in narrow_grooves[:4])
        warnings.append(f"检测到 {len(narrow_grooves)} 处窄圆柱槽（{desc}）：阶梯合并时切勿过滤丢失，建议配置局部放大图。")

    return {
        "optional_hlr_recommended": optional_hlr,
        "requires_hlr_underlay": False,
        "recommended_pipeline": (
            "sw_parametric_direct_or_optional_hlr" if optional_hlr else "sw_parametric_direct"
        ),
        "hlr_optional_fallback": "默认直接基于 SW 提取尺寸、B-Rep 与预览图离线出图；仅在需精确复杂轮廓底图时可选导出 STEP（需 OCP）或 DXF。",
        "narrow_grooves": narrow_grooves,
        "complex_features": complex_features,
        "warnings": warnings,
    }


def collect_part_summary(
    model: Any,
    *,
    sw: Any = None,
    max_dimensions: int = 500,
    max_cylinders: int = 200,
    include_brep: bool = True,
) -> dict[str, Any]:
    """从已打开的 IModelDoc2 提取完整只读工程图出图所需信息。"""
    doc_type_id = get_com_member(model, "GetType", default=1)
    doc_type = _DOC_TYPE_LABELS.get(int(doc_type_id) if doc_type_id is not None else 1, "part")
    path = str(get_com_member(model, "GetPathName", default="") or "")
    title = str(get_com_member(model, "GetTitle", default="") or "")
    material = get_com_member(model, "MaterialIdName", default=None)

    sw_revision = None
    if sw is not None:
        sw_revision = get_com_member(sw, "RevisionNumber", default=None)

    raw_configs = get_com_member(model, "GetConfigurationNames", default=None) or ()
    configurations = [str(c) for c in raw_configs]
    active_config = ""
    cfg_mgr = get_com_member(model, "ConfigurationManager", default=None)
    if cfg_mgr is not None:
        active_cfg_obj = get_com_member(cfg_mgr, "ActiveConfiguration", default=None)
        if active_cfg_obj is not None:
            active_config = str(get_com_member(active_cfg_obj, "Name", default="") or "")

    ext = get_com_member(model, "Extension", default=None)
    custom_props = _read_custom_properties(ext, "")
    if active_config:
        cfg_props = _read_custom_properties(ext, active_config)
        for k, v in cfg_props.items():
            custom_props.setdefault(k, v)

    exact_bbox, approx_bbox = _extract_bounding_boxes(model, doc_type)
    primary_bbox = exact_bbox or approx_bbox
    mass_props = _extract_mass_properties(ext)
    bodies, cylinders, cones = _extract_bodies_and_brep(
        model, include_brep=include_brep, max_cylinders=max_cylinders
    )
    features, dimensions, dims_truncated = _extract_dimensions_and_features(
        model, max_dimensions=max_dimensions
    )
    feature_alerts = _analyze_feature_alerts(
        cylinders, cones, features, bounding_box_mm=primary_bbox
    )

    summary: dict[str, Any] = {
        "path": path,
        "title": title,
        "doc_type": doc_type,
        "sw_revision": sw_revision,
        "material": str(material) if material else None,
        "configurations": configurations,
        "active_configuration": active_config or None,
        "custom_properties": custom_props,
        "bounding_box_mm": primary_bbox,
        "approx_bounding_box_mm": approx_bbox,
        "mass_properties": mass_props,
        "bodies": bodies,
        "cylinders": cylinders,
        "cones": cones,
        "features": features,
        "dimensions": dimensions,
        "dimensions_truncated": dims_truncated,
        "feature_alerts": feature_alerts,
        "summary_counts": {
            "bodies": len(bodies),
            "cylinders": len(cylinders),
            "cones": len(cones),
            "features": len(features),
            "dimensions": len(dimensions),
            "narrow_grooves": len(feature_alerts["narrow_grooves"]),
            "complex_features": len(feature_alerts["complex_features"]),
        },
    }
    return summary


def _activate_document_for_capture(sw: Any, model: Any) -> None:
    if sw is None or model is None:
        return
    title = str(get_com_member(model, "GetTitle", default="") or "")
    if not title:
        return
    try:
        pythoncom, win32com_client, VARIANT = _import_com_dependencies()
        errors = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
        try:
            sw.ActivateDoc3(title, False, 0, errors)
        except TypeError:
            dyn_sw = _to_dynamic_dispatch(sw, "SldWorks.Application", win32com_client)
            dyn_sw.ActivateDoc3(title, False, 0, errors)
    except Exception:
        pass


def export_preview_views(
    model: Any,
    preview_dir: str | Path,
    *,
    views: Sequence[str] = ("front", "top", "right", "isometric"),
    width: int = 1280,
    height: int = 900,
    sw: Any = None,
    restore_view: bool = True,
) -> list[dict[str, str]]:
    """导出多视角 PNG/BMP 预览图（供视觉辅助理解零件构型，结束后安全复原原始视口）。"""
    out_dir = Path(preview_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    _activate_document_for_capture(sw, model)

    active_view = None
    saved_view_state: tuple[Any, Any, Any] | None = None
    if restore_view:
        try:
            active_view = get_com_member(model, "ActiveView", default=None)
            if active_view is not None:
                ori = get_com_member(active_view, "Orientation3", default=None)
                trans = get_com_member(active_view, "Translation3", default=None)
                scale2 = get_com_member(active_view, "Scale2", default=None)
                if ori is not None or trans is not None or scale2 is not None:
                    saved_view_state = (ori, trans, scale2)
        except Exception:
            active_view = None
            saved_view_state = None

    try:
        from PIL import Image  # type: ignore[import-not-found]
    except ImportError:
        Image = None

    exported: list[dict[str, str]] = []
    try:
        for raw_view in views:
            view_key = str(raw_view).strip().lower()
            if not view_key:
                continue
            view_id = STANDARD_VIEWS.get(view_key)
            if view_id is not None:
                model.ShowNamedView2("", view_id)
            else:
                model.ShowNamedView2(str(raw_view), -1)

            get_com_member(model, "ViewZoomtofit2", default=None)
            get_com_member(model, "GraphicsRedraw2", default=None)
            get_com_member(model, "ClearSelection2", True, default=None)

            bmp_path = out_dir / f"preview_{view_key}.bmp"
            ok = bool(model.SaveBMP(str(bmp_path), int(width), int(height)))
            if not ok or not bmp_path.is_file():
                raise RuntimeError(f"SaveBMP 导出预览图失败: view={view_key}, path={bmp_path}")

            final_path = bmp_path
            if Image is not None:
                png_path = out_dir / f"preview_{view_key}.png"
                with Image.open(bmp_path) as img:
                    img.save(png_path, format="PNG")
                try:
                    bmp_path.unlink()
                except OSError:
                    pass
                final_path = png_path

            exported.append({"view": view_key, "path": str(final_path)})
        return exported
    finally:
        if restore_view and active_view is not None and saved_view_state is not None:
            ori, trans, scale2 = saved_view_state
            try:
                if ori is not None:
                    active_view.Orientation3 = ori
                if trans is not None:
                    active_view.Translation3 = trans
                if scale2 is not None:
                    active_view.Scale2 = scale2
                get_com_member(model, "GraphicsRedraw2", default=None)
            except Exception:
                pass


def export_step_readonly(model: Any, step_path: str | Path) -> str:
    """将当前只读模型无损另存为 STEP 中性格式。"""
    pythoncom, win32com_client, VARIANT = _import_com_dependencies()
    abs_step = os.path.abspath(os.path.expandvars(os.path.expanduser(str(step_path))))
    Path(abs_step).parent.mkdir(parents=True, exist_ok=True)

    get_com_member(model, "ClearSelection2", True, default=None)
    ext = get_com_member(model, "Extension")
    empty_dispatch = VARIANT(pythoncom.VT_DISPATCH, None)
    errors = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    warnings = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)

    try:
        ok = ext.SaveAs(abs_step, 0, 1, empty_dispatch, errors, warnings)
    except TypeError:
        dyn_ext = _to_dynamic_dispatch(ext, "SldWorks.ModelDocExtension", win32com_client)
        ok = dyn_ext.SaveAs(abs_step, 0, 1, empty_dispatch, errors, warnings)

    if not ok or not os.path.isfile(abs_step):
        raise RuntimeError(
            f"STEP 导出失败: path={abs_step}, errors={errors.value}, warnings={warnings.value}"
        )
    return abs_step


def read_solidworks_part(
    part_path: str | Path,
    *,
    preview_dir: str | Path | None = None,
    views: Sequence[str] = ("front", "top", "right", "isometric"),
    export_step: str | Path | None = None,
    close_if_opened: bool = True,
    start_solidworks: bool = True,
    max_dimensions: int = 500,
    include_brep: bool = True,
) -> dict[str, Any]:
    """只读连接 SolidWorks 并提取 .SLDPRT/.SLDASM 完整尺寸、特征与可选预览图。"""
    pythoncom, win32com_client, VARIANT = _import_com_dependencies()
    sw = _connect_solidworks(
        start_if_needed=start_solidworks,
        pythoncom=pythoncom,
        win32com_client=win32com_client,
    )
    model, was_open = _open_document_readonly(
        sw,
        part_path,
        pythoncom=pythoncom,
        win32com_client=win32com_client,
        VARIANT=VARIANT,
    )
    doc_title = str(get_com_member(model, "GetTitle", default="") or "")
    try:
        summary = collect_part_summary(
            model,
            sw=sw,
            max_dimensions=max_dimensions,
            include_brep=include_brep,
        )
        summary["was_already_open"] = was_open
        if preview_dir is not None:
            summary["previews"] = export_preview_views(
                model, preview_dir, views=views, sw=sw
            )
        if export_step is not None:
            summary["step_path"] = export_step_readonly(model, export_step)
        return summary
    finally:
        if close_if_opened and not was_open and doc_title:
            try:
                sw.CloseDoc(doc_title)
            except Exception as exc:
                print(f"[sw_read_part] CloseDoc warning: {exc}", file=sys.stderr)


def read_active_solidworks_part(
    *,
    preview_dir: str | Path | None = None,
    views: Sequence[str] = ("front", "top", "right", "isometric"),
    export_step: str | Path | None = None,
    max_dimensions: int = 500,
    include_brep: bool = True,
) -> dict[str, Any]:
    """只读连接运行中的 SolidWorks，直接提取当前活动零件/装配体（不自动启动、不关闭文档）。"""
    pythoncom, win32com_client, _ = _import_com_dependencies()
    sw = _connect_solidworks(
        start_if_needed=False,
        pythoncom=pythoncom,
        win32com_client=win32com_client,
    )
    model = _get_active_document(sw, win32com_client=win32com_client)
    summary = collect_part_summary(
        model,
        sw=sw,
        max_dimensions=max_dimensions,
        include_brep=include_brep,
    )
    summary["was_already_open"] = True
    if preview_dir is not None:
        summary["previews"] = export_preview_views(
            model, preview_dir, views=views, sw=sw
        )
    if export_step is not None:
        summary["step_path"] = export_step_readonly(model, export_step)
    return summary


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="只读提取 SolidWorks .SLDPRT/.SLDASM 尺寸、特征、包围盒与多视角预览图"
    )
    parser.add_argument(
        "part_path",
        nargs="?",
        help="SolidWorks 零件或装配体路径 (.SLDPRT / .SLDASM)",
    )
    parser.add_argument(
        "--check-env",
        action="store_true",
        help="仅检测本机是否具备直读 SolidWorks 的环境条件（不启动 SolidWorks）",
    )
    parser.add_argument(
        "--active",
        action="store_true",
        help="直接读取当前运行中的 SolidWorks 已打开的活动零件/装配体，无需提供文件路径",
    )
    parser.add_argument("--json", action="store_true", help="向 stdout 输出紧凑 JSON")
    parser.add_argument("--out", help="将 JSON 结果同时保存至指定文件路径")
    parser.add_argument("--preview-dir", help="导出多视角预览图到指定目录")
    parser.add_argument(
        "--views",
        default="front,top,right,isometric",
        help="逗号分隔的标准视图列表，默认 front,top,right,isometric",
    )
    parser.add_argument("--export-step", help="可选：同时导出 STEP 文件路径")
    parser.add_argument("--keep-open", action="store_true", help="提取完成后保持文档打开")
    parser.add_argument("--no-start", action="store_true", help="SolidWorks 未运行时不自动启动")
    parser.add_argument("--no-brep", action="store_true", help="跳过 B-Rep 圆柱/圆锥面扫描")
    parser.add_argument("--max-dimensions", type=int, default=500, help="最多提取尺寸数量")
    return parser


def _write_json_output(result: dict[str, Any], out: str | None, as_json: bool) -> None:
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if out:
        out_path = Path(out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload, encoding="utf-8")
        print(f"[sw_read_part] JSON saved to {out_path}", file=sys.stderr)
    if as_json:
        sys.stdout.write(payload + "\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    if args.check_env:
        env_info = check_environment()
        _write_json_output(env_info, args.out, args.json)
        if not args.json:
            print(
                f"Platform: {env_info['platform']} | pywin32: {env_info['pywin32_installed']} | "
                f"SW registered: {env_info['solidworks_progid_registered']} | "
                f"can_read_sldprt: {env_info['can_read_sldprt']}"
            )
            if env_info["remediation"]:
                print(f"提示: {env_info['remediation']}")
        return 0

    if not args.active and not args.part_path:
        parser.error("需要提供 part_path、--active 或 --check-env")

    views = tuple(v.strip() for v in str(args.views).split(",") if v.strip())

    try:
        if args.active:
            result = read_active_solidworks_part(
                preview_dir=args.preview_dir,
                views=views or ("front", "top", "right", "isometric"),
                export_step=args.export_step,
                max_dimensions=max(1, int(args.max_dimensions)),
                include_brep=not args.no_brep,
            )
        else:
            result = read_solidworks_part(
                args.part_path,
                preview_dir=args.preview_dir,
                views=views or ("front", "top", "right", "isometric"),
                export_step=args.export_step,
                close_if_opened=not args.keep_open,
                start_solidworks=not args.no_start,
                max_dimensions=max(1, int(args.max_dimensions)),
                include_brep=not args.no_brep,
            )
    except SolidWorksUnavailableError as exc:
        err_payload = exc.to_dict()
        _write_json_output(err_payload, args.out, args.json)
        if args.json:
            print(f"[sw_read_part] {exc.code}: {exc.remediation}", file=sys.stderr)
        else:
            print(f"[{exc.code}] {exc.message}", file=sys.stderr)
            print(f"建议: {exc.remediation}", file=sys.stderr)
            for opt in exc.fallback_options:
                print(f"  - {opt}", file=sys.stderr)
        return 2

    _write_json_output(result, args.out, args.json)
    if not args.json:
        bbox = result.get("bounding_box_mm") or {}
        counts = result.get("summary_counts") or {}
        print(
            f"Title: {result.get('title')} | Type: {result.get('doc_type')} | "
            f"Size(mm): {bbox.get('size_mm')} | "
            f"Dims: {counts.get('dimensions')} | Cylinders: {counts.get('cylinders')}"
        )
        for dim in result.get("dimensions", [])[:30]:
            print(f"  - {dim['name']} = {dim['value']} {dim['unit']} ({dim['feature']})")
        alerts = result.get("feature_alerts") or {}
        for w in alerts.get("warnings", []):
            print(f"  [!] {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
