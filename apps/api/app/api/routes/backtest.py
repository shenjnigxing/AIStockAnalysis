"""Backtest centre endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app import container
from app.api.deps import get_uow
from app.schemas.backtest import BacktestCompareRequest, BacktestRunRequest, WalkForwardRunRequest
from stock_common.json_utils import loads_json
from stock_db.repositories.unit_of_work import UnitOfWork
from strategy_core.strategy_service import StrategyService

router = APIRouter()


@router.post("/run")
def run_backtest(payload: BacktestRunRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    job = container.backtest(uow).run(payload.model_dump())
    return {"job_id": job.id, "status": job.status}


@router.post("/walk-forward/run")
def run_walk_forward(
    payload: WalkForwardRunRequest, uow: UnitOfWork = Depends(get_uow)
) -> dict:
    strategy_service = StrategyService(uow)
    # Revalidation starts by withdrawing any prior promotion state. If execution
    # fails midway, the strategy remains pending rather than retaining stale pass.
    strategy_service.set_validation_status(
        payload.strategy_key,
        "pending",
        {
            "validation_method": "expanding_window_walk_forward_with_sealed_holdout",
            "status_reason": "walk_forward_validation_started",
        },
    )
    report = container.walk_forward_backtest(uow).run(payload.model_dump())
    status = "passed" if report.get("promotion_eligible") is True else "failed"
    strategy = strategy_service.set_validation_status(payload.strategy_key, status, report)
    return {
        "strategy_key": payload.strategy_key,
        "validation_status": strategy.validation_status if strategy else "not_found",
        "promotion_eligible": report.get("promotion_eligible", False),
        "report": report,
    }


@router.get("/jobs")
def backtest_jobs(uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.backtest(uow).jobs()
    return {
        "items": [
            {"job_id": row.id, "name": row.name, "status": row.status, "type": row.job_type}
            for row in rows
        ]
    }


@router.get("/report/{job_id}")
def backtest_report(job_id: int, uow: UnitOfWork = Depends(get_uow)) -> dict:
    row = container.backtest(uow).report(job_id)
    if row is None:
        raise HTTPException(status_code=404, detail="job not found")
    return {"job_id": job_id, "metrics": loads_json(row.metrics_json)}


@router.get("/report/{job_id}/detail")
def backtest_report_detail(job_id: int, uow: UnitOfWork = Depends(get_uow)) -> dict:
    detail = container.backtest(uow).report_detail(job_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="job not found")
    return {"job_id": job_id, **detail}


@router.get("/trades/{job_id}")
def backtest_trades(job_id: int, uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.backtest(uow).trades(job_id)
    return {
        "items": [
            {"symbol": row.symbol, "side": row.side, "price": row.price, "quantity": row.quantity}
            for row in rows
        ]
    }


@router.get("/equity/{job_id}")
def backtest_equity(job_id: int, uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.backtest(uow).equity(job_id)
    return {
        "items": [
            {"point_time": row.point_time.isoformat(), "equity": row.equity} for row in rows
        ]
    }


@router.post("/compare")
def backtest_compare(payload: BacktestCompareRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    service = container.backtest(uow)
    left_report = service.report(payload.left_job_id)
    right_report = service.report(payload.right_job_id)
    if left_report is None or right_report is None:
        raise HTTPException(status_code=404, detail="report not found")
    return {
        "left": loads_json(left_report.metrics_json),
        "right": loads_json(right_report.metrics_json),
    }
