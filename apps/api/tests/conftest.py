"""Shared test fixtures.

Tests always run against an isolated database file and the deterministic mock
providers, so a test run can never touch real market data or the user's
local database.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _bootstrap import bootstrap_repo_paths  # noqa: E402

bootstrap_repo_paths()

# The test database must be configured before any application import happens,
# because the engine is created when stock_db.session is first imported.
TEST_DB_PATH = Path(__file__).resolve().parents[1] / "test_stock_assistant.db"

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["APP_ENV"] = "test"
os.environ["MARKET_DATA_PROVIDER"] = "mock"
os.environ["BROKER_PROVIDER"] = "mock"
os.environ["LLM_PROVIDER"] = "mock"
os.environ.setdefault("API_TOKEN", "")

import pytest  # noqa: E402

from stock_db.base import Base  # noqa: E402
from stock_db.migrations import init_db  # noqa: E402
from stock_db.session import SessionLocal, engine  # noqa: E402


@pytest.fixture(autouse=True)
def reset_db() -> None:
    """Give every test a clean schema."""
    init_db()
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        for table in reversed(Base.metadata.sorted_tables):
            db.execute(table.delete())
        db.commit()
