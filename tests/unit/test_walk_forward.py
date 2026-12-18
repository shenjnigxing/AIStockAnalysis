from datetime import date, timedelta

import pytest

from backtest_core.walk_forward import (
    WalkForwardConfig,
    WalkForwardValidationError,
    build_validation_windows,
    run_walk_forward_validation,
)


def make_bars(count):
    start = date(2020, 1, 1)
    return [{"trade_date": start + timedelta(days=index), "close": 10.0 + index / 100} for index in range(count)]


def valid_metrics():
    return {
        "annual_return": 0.12,
        "sharpe": 1.1,
        "max_drawdown": 0.15,
        "calmar": 0.8,
        "turnover": 2.0,
        "win_rate": 0.55,
        "pnl_ratio": 1.4,
        "benchmark_return": 0.05,
        "execution_constraints_verified": True,
        "cost_assumptions": {
            "commission": 0.0003,
            "stamp_tax": 0.0005,
            "slippage": 0.0008,
            "market_impact_bps": 5.0,
        },
    }


def test_walk_forward_has_three_non_overlapping_oos_folds_and_sealed_holdout():
    bars = make_bars(700)
    config = WalkForwardConfig(folds=3, test_bars=50, holdout_bars=100, min_train_bars=200)
    windows, development, holdout = build_validation_windows(bars, config)

    assert len(windows) == 3
    assert all(item.train_end == item.test_start for item in windows)
    assert all(windows[i].test_end == windows[i + 1].test_start for i in range(2))
    assert windows[-1].test_end == len(development)
    assert development[-1]["trade_date"] < holdout[0]["trade_date"]
    assert len(holdout) == 100


def test_holdout_is_never_passed_to_parameter_selector():
    bars = make_bars(700)
    holdout_start = bars[-100]["trade_date"]
    selector_ranges = []

    def select(train, max_trials):
        selector_ranges.append((train[0]["trade_date"], train[-1]["trade_date"]))
        assert train[-1]["trade_date"] < holdout_start
        return {"lookback": 20}, 3

    report = run_walk_forward_validation(
        bars,
        config=WalkForwardConfig(folds=3, test_bars=50, holdout_bars=100, min_train_bars=200),
        select_parameters=select,
        evaluate=lambda params, sample: valid_metrics(),
        promotion_check=lambda folds, holdout: True,
        source_snapshot_sha256="a" * 64,
        code_commit_sha="b" * 40,
        strategy_version="ma5-ma20-v1",
        cost_model_version="cost-v3",
    )

    assert len(selector_ranges) == 4
    assert report["holdout_used_for_parameter_selection"] is False
    assert report["parameter_search_trials"] == 12
    assert report["promotion_eligible"] is True


def test_missing_out_of_sample_metrics_fail_closed():
    bars = make_bars(700)

    with pytest.raises(WalkForwardValidationError, match="缺少必需指标"):
        run_walk_forward_validation(
            bars,
            config=WalkForwardConfig(folds=3, test_bars=50, holdout_bars=100, min_train_bars=200),
            select_parameters=lambda train, limit: ({"lookback": 20}, 1),
            evaluate=lambda params, sample: {"annual_return": 0.1},
            promotion_check=lambda folds, holdout: True,
            source_snapshot_sha256="a" * 64,
            code_commit_sha="b" * 40,
            strategy_version="ma5-ma20-v1",
            cost_model_version="cost-v3",
        )


def test_insufficient_history_and_non_monotonic_dates_are_rejected():
    config = WalkForwardConfig(folds=3, test_bars=50, holdout_bars=100, min_train_bars=200)
    with pytest.raises(WalkForwardValidationError, match="样本不足"):
        build_validation_windows(make_bars(400), config)

    bars = make_bars(700)
    bars[10], bars[11] = bars[11], bars[10]
    with pytest.raises(WalkForwardValidationError, match="严格递增"):
        build_validation_windows(bars, config)


def test_incomplete_cost_assumptions_fail_closed():
    bars = make_bars(700)
    metrics = valid_metrics()
    del metrics["cost_assumptions"]["slippage"]

    with pytest.raises(WalkForwardValidationError, match="cost_assumptions.slippage"):
        run_walk_forward_validation(
            bars,
            config=WalkForwardConfig(folds=3, test_bars=50, holdout_bars=100, min_train_bars=200),
            select_parameters=lambda train, limit: ({"lookback": 20}, 1),
            evaluate=lambda params, sample: metrics,
            promotion_check=lambda folds, holdout: True,
            source_snapshot_sha256="a" * 64,
            code_commit_sha="b" * 40,
            strategy_version="ma5-ma20-v1",
            cost_model_version="cost-v3",
        )


def test_walk_forward_requires_verified_snapshot_and_execution_evidence():
    bars = make_bars(700)
    kwargs = {
        "config": WalkForwardConfig(folds=3, test_bars=50, holdout_bars=100, min_train_bars=200),
        "select_parameters": lambda train, limit: ({"lookback": 20}, 1),
        "evaluate": lambda params, sample: valid_metrics(),
        "promotion_check": lambda folds, holdout: True,
        "source_snapshot_sha256": "a" * 64,
        "code_commit_sha": "b" * 40,
        "strategy_version": "ma5-ma20-v1",
        "cost_model_version": "cost-v3",
    }
    report = run_walk_forward_validation(bars, **kwargs)
    assert report["provenance"]["source_snapshot_sha256"] == "a" * 64
    assert report["provenance"]["code_commit_sha"] == "b" * 40

    kwargs["source_snapshot_sha256"] = "not-a-hash"
    with pytest.raises(WalkForwardValidationError, match="行情快照 SHA-256"):
        run_walk_forward_validation(bars, **kwargs)

    kwargs["source_snapshot_sha256"] = "a" * 64
    kwargs["evaluate"] = lambda params, sample: {**valid_metrics(), "execution_constraints_verified": False}
    with pytest.raises(WalkForwardValidationError, match="执行限制证据不完整"):
        run_walk_forward_validation(bars, **kwargs)


def test_walk_forward_rejects_negative_or_non_finite_cost_assumptions():
    bars = make_bars(700)
    metrics = valid_metrics()
    metrics["cost_assumptions"]["slippage"] = -0.001
    with pytest.raises(WalkForwardValidationError, match="有限非负数"):
        run_walk_forward_validation(
            bars,
            config=WalkForwardConfig(folds=3, test_bars=50, holdout_bars=100, min_train_bars=200),
            select_parameters=lambda train, limit: ({"lookback": 20}, 1),
            evaluate=lambda params, sample: metrics,
            promotion_check=lambda folds, holdout: True,
            source_snapshot_sha256="a" * 64,
            code_commit_sha="b" * 40,
            strategy_version="ma5-ma20-v1",
            cost_model_version="cost-v3",
        )
