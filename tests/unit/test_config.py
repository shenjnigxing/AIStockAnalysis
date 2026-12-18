"""Unit tests for the configuration layer."""

from __future__ import annotations

import os
from pathlib import Path

from stock_config.settings import Settings, get_settings, sqlite_url_for


def test_default_database_is_inside_the_repository() -> None:
    settings = get_settings()
    assert settings.database_url.startswith("sqlite:///")
    assert "StockSystem" not in settings.database_url


def test_settings_have_no_machine_specific_defaults() -> None:
    settings = get_settings()
    blob = f"{settings.database_url}{settings.repo_root}"
    assert "D:/Users" not in blob
    assert "C:/Users" not in blob


def test_sqlite_url_for_handles_absolute_paths(tmp_path: Path) -> None:
    url = sqlite_url_for(tmp_path / "stock.db")
    assert url.startswith("sqlite:///")
    assert url.endswith("stock.db")
    # A POSIX absolute path needs four slashes, a Windows path three.
    assert url.startswith("sqlite:////") == (os.name == "posix")


def test_repo_root_contains_the_expected_modules() -> None:
    settings = get_settings()
    assert (settings.repo_root / "apps").is_dir()
    assert (settings.repo_root / "services").is_dir()


def test_settings_are_immutable() -> None:
    settings = Settings()
    try:
        settings.app_env = "prod"  # type: ignore[misc]
    except Exception:
        return
    raise AssertionError("Settings must be frozen")
