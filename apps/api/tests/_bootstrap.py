"""Repository path bootstrap.

Makes every package in the monorepo importable. When the project is installed
(pip install -e .) this is a no-op; when it is not, it keeps "pytest" working
straight from a fresh clone.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

PACKAGE_ROOTS = [
    REPO_ROOT / "apps" / "api",
    REPO_ROOT / "packages" / "common",
    REPO_ROOT / "packages" / "config",
    REPO_ROOT / "packages" / "contracts",
    REPO_ROOT / "packages" / "logger",
    REPO_ROOT / "packages" / "db",
    REPO_ROOT / "services" / "data-ingest",
    REPO_ROOT / "services" / "screener",
    REPO_ROOT / "services" / "strategy-engine",
    REPO_ROOT / "services" / "recommendation-engine",
    REPO_ROOT / "services" / "backtest-engine",
    REPO_ROOT / "services" / "paper-trading",
    REPO_ROOT / "services" / "broker-adapter",
    REPO_ROOT / "services" / "risk-engine",
    REPO_ROOT / "services" / "notification-service",
    REPO_ROOT / "services" / "research-pipeline",
]


def bootstrap_repo_paths() -> None:
    """Insert every package root at the front of sys.path."""
    for root in PACKAGE_ROOTS:
        root_str = str(root)
        if root.exists() and root_str not in sys.path:
            sys.path.insert(0, root_str)
