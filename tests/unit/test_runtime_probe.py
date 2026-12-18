"""Runtime environment probe tests.

The probe is what turns "AkShare is not installed" into an actionable
message, so the message content itself is part of the contract.
"""

from __future__ import annotations

import sys

from stock_common.runtime_probe import (
    dependency_available,
    dependency_hint,
    interpreter_report,
    is_virtualenv,
    proxy_settings,
)


def test_interpreter_report_describes_the_running_process() -> None:
    report = interpreter_report()
    assert report["python_executable"] == sys.executable
    assert report["python_version"]
    assert isinstance(report["virtualenv"], bool)
    assert "akshare" in report["dependencies"]
    assert isinstance(report["proxy"], dict)


def test_dependency_availability_is_reported() -> None:
    assert dependency_available("json") is True
    assert dependency_available("a_package_that_does_not_exist") is False


def test_virtualenv_detection_matches_the_interpreter() -> None:
    assert is_virtualenv() == (sys.prefix != getattr(sys, "base_prefix", sys.prefix))


def test_dependency_hint_names_the_interpreter_and_the_fix() -> None:
    hint = dependency_hint("akshare")
    assert sys.executable in hint
    assert "start_api.ps1" in hint
    assert "--reload" in hint


def test_proxy_settings_are_json_safe() -> None:
    proxy = proxy_settings()
    assert all(isinstance(key, str) and isinstance(value, str) for key, value in proxy.items())
