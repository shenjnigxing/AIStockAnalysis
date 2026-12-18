from backtest_core.walk_forward_service import WalkForwardBacktestService


def _metrics():
    return {
        "annual_return": 0.18,
        "benchmark_return": 0.06,
        "sharpe": 1.2,
        "max_drawdown": 0.18,
        "calmar": 1.0,
        "pnl_ratio": 1.3,
        "execution_constraints_verified": True,
    }


def test_walk_forward_promotion_requires_every_oos_fold_and_holdout_to_pass():
    assert WalkForwardBacktestService._promotion_check(
        [_metrics(), _metrics(), _metrics()], _metrics()
    )


def test_walk_forward_promotion_fails_when_any_oos_fold_underperforms():
    weak_fold = _metrics()
    weak_fold["annual_return"] = weak_fold["benchmark_return"]
    assert not WalkForwardBacktestService._promotion_check(
        [_metrics(), weak_fold, _metrics()], _metrics()
    )


def test_walk_forward_promotion_fails_when_holdout_has_unverified_execution():
    holdout = _metrics()
    holdout["execution_constraints_verified"] = False
    assert not WalkForwardBacktestService._promotion_check(
        [_metrics(), _metrics(), _metrics()], holdout
    )


def test_walk_forward_promotion_fails_on_excessive_drawdown():
    holdout = _metrics()
    holdout["max_drawdown"] = 0.30
    assert not WalkForwardBacktestService._promotion_check(
        [_metrics(), _metrics(), _metrics()], holdout
    )


def test_walk_forward_promotion_rejects_invalid_negative_drawdown():
    holdout = _metrics()
    holdout["max_drawdown"] = -0.1
    assert not WalkForwardBacktestService._promotion_check(
        [_metrics(), _metrics(), _metrics()], holdout
    )



def test_walk_forward_rejects_request_level_non_neutral_market_state():
    from types import SimpleNamespace

    import pytest

    from backtest_core.walk_forward_service import WalkForwardBacktestService
    from stock_common.errors import ConflictError

    class Evaluator:
        def validate_strategy(self, strategy_key):
            assert strategy_key == "ma_bullish_align"

    service = WalkForwardBacktestService(
        uow=object(),
        backtest_service=SimpleNamespace(),
        evaluator=Evaluator(),
    )
    with pytest.raises(ConflictError, match="静态市场状态"):
        service.run(
            {
                "strategy_key": "ma_bullish_align",
                "market_state": "bullish",
            }
        )
