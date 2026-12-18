from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from strategy_core.backtest_adapter import StrategyBacktestEvaluator


def _bars(count=30):
    start = date(2026, 1, 1)
    rows = []
    for index in range(count):
        close = 100.0 + index * 0.5
        rows.append(
            SimpleNamespace(
                trade_date=start + timedelta(days=index),
                open=close - 0.2,
                high=close + 0.5,
                low=close - 0.5,
                close=close,
                volume=100_000.0,
                amount=close * 100_000.0,
            )
        )
    return rows


def test_technical_strategy_adapter_emits_registered_strategy_signal():
    evaluator = StrategyBacktestEvaluator()
    signal = evaluator.evaluate(
        symbol="000001",
        strategy_key="ma_bullish_align",
        bars=_bars(),
        index=24,
    )
    assert signal.strategy_key == "ma_bullish_align"
    assert signal.hit is True
    assert signal.score >= 60


def test_strategy_adapter_does_not_read_bars_after_signal_date():
    evaluator = StrategyBacktestEvaluator()
    bars = _bars(40)
    baseline = evaluator.evaluate("000001", "ma_bullish_align", bars, 24)

    mutated = list(bars)
    for index in range(25, len(mutated)):
        mutated[index] = SimpleNamespace(
            **{
                **vars(mutated[index]),
                "open": 1.0,
                "high": 1.0,
                "low": 1.0,
                "close": 1.0,
                "volume": 1.0,
                "amount": 1.0,
            }
        )
    after_future_mutation = evaluator.evaluate("000001", "ma_bullish_align", mutated, 24)

    assert after_future_mutation.score == baseline.score
    assert after_future_mutation.hit == baseline.hit
    assert after_future_mutation.feature_snapshot == baseline.feature_snapshot


@pytest.mark.parametrize(
    "strategy_key",
    [
        "vwap_reversion",
        "main_fund_inflow",
        "event_catalyst",
        "lhb_resonance",
        "large_order_netbuy",
        "buyback_support",
    ],
)
def test_strategy_adapter_fails_closed_without_point_in_time_external_evidence(strategy_key):
    evaluator = StrategyBacktestEvaluator()
    with pytest.raises(ValueError, match="暂不可用于历史回测"):
        evaluator.validate_strategy(strategy_key)


def test_strategy_adapter_rejects_unknown_strategy_key():
    evaluator = StrategyBacktestEvaluator()
    with pytest.raises(ValueError, match="未知策略"):
        evaluator.validate_strategy("not_a_real_strategy")
\n\ndef test_strategy_parameter_override_changes_registered_signal_threshold():\n    evaluator = StrategyBacktestEvaluator()\n    bars = _bars()\n    default_signal = evaluator.evaluate("000001", "ma_bullish_align", bars, 24)\n    strict_signal = evaluator.evaluate(\n        "000001", "ma_bullish_align", bars, 24, parameters={"hit_threshold": 90.0}\n    )\n    assert strict_signal.score == default_signal.score\n    assert strict_signal.hit is False\n    assert default_signal.hit is True\n\n\ndef test_strategy_parameter_override_rejects_out_of_range_threshold():\n    evaluator = StrategyBacktestEvaluator()\n    with pytest.raises(ValueError, match="between 40 and 90"):\n        evaluator.evaluate(\n            "000001", "ma_bullish_align", _bars(), 24, parameters={"hit_threshold": 99.0}\n        )\n