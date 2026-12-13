# -*- coding: utf-8 -*-
"""gb-drawing-kit 跨客户端 AI Agent Skill 自动探测、安装与环境体检工具。"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

SKILL_NAME = "gb-drawing-kit"

_CORE_TOP_FILES = (
    "SKILL.md",
    "LICENSE",
    "pyproject.toml",
    "requirements.txt",
    "README.md",
    "README_EN.md",
)
_CORE_DIRS = ("references", "scripts", "examples", "tests")
_IGNORED_REL_FILES: set[Path] = set()
_ALWAYS_INCLUDE_REL_FILES = {
    Path("scripts/install_skill.py"),
    Path("scripts/step_read_part.py"),
}
_IGNORE_NAMES = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "gb_drawing_kit.egg-info",
    ".DS_Store",
}


def _default_source_dir() -> Path:
    return Path(__file__).resolve().parent.parent


def _resolve_home(home: str | Path | None) -> Path:
    return Path(home).expanduser() if home is not None else Path.home()


def _resolve_localappdata(home_path: Path, localappdata: str | Path | None) -> Path:
    if localappdata is not None:
        return Path(localappdata).expanduser()
    env_val = os.environ.get("LOCALAPPDATA")
    if env_val:
        return Path(env_val)
    return home_path / "AppData" / "Local"


def discover_skill_targets(
    *,
    home: str | Path | None = None,
    localappdata: str | Path | None = None,
    platform_name: str | None = None,
    skill_name: str = SKILL_NAME,
) -> dict[str, Any]:
    """探测主流 AI 客户端的真实 Skill 目录及常见误装路径。"""
    home_path = _resolve_home(home)
    local_app = _resolve_localappdata(home_path, localappdata)
    plat = platform_name if platform_name is not None else os.name

    clients: dict[str, dict[str, Any]] = {}

    if plat == "nt":
        doubao_ws = local_app / "Doubao" / "User Data" / "Default" / ".doubao" / "agent_mode" / "workspace"
        doubao_skills_parent = doubao_ws / ".user_skills"
        doubao_installed_client = doubao_ws.exists() or (local_app / "Doubao").exists()
        doubao_target = doubao_skills_parent / skill_name
        misplaced_doubao = home_path / "Doubao" / "skills" / skill_name
        clients["doubao"] = {
            "label": "豆包 (Doubao)",
            "client_detected": doubao_installed_client,
            "target_parent": str(doubao_skills_parent),
            "target_dir": str(doubao_target),
            "skill_installed": (doubao_target / "SKILL.md").is_file(),
            "misplaced_dir": str(misplaced_doubao) if misplaced_doubao.exists() else None,
        }
    else:
        doubao_target = local_app / "Doubao" / "User Data" / "Default" / ".doubao" / "agent_mode" / "workspace" / ".user_skills" / skill_name
        clients["doubao"] = {
            "label": "豆包 (Doubao, 仅 Windows 客户端路径)",
            "client_detected": False,
            "target_parent": str(doubao_target.parent),
            "target_dir": str(doubao_target),
            "skill_installed": False,
            "misplaced_dir": None,
        }

    standard_specs = (
        ("antigravity", "Antigravity", home_path / ".gemini" / "config", home_path / ".gemini" / "config" / "skills"),
        ("claude", "Claude Code", home_path / ".claude", home_path / ".claude" / "skills"),
        ("codex", "Codex", home_path / ".codex", home_path / ".codex" / "skills"),
        ("cursor", "Cursor", home_path / ".cursor", home_path / ".cursor" / "skills"),
    )
    for key, label, root_marker, skills_parent in standard_specs:
        target_dir = skills_parent / skill_name
        clients[key] = {
            "label": label,
            "client_detected": root_marker.exists() or skills_parent.exists(),
            "target_parent": str(skills_parent),
            "target_dir": str(target_dir),
            "skill_installed": (target_dir / "SKILL.md").is_file(),
            "misplaced_dir": None,
        }

    warnings: list[str] = []
    doubao_info = clients.get("doubao", {})
    if doubao_info.get("misplaced_dir"):
        warnings.append(
            f"检测到豆包常见误装路径 {doubao_info['misplaced_dir']}：豆包新对话仅自动扫描 "
            f"{doubao_info['target_parent']}，放到 ~/Doubao/skills 下不会被自动触发。"
        )

    return {
        "skill_name": skill_name,
        "clients": clients,
        "warnings": warnings,
    }


def _collect_tracked_files(source_dir: Path) -> set[Path] | None:
    """若 source_dir 为 Git 仓库且 git 可用，返回已跟踪文件集合以跳过未提交草稿。"""
    if not (source_dir / ".git").exists():
        return None
    try:
        proc = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=str(source_dir),
            capture_output=True,
            timeout=10,
        )
    except Exception:
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    tracked: set[Path] = set()
    for raw in proc.stdout.split(b"\x00"):
        if not raw:
            continue
        rel = raw.decode("utf-8", errors="replace").strip()
        if rel:
            tracked.add(Path(rel))
    return tracked if tracked else None


def _should_skip_rel(rel_path: Path, tracked_files: set[Path] | None) -> bool:
    if rel_path in _IGNORED_REL_FILES:
        return True
    for part in rel_path.parts:
        if part in _IGNORE_NAMES or part.endswith(".egg-info"):
            return True
    if rel_path.suffix.lower() in {".pyc", ".pyo"}:
        return True
    if tracked_files is not None and rel_path not in _ALWAYS_INCLUDE_REL_FILES:
        return rel_path not in tracked_files
    return False


def _validate_source_dir(source_dir: Path) -> None:
    if not (source_dir / "SKILL.md").is_file():
        raise FileNotFoundError(f"源目录缺少 SKILL.md: {source_dir}")
    if not (source_dir / "scripts" / "sw_read_part.py").is_file():
        raise FileNotFoundError(f"源目录缺少 scripts/sw_read_part.py: {source_dir}")


def install_skill_to_target(
    source_dir: str | Path,
    target_parent: str | Path,
    *,
    skill_name: str = SKILL_NAME,
    dry_run: bool = False,
) -> dict[str, Any]:
    """将 gb-drawing-kit 正式文件安全复制到目标客户端的技能目录。"""
    src = Path(source_dir).resolve()
    _validate_source_dir(src)

    parent = Path(target_parent).expanduser()
    dst = (parent / skill_name)
    try:
        dst_resolved = dst.resolve()
    except OSError:
        dst_resolved = dst.absolute()

    if dst_resolved == src:
        return {
            "status": "already_in_place",
            "source_dir": str(src),
            "target_dir": str(dst_resolved),
            "copied_files": 0,
            "verified": True,
        }

    tracked = _collect_tracked_files(src)
    files_to_copy: list[tuple[Path, Path]] = []

    for fname in _CORE_TOP_FILES:
        src_file = src / fname
        if src_file.is_file():
            files_to_copy.append((src_file, dst / fname))

    for dirname in _CORE_DIRS:
        sub = src / dirname
        if not sub.is_dir():
            continue
        for item in sorted(sub.rglob("*")):
            if not item.is_file():
                continue
            rel = item.relative_to(src)
            if _should_skip_rel(rel, tracked):
                continue
            files_to_copy.append((item, dst / rel))

    if dry_run:
        return {
            "status": "dry_run",
            "source_dir": str(src),
            "target_dir": str(dst),
            "copied_files": len(files_to_copy),
            "verified": False,
        }

    dst.mkdir(parents=True, exist_ok=True)
    for src_file, dst_file in files_to_copy:
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, dst_file)

    verified = (dst / "SKILL.md").is_file() and (dst / "scripts" / "sw_read_part.py").is_file()
    if not verified:
        raise RuntimeError(f"安装后校验失败，关键文件缺失: {dst}")

    return {
        "status": "installed",
        "source_dir": str(src),
        "target_dir": str(dst),
        "copied_files": len(files_to_copy),
        "verified": True,
    }


def check_python_environment() -> dict[str, Any]:
    """检测当前 python 解释器的核心依赖与 SolidWorks 直读准备度。"""
    modules = ("ezdxf", "matplotlib", "fitz", "PIL", "numpy", "fontTools")
    dep_status = {m: (importlib.util.find_spec(m) is not None) for m in modules}
    if os.name == "nt":
        dep_status["win32com"] = importlib.util.find_spec("win32com") is not None
        dep_status["pythoncom"] = importlib.util.find_spec("pythoncom") is not None
    pkg_spec = importlib.util.find_spec("gb_drawing_kit")
    pkg_origin = str(Path(pkg_spec.origin).resolve()) if pkg_spec and pkg_spec.origin else None
    return {
        "python_executable": sys.executable,
        "python_version": sys.version.split()[0],
        "gb_drawing_kit_origin": pkg_origin,
        "dependencies": dep_status,
        "all_core_deps_ready": all(dep_status.values()),
    }


def _run_pip_editable_install(package_dir: Path) -> dict[str, Any]:
    cmd = [sys.executable, "-m", "pip", "install", "--no-build-isolation", "-e", str(package_dir)]
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    if proc.returncode != 0:
        # 网络或隔离环境下回退标准 editable 安装
        cmd_fallback = [sys.executable, "-m", "pip", "install", "-e", str(package_dir)]
        proc = subprocess.run(cmd_fallback, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return {
        "command": " ".join(cmd),
        "returncode": proc.returncode,
        "stdout_tail": "\n".join(proc.stdout.splitlines()[-8:]),
        "stderr_tail": "\n".join(proc.stderr.splitlines()[-8:]),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="将 gb-drawing-kit 自动安装/校验到豆包、Antigravity、Claude Code、Codex、Cursor 等客户端 Skill 目录"
    )
    parser.add_argument(
        "--target",
        default="auto",
        choices=("auto", "all", "doubao", "antigravity", "claude", "codex", "cursor"),
        help="安装目标客户端（默认 auto：仅安装到本机已探测存在的客户端）",
    )
    parser.add_argument("--custom-dir", help="额外安装到指定的技能父目录（将在其下生成 gb-drawing-kit/）")
    parser.add_argument("--source-dir", help="显式指定 gb-drawing-kit 源目录，默认取脚本所在仓库根目录")
    parser.add_argument("--check", action="store_true", help="仅检测各客户端 Skill 目录与当前 Python 依赖状态，不写入文件")
    parser.add_argument("--install-deps", action="store_true", help="同时用当前 python -m pip install -e 安装/绑定运行依赖")
    parser.add_argument("--dry-run", action="store_true", help="演练模式：输出将执行的操作但不复制文件")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    source_dir = Path(args.source_dir).resolve() if args.source_dir else _default_source_dir()
    discovery = discover_skill_targets()
    py_env = check_python_environment()

    if args.check:
        payload = {
            "ok": True,
            "mode": "check",
            "source_dir": str(source_dir),
            "discovery": discovery,
            "python_env": py_env,
        }
        if args.json:
            sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        else:
            print(f"Python: {py_env['python_executable']} ({py_env['python_version']})")
            print(f"gb_drawing_kit origin: {py_env['gb_drawing_kit_origin'] or '未安装'}")
            print(f"核心依赖就绪: {py_env['all_core_deps_ready']}")
            for key, info in discovery["clients"].items():
                mark = "已安装" if info["skill_installed"] else ("已检测到客户端(未装Skill)" if info["client_detected"] else "未检测到客户端")
                print(f"  - {info['label']} [{key}]: {mark} -> {info['target_dir']}")
            for warn in discovery["warnings"]:
                print(f"警告: {warn}")
        return 0

    selected_parents: list[tuple[str, str]] = []
    clients = discovery["clients"]
    if args.target == "auto":
        for key, info in clients.items():
            if info["client_detected"] or info["skill_installed"]:
                selected_parents.append((key, info["target_parent"]))
    elif args.target == "all":
        for key, info in clients.items():
            if os.name != "nt" and key == "doubao":
                continue
            selected_parents.append((key, info["target_parent"]))
    else:
        selected_parents.append((args.target, clients[args.target]["target_parent"]))

    if args.custom_dir:
        selected_parents.append(("custom", str(Path(args.custom_dir).expanduser())))

    results: list[dict[str, Any]] = []
    pip_target_dir: Path = source_dir
    for key, parent in selected_parents:
        res = install_skill_to_target(source_dir, parent, dry_run=args.dry_run)
        res["target_key"] = key
        results.append(res)
        if key == "doubao" and res["status"] in {"installed", "already_in_place"}:
            pip_target_dir = Path(res["target_dir"])

    pip_res = None
    if args.install_deps and not args.dry_run:
        pip_res = _run_pip_editable_install(pip_target_dir)
        py_env = check_python_environment()

    payload = {
        "ok": True if (pip_res is None or pip_res["returncode"] == 0) else False,
        "mode": "install",
        "source_dir": str(source_dir),
        "results": results,
        "pip_install": pip_res,
        "python_env": py_env,
        "warnings": discovery["warnings"],
    }

    if args.json:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    else:
        for res in results:
            print(f"[{res['target_key']}] {res['status']}: {res['target_dir']} (files={res['copied_files']}, verified={res['verified']})")
        if pip_res is not None:
            print(f"[pip] exit={pip_res['returncode']}")
        for warn in discovery["warnings"]:
            print(f"提示: {warn}")

    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
