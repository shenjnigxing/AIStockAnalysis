from datetime import date, datetime, timedelta
from types import SimpleNamespace

from recommendation_core.data_quality import daily_history_quality_issue, quote_quality_issue
from recommendation_core.profiles import (
    PROFILE_SPECS,
    UNAVAILABLE_PROFILES,
    _surge_penalty,
)


def test_preference_profiles_include_medium_term_and_pullback_options():
    keys = {profile["key"] for profile in PROFILE_SPECS}
    assert "tech_growth_trend" in keys
    assert "trend_pullback" in keys
    assert "low_vol_defensive" in keys
    assert "volume_breakout" in keys


def test_recent_surge_is_penalized_to_avoid_chasing():
    penalty, notes = _surge_penalty(
        return_5d=18.0,
        return_20d=34.0,
        distance_ma20=17.0,
        sensitivity=1.0,
    )
    assert penalty > 15.0
    assert any("避免追高" in note for note in notes)
    assert any("短期过热" in note for note in notes)


def test_normal_price_action_does_not_receive_surge_penalty():
    penalty, notes = _surge_penalty(
        return_5d=3.0,
        return_20d=9.0,
        distance_ma20=4.0,
        sensitivity=1.0,
    )
    assert penalty == 0.0
    assert notes == []


def test_data_dependent_profiles_are_explicitly_unavailable():
    keys = {profile["key"] for profile in UNAVAILABLE_PROFILES}
    assert keys == {"sector_rotation", "event_driven"}
    assert all(profile["required_data"] for profile in UNAVAILABLE_PROFILES)


def test_quote_quality_rejects_non_positive_or_non_finite_prices():
    now = datetime(2026, 12, 18, 0, 0)
    for price in (0, -1, float("nan"), float("inf")):
        quote = SimpleNamespace(price=price, quote_time=now)
        assert quote_quality_issue(quote, now=now) == "实时价格无效"


def test_quote_quality_rejects_missing_and_stale_timestamps():
    now = datetime(2026, 12, 18, 0, 0)
    missing = SimpleNamespace(price=10, quote_time=None)
    stale = SimpleNamespace(price=10, quote_time=now - timedelta(hours=80))
    assert quote_quality_issue(missing, now=now) == "缺少行情时间，无法验证新鲜度"
    assert quote_quality_issue(stale, now=now) == "实时行情已过期"


def test_quote_quality_accepts_recent_quote_outside_trading_session():
    # 08:00 China time: pre-open, so the wider closed-session freshness window applies.
    now = datetime(2026, 12, 18, 0, 0)
    quote = SimpleNamespace(price=10, quote_time=now - timedelta(hours=2))
    assert quote_quality_issue(quote, now=now) is None


def test_daily_history_requires_twenty_valid_recent_ordered_bars():
    today = date(2026, 12, 18)
    bars = [
        SimpleNamespace(
            trade_date=today - timedelta(days=30 - index),
            open=10.0, high=11.0, low=9.0, close=10.5,
        )
        for index in range(20)
    ]
    assert daily_history_quality_issue(bars, today=today) is None
    assert daily_history_quality_issue(bars[:19], today=today) == "有效日线不足20根"


def test_daily_history_rejects_stale_or_invalid_ohlc():
    today = date(2026, 12, 18)
    stale = [
        SimpleNamespace(trade_date=today - timedelta(days=40 - index), open=10, high=11, low=9, close=10)
        for index in range(20)
    ]
    assert daily_history_quality_issue(stale, today=today) == "最新日线已过期"
    invalid = [
        SimpleNamespace(trade_date=today - timedelta(days=19 - index), open=10, high=8, low=9, close=10)
        for index in range(20)
    ]
    assert daily_history_quality_issue(invalid, today=today) == "日线OHLC区间关系异常"


def test_daily_history_quality_accepts_serialized_bar_dicts():
    today = date(2026, 12, 18)
    bars = [
        {
            "trade_date": (today - timedelta(days=30 - index)).isoformat(),
            "open": 10.0, "high": 11.0, "low": 9.0, "close": 10.5,
        }
        for index in range(20)
    ]
    assert daily_history_quality_issue(bars, today=today) is None
