"""Development server launcher with in-process reload.

Why not "uvicorn --reload"?
-----------------------------
On Windows the uvicorn reloader starts its worker through the multiprocessing
spawn context, which uses sys._base_executable.  Inside a virtual environment
that is the *base* interpreter, so the worker loses the virtual environment's
site-packages and every third-party import fails.  The API then reports
"AkShare is not installed" even though it is installed.

This launcher keeps exactly one process: uvicorn serves the application and a
background thread polls the source tree, asking the server to restart in
place.  The interpreter never changes, so the dependencies stay available.

Usage:
    python dev_server.py                     # serve with in-process reload
    API_DEV_RELOAD=0 python dev_server.py   # serve without reload
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import uvicorn

#: Source trees that trigger a restart when they change.
WATCH_RELATIVE_ROOTS = ("app", "../../services", "../../packages")

#: How often the source tree is polled, in seconds.
POLL_SECONDS = 1.0

#: Set by the watcher thread when a change is detected.
changed = threading.Event()


def _watch_roots() -> list[Path]:
    """Resolve the directories that are watched for changes."""
    here = Path(__file__).resolve().parent
    roots: list[Path] = []
    for relative in WATCH_RELATIVE_ROOTS:
        candidate = (here / relative).resolve()
        if candidate.is_dir():
            roots.append(candidate)
    return roots


def _snapshot(roots: list[Path]) -> dict[str, float]:
    """Modification time of every Python file under the watched roots."""
    state: dict[str, float] = {}
    for root in roots:
        for path in root.rglob("*.py"):
            try:
                state[str(path)] = path.stat().st_mtime
            except OSError:
                continue
    return state


def _watch(server: uvicorn.Server, roots: list[Path]) -> None:
    """Ask the running server to exit as soon as a source file changes."""
    previous = _snapshot(roots)
    while not server.should_exit:
        time.sleep(POLL_SECONDS)
        current = _snapshot(roots)
        if current != previous:
            print("[dev-server] source change detected, restarting in place")
            changed.set()
            server.should_exit = True
            return
        previous = current


def main() -> int:
    """Serve the API, restarting in place when the sources change."""
    host = os.getenv("API_HOST", "127.0.0.1")
    port = int(os.getenv("API_PORT", "8000"))
    log_level = os.getenv("LOG_LEVEL", "info").lower()
    reload_enabled = os.getenv("API_DEV_RELOAD", "1").strip().lower() not in {
        "0",
        "false",
        "no",
        "off",
    }
    roots = _watch_roots()

    while True:
        config = uvicorn.Config(
            "app.main:app",
            host=host,
            port=port,
            log_level=log_level,
            reload=False,
            access_log=True,
        )
        server = uvicorn.Server(config)
        if not reload_enabled:
            server.run()
            return 0

        changed.clear()
        watcher = threading.Thread(
            target=_watch, args=(server, roots), daemon=True
        )
        watcher.start()
        server.run()
        if not changed.is_set():
            return 0
        print("[dev-server] reloading application")


if __name__ == "__main__":
    raise SystemExit(main())
