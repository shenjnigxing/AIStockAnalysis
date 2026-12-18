from sqlalchemy import create_engine
from sqlalchemy.orm import Session
import pytest

from stock_db.base import Base
from stock_db.models import StrategyDefinition
from stock_db.repositories.strategy import StrategyDefinitionRepository
from stock_db.repositories.unit_of_work import UnitOfWork
from strategy_core.strategy_service import StrategyService
from recommendation_core.recommendation import RecommendationService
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
        "execution_constraints_verified": True,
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
        "folds": [
            {
                "fold": 1, "train_start": "2020-01-01", "train_end": "2021-01-01",
                "test_start": "2021-01-02", "test_end": "2021-03-31",
                "train_bars": 252, "test_bars": 63, "parameter_trials": 3, "metrics": _metrics(),
            },
            {
                "fold": 2, "train_start": "2020-01-01", "train_end": "2021-03-31",
                "test_start": "2021-04-01", "test_end": "2021-06-30",
                "train_bars": 315, "test_bars": 63, "parameter_trials": 3, "metrics": _metrics(),
            },
            {
                "fold": 3, "train_start": "2020-01-01", "train_end": "2021-06-30",
                "test_start": "2021-07-01", "test_end": "2021-09-30",
                "train_bars": 378, "test_bars": 63, "parameter_trials": 3, "metrics": _metrics(),
            },
        ],
        "final_holdout": {
            "start": "2021-10-01", "end": "2022-03-31", "bars": 126,
            "parameter_trials_before_holdout": 3, "metrics": _metrics(),
        },
        "parameter_search_trials": 12,
        "provenance": {
            "source_snapshot_sha256": "a" * 64,
            "code_commit_sha": "b" * 40,
            "strategy_version": "ma5-ma20-v1",
            "cost_model_version": "cost-v3",
        },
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


def test_strategy_definitions_start_disabled_and_can_only_be_promoted_with_valid_report():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        uow = UnitOfWork(session)
        service = StrategyService(uow)
        definitions = service.list_definitions()
        assert definitions
        assert all(item.validation_status == "disabled" for item in definitions)

        with pytest.raises(ValueError, match="不足3折"):
            service.set_validation_status(
                "platform_breakout",
                "passed",
                {"validation_method": "expanding_window_walk_forward_with_sealed_holdout", "fold_count": 1},
            )

        promoted = service.set_validation_status("platform_breakout", "passed", _valid_report())
        assert promoted is not None
        assert promoted.validation_status == "passed"
        assert "platform_breakout" in uow.strategy_definitions.enabled_keys()
    engine.dispose()


def test_recommendation_service_does_not_fallback_when_registry_is_unseeded():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        service = RecommendationService(UnitOfWork(session))
        assert service._enabled_strategy_keys() == []
    engine.dispose()


def test_validation_report_rejects_overlapping_folds_and_trial_count_mismatch():
    report = _valid_report()
    report["folds"][1]["test_start"] = "2021-03-01"
    assert "测试区间重叠" in validation_report_issue(report)

    report = _valid_report()
    report["parameter_search_trials"] = 99
    assert "试验总数" in validation_report_issue(report)


def test_validation_report_rejects_invalid_metric_ranges_and_negative_costs():
    report = _valid_report()
    report["folds"][0]["metrics"]["win_rate"] = 1.2
    assert "胜率" in validation_report_issue(report)

    report = _valid_report()
    report["final_holdout"]["metrics"]["cost_assumptions"]["slippage"] = -0.001
    assert "不能为负数" in validation_report_issue(report)


def test_validation_report_rejects_insufficient_train_test_or_holdout_samples():
    report = _valid_report()
    report["folds"][0]["train_bars"] = 100
    assert "训练样本不足252根" in validation_report_issue(report)

    report = _valid_report()
    report["folds"][0]["test_bars"] = 20
    assert "样本外测试不足63根" in validation_report_issue(report)

    report = _valid_report()
    report["final_holdout"]["bars"] = 100
    assert "holdout 样本不足126根" in validation_report_issue(report)


def test_promotion_rejects_missing_provenance_or_unverified_execution():
    report = _valid_report()
    del report["provenance"]["source_snapshot_sha256"]
    assert "行情快照 SHA-256" in validation_report_issue(report)

    report = _valid_report()
    report["folds"][1]["metrics"]["execution_constraints_verified"] = False
    assert "执行限制证据不完整" in validation_report_issue(report)

    report = _valid_report()
    report["provenance"]["code_commit_sha"] = "unknown"
    assert "代码提交 SHA" in validation_report_issue(report)
