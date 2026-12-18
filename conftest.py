"""Repository-wide pytest bootstrap.

Makes every package in the monorepo importable and points the test run at an
isolated database, so running the tests can never touch real market data or
the user's local database.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent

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


bootstrap_repo_paths()

TEST_DB_PATH = REPO_ROOT / "data" / "test_stock_assistant.db"
os.environ.setdefault("DATABASE_URL", f"sqlite:///{TEST_DB_PATH.as_posix()}")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("MARKET_DATA_PROVIDER", "mock")
os.environ.setdefault("BROKER_PROVIDER", "mock")
os.environ.setdefault("LLM_PROVIDER", "mock")
