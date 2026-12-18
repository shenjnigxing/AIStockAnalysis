"""Unit tests for the market clock."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from stock_common.clock import (
    MARKET_TIMEZONE,
    is_trading_session,
    session_phase,
    trading_day,
    utc_now_aware,
    utcnow,
)

CST = ZoneInfo("Asia/Shanghai")


def test_utcnow_is_naive_utc() -> None:
    value = utcnow()
    assert value.tzinfo is None
    assert abs((value - utc_now_aware().replace(tzinfo=None)).total_seconds()) < 5


def test_trading_day_uses_market_timezone() -> None:
    # 2026-03-17 00:30 UTC is already 2026-03-17 08:30 in Shanghai.
    moment = datetime(2026, 3, 17, 0, 30, tzinfo=timezone.utc)
    assert trading_day(moment) == datetime(2026, 3, 17, tzinfo=CST).date()


def test_trading_day_rolls_over_before_utc_midnight() -> None:
    # 2026-03-16 23:30 UTC is 2026-03-17 07:30 in Shanghai, so it is the next
    # business day, not the previous one.
    moment = datetime(2026, 3, 16, 23, 30, tzinfo=timezone.utc)
    assert trading_day(moment).isoformat() == "2026-03-17"


def test_trading_day_accepts_naive_utc_storage_values() -> None:
    naive = datetime(2026, 3, 16, 23, 30)
    assert trading_day(naive).isoformat() == "2026-03-17"


def test_session_phase_classification() -> None:
    def at(hour: int, minute: int) -> datetime:
        return datetime(2026, 3, 17, hour, minute, tzinfo=CST)

    assert session_phase(at(8, 0)) == "closed"
    assert session_phase(at(9, 20)) == "pre_open"
    assert session_phase(at(10, 0)) == "morning"
    assert session_phase(at(11, 30)) == "morning"
    assert session_phase(at(12, 0)) == "lunch_break"
    assert session_phase(at(14, 0)) == "afternoon"
    assert session_phase(at(15, 30)) == "closed"


def test_weekend_is_not_a_trading_day() -> None:
    saturday = datetime(2026, 3, 21, 10, 0, tzinfo=CST)
    assert session_phase(saturday) == "non_trading_day"
    assert is_trading_session(saturday) is False


def test_market_timezone_is_shanghai() -> None:
    assert MARKET_TIMEZONE.key == "Asia/Shanghai"
