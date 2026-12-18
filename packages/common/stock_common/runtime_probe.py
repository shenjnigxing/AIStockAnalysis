"""Runtime environment probe.

The single most common way to break this application is to start the API
with an interpreter that does not have the dependencies installed.  On
Windows this is almost unavoidable with "uvicorn --reload": the reloader
spawns its worker through multiprocessing, which on Windows uses
sys._base_executable.  For a virtual environment that is the *base*
interpreter, so the worker silently loses the virtual environment's
site-packages and every third-party import fails.

This module reports what the *currently running* process actually is, so the
API can say "you started the wrong Python" instead of "AkShare is not
installed".
"""

from __future__ import annotations

import os
import sys
from importlib.util import find_spec

__all__ = [
    "dependency_available",
    "dependency_hint",
    "interpreter_report",
    "is_virtualenv",
    "proxy_settings",
]


def is_virtualenv() -> bool:
    """True when the running interpreter lives inside a virtual environment."""
    return sys.prefix != getattr(sys, "base_prefix", sys.prefix)


def dependency_available(package: str) -> bool:
    """True when the package can be imported by the running interpreter."""
    try:
        return find_spec(package) is not None
    except (ImportError, ValueError):
        return False


def proxy_settings() -> dict[str, str]:
    """Report the proxy configuration that outbound HTTP will pick up.

    On Windows requests reads the Internet Settings registry key, so a proxy
    can be active even when no *_PROXY environment variable exists.
    """
    result: dict[str, str] = {}
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"):
        value = os.getenv(name) or os.getenv(name.lower())
        if value:
            result[name.lower()] = value
    if not result and os.name == "nt":
        try:
            import winreg  # type: ignore

            key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
                server, _ = winreg.QueryValueEx(key, "ProxyServer")
            if enabled:
                result["system_proxy"] = str(server)
        except OSError:
            pass
    return result


def interpreter_report() -> dict[str, object]:
    """A JSON-safe snapshot of the running interpreter."""
    return {
        "python_executable": sys.executable or "unknown",
        "python_version": sys.version.split()[0],
        "base_executable": getattr(sys, "_base_executable", "") or "",
        "virtualenv": is_virtualenv(),
        "prefix": sys.prefix,
        "base_prefix": getattr(sys, "base_prefix", sys.prefix),
        "dependencies": {
            "akshare": dependency_available("akshare"),
            "fastapi": dependency_available("fastapi"),
            "sqlalchemy": dependency_available("sqlalchemy"),
            "pydantic": dependency_available("pydantic"),
        },
        "proxy": proxy_settings(),
    }


def dependency_hint(package: str) -> str:
    """An actionable explanation for a missing third-party dependency.

    The message names the interpreter that is actually running and calls out
    the Windows uvicorn --reload trap, because that is the real cause in
almost every report.
    """
    executable = sys.executable or "unknown"
    base = getattr(sys, "_base_executable", "") or ""
    parts = [f"当前运行解释器：{executable}（{package} 不可导入）。"]

    if base and os.path.normcase(base) != os.path.normcase(executable):
        parts.append(
            "检测到当前进程由基础解释器 "
            f"{base} 拉起，说明它不在虚拟环境中——这正是 Windows 下 "
            "uvicorn --reload 通过 sys._base_executable 重启子进程造成的。"
        )
    elif not is_virtualenv():
        parts.append("当前进程不在任何虚拟环境中运行。")

    parts.append(
        "请使用仓库自带脚本启动服务："
        "infra/scripts/start_api.ps1（它会自动选择仓库内的虚拟环境并做依赖自检），"
        "或直接执行 apps/api/.venv311/Scripts/python.exe -m uvicorn app.main:app --port 8000（不要加 --reload）。"
    )
    return "".join(parts)
