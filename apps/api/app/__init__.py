"""HTTP application package.

Bootstrapping the repository layout into sys.path keeps the documented
monorepo structure working without an install step. Installing the project
with pip install -e . makes this fallback unnecessary.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _bootstrap_repo_packages() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    module_roots = [
        repo_root / "packages" / "common",
        repo_root / "packages" / "config",
        repo_root / "packages" / "contracts",
        repo_root / "packages" / "logger",
        repo_root / "packages" / "db",
        repo_root / "services" / "data-ingest",
        repo_root / "services" / "screener",
        repo_root / "services" / "strategy-engine",
        repo_root / "services" / "recommendation-engine",
        repo_root / "services" / "backtest-engine",
        repo_root / "services" / "paper-trading",
        repo_root / "services" / "broker-adapter",
        repo_root / "services" / "risk-engine",
        repo_root / "services" / "notification-service",
        repo_root / "services" / "research-pipeline",
    ]
    for root in module_roots:
        root_str = str(root)
        if root.exists() and root_str not in sys.path:
            sys.path.insert(0, root_str)


_bootstrap_repo_packages()
