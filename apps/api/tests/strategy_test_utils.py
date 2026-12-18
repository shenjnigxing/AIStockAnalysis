"""Test-only validated strategy fixtures for recommendation acceptance tests.

The fixture is deliberately synthetic and is never used by application code.
Production promotion must come from the real walk-forward validation workflow.
"""

import json

from app.db.models import StrategyDefinition
from app.db.session import SessionLocal
from stock_db.repositories.unit_of_work import UnitOfWork
from strategy_core.strategy_service import StrategyService


def promote_strategies_for_acceptance_tests() -> None:
    """Seed a structurally complete report so legacy flow tests exercise ranking."""
    report = {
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
        "holdout_used_for_parameter_selection": False,
        "promotion_eligible": True,
    }
    report["folds"] = [
        {"fold": index, "metrics": _metrics()} for index in range(1, 4)
    ]
    with SessionLocal() as session:
        StrategyService(UnitOfWork(session)).ensure_definitions()
        session.query(StrategyDefinition).update(
            {
                "validation_status": "passed",
                "validation_report_json": json.dumps(report),
            },
            synchronize_session=False,
        )
        session.commit()


def _metrics() -> dict:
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
