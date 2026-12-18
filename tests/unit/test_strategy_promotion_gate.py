from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from stock_db.base import Base
from stock_db.models import StrategyDefinition
from stock_db.repositories.strategy import StrategyDefinitionRepository
from strategy_core.promotion import has_promoted_hit, validation_report_issue


def _metrics():
    return {
        "annual_return": 0.12,
        "sharpe": 1.1,
        "max_drawdown": -0.15,
        "calmar": 0.8,
        "turnover": 3.2,
        "win_rate": 0.55,
        "pnl_ratio": 1.4,
        "benchmark_return": 0.06,
        "cost_assumptions": {
            "commission": 0.0003,
            "stamp_tax": 0.0005,
            "slippage": 0.001,
            "market_impact_bps": 2.0,
        },
    }


def _valid_report():
    return {
        "validation_method": "expanding_window_walk_forward_with_sealed_holdout",
        "fold_count": 3,
        "folds": [{"fold": index, "metrics": _metrics()} for index in range(1, 4)],
        "final_holdout": {"bars": 126, "metrics": _metrics()},
        "parameter_search_trials": 12,
        "holdout_used_for_parameter_selection": False,
        "promotion_eligible": True,
    }


def test_validation_report_requires_three_oos_folds_and_sealed_holdout():
    report = _valid_report()
    assert validation_report_issue(report) is None

    report["fold_count"] = 2
    assert validation_report_issue(report) == "Walk-forward 验证折数不足3折"


def test_validation_report_rejects_holdout_leakage_and_missing_metrics():
    report = _valid_report()
    report["holdout_used_for_parameter_selection"] = True
    assert "隔离" in validation_report_issue(report)

    report = _valid_report()
    del report["final_holdout"]["metrics"]["sharpe"]
    assert "sharpe" in validation_report_issue(report)


def test_validation_report_requires_promotion_eligible_and_parameter_trial_count():
    report = _valid_report()
    report["promotion_eligible"] = False
    assert "未达到晋级条件" in validation_report_issue(report)

    report = _valid_report()
    report["parameter_search_trials"] = 0
    assert "试验次数" in validation_report_issue(report)


def test_only_enabled_and_validation_passed_strategies_enter_recommendation_pool():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            StrategyDefinition(strategy_key="passed_enabled", strategy_name="A", enabled=True, validation_status="passed"),
            StrategyDefinition(strategy_key="failed_enabled", strategy_name="B", enabled=True, validation_status="failed"),
            StrategyDefinition(strategy_key="passed_disabled", strategy_name="C", enabled=False, validation_status="passed"),
            StrategyDefinition(strategy_key="legacy", strategy_name="D", enabled=True, validation_status="disabled"),
        ])
        session.flush()
        assert StrategyDefinitionRepository(session).enabled_keys() == ["passed_enabled"]
    engine.dispose()


def test_unpromoted_hit_cannot_qualify_for_recommendation():
    assert has_promoted_hit({"strategy_a"}, {"strategy_a"})
    assert not has_promoted_hit({"strategy_a"}, {"strategy_b"})
    assert not has_promoted_hit(set(), {"strategy_a"})
