from datetime import date, datetime, timedelta
from types import SimpleNamespace

from recommendation_core.data_quality import average_daily_range_pct, daily_history_quality_issue, quote_quality_issue
from recommendation_core.profiles import (
    LOW_VOL_MAX_DAILY_RANGE_10D_PCT,
    LOW_VOL_MIN_AVERAGE_AMOUNT_20D,
    PROFILE_MIN_CANDIDATES,
    PROFILE_MIN_QUALIFIED_SCORE,
    PROFILE_HARD_DAILY_RANGE_PCT,
    _profile_hard_risk_issue,
    _profile_minimum_candidate_issue,
    _profile_score_issue,
    PROFILE_CORE_HITS,
    PROFILE_SPECS,
    UNAVAILABLE_PROFILES,
    _merge_risk_tags,
    _profile_gate_issue,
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



def test_average_daily_range_uses_exactly_the_latest_ten_valid_bars():
    bars = [
        {"high": 18.0, "low": 2.0, "close": 10.0},
        {"high": 18.0, "low": 2.0, "close": 10.0},
        *[{"high": 11.0, "low": 9.0, "close": 10.0} for _ in range(10)],
    ]
    assert average_daily_range_pct(bars, period=10) == 20.0
    assert average_daily_range_pct(bars[:9], period=10) is None


def test_profile_replaces_stale_screener_volatility_tag_with_one_current_value():
    tags = _merge_risk_tags(
        ["high_volatility", "volatility_6.84"],
        ["weak_volume"],
        2.82,
    )
    assert "volatility_2.82" in tags
    assert "volatility_6.84" not in tags
    assert sum(tag.startswith("volatility_") for tag in tags) == 1


def test_profile_core_hits_require_confirmed_signals():
    assert set(PROFILE_CORE_HITS["volume_breakout"]) == {
        "platform_breakout", "volume_breakout", "n_shape_breakout"
    }
    assert _profile_gate_issue(
        "volume_breakout", {"ma_bullish_align"},
        {"breakout_pct": 0.8, "vol_ratio": 1.5, "amount_ratio": 1.1},
        2.0, 50_000_000,
    ) == "未命中该方案的核心战法"


def test_volume_breakout_requires_price_break_and_volume_confirmation():
    features = {"breakout_pct": 0.8, "vol_ratio": 1.5, "amount_ratio": 1.1}
    assert _profile_gate_issue(
        "volume_breakout", {"platform_breakout"},
        {**features, "breakout_pct": 0.0}, 2.0, 50_000_000,
    ) == "未有效突破近20个交易日压力位"
    assert _profile_gate_issue(
        "volume_breakout", {"platform_breakout"},
        {**features, "vol_ratio": 1.0, "amount_ratio": 1.1}, 2.0, 50_000_000,
    ) == "量比和成交额比均未达到1.2，缺少放量确认"
    assert _profile_gate_issue(
        "volume_breakout", {"platform_breakout"}, features, 2.0, 50_000_000,
    ) is None


def test_low_volatility_profile_has_hard_range_and_liquidity_thresholds():
    assert LOW_VOL_MAX_DAILY_RANGE_10D_PCT == 3.0
    assert LOW_VOL_MIN_AVERAGE_AMOUNT_20D == 20_000_000.0
    features = {"price_vs_ma20_pct": 1.0}
    assert _profile_gate_issue(
        "low_vol_defensive", {"ma_bullish_align"}, features, 3.01, 30_000_000,
    ) == "近10日平均日振幅缺失或超过3.0%"
    assert _profile_gate_issue(
        "low_vol_defensive", {"ma_bullish_align"}, features, 2.8, 19_000_000,
    ) == "近20日平均成交额缺失或低于2000万元"
    assert _profile_gate_issue(
        "low_vol_defensive", {"ma_bullish_align"}, features, 2.8, 30_000_000,
    ) is None


def test_pullback_profile_requires_core_signal_and_price_above_ma20():
    assert _profile_gate_issue(
        "trend_pullback", {"ma_bullish_align"}, {"price_vs_ma20_pct": 1.0}, 2.0, 30_000_000,
    ) == "未命中该方案的核心战法"
    assert _profile_gate_issue(
        "trend_pullback", {"low_volume_pullback"}, {"price_vs_ma20_pct": -0.2}, 2.0, 30_000_000,
    ) == "现价低于20日均线，趋势支撑条件不成立"


def test_five_day_decline_without_pullback_confirmation_is_not_labeled_as_pullback():
    features = {
        "price_vs_ma20_pct": 1.0,
        "momentum_5d": -4.0,
        "vol_ratio": 1.25,
        "pullback_ma10_distance_pct": 1.0,
        "change_pct": -1.0,
    }
    assert _profile_gate_issue(
        "trend_pullback", {"low_volume_pullback"}, features, 2.0, 30_000_000,
    ) == "回撤期间量能未收缩，不满足缩量回踩"


def test_pullback_profile_rejects_volume_breakdown_and_requires_ma10_retest():
    base = {
        "price_vs_ma20_pct": 1.0,
        "momentum_5d": -2.0,
        "vol_ratio": 0.8,
        "pullback_ma10_distance_pct": 1.5,
        "change_pct": -1.0,
    }
    assert _profile_gate_issue(
        "trend_pullback", {"low_volume_pullback"},
        {**base, "change_pct": -3.5, "vol_ratio": 1.3}, 2.0, 30_000_000,
    ) == "放量下跌，存在破位风险，不按回踩机会处理"
    assert _profile_gate_issue(
        "trend_pullback", {"low_volume_pullback"},
        {**base, "pullback_ma10_distance_pct": 4.0}, 2.0, 30_000_000,
    ) == "价格未回到10日均线附近，回踩位置未确认"


def test_confirmed_low_volume_pullback_passes_hard_gate():
    features = {
        "price_vs_ma20_pct": 1.0,
        "momentum_5d": -2.0,
        "vol_ratio": 0.8,
        "pullback_ma10_distance_pct": 1.5,
        "change_pct": -1.0,
    }
    assert _profile_gate_issue(
        "trend_pullback", {"low_volume_pullback"}, features, 2.0, 30_000_000,
    ) is None


def test_profile_requires_minimum_score_and_minimum_qualified_candidates():
    assert PROFILE_MIN_QUALIFIED_SCORE == 60.0
    assert PROFILE_MIN_CANDIDATES == 2
    assert _profile_score_issue(60.0) is None
    assert _profile_score_issue(59.99) == "综合评分低于60分准入线"
    assert _profile_score_issue(float("nan")) == "综合评分低于60分准入线"
    assert _profile_minimum_candidate_issue(2) is None
    assert _profile_minimum_candidate_issue(1) == "合格标的仅1只，少于最低要求2只，暂不生成推荐"


def test_extreme_20d_surge_and_daily_range_are_hard_downgrades():
    assert PROFILE_HARD_DAILY_RANGE_PCT == 7.5
    assert "强制降级" in _profile_hard_risk_issue(0.0, 46.0, 0.0, 3.0)
    assert "强制降级" in _profile_hard_risk_issue(0.0, 20.0, 0.0, 7.6)
    assert _profile_hard_risk_issue(0.0, 20.0, 0.0, 7.5) is None
