"""Strategy centre endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_uow
from app.schemas.market import (
    StrategyEvaluateRequest,
    StrategyParamsRequest,
    StrategyToggleRequest,
)
from stock_common.json_utils import loads_json
from stock_db.repositories.unit_of_work import UnitOfWork
from strategy_core.strategy_service import StrategyService

router = APIRouter()


def _service(uow: UnitOfWork) -> StrategyService:
    return StrategyService(uow)


@router.get("/list")
def strategy_list(uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = _service(uow).list_definitions()
    return {
        "items": [
            {
                "strategy_key": row.strategy_key,
                "strategy_name": row.strategy_name,
                "category": row.category,
                "enabled": row.enabled,
                "validation_status": row.validation_status,
                "version": row.version,
            }
            for row in rows
        ]
    }


@router.get("/{strategy_key}")
def strategy_detail(strategy_key: str, uow: UnitOfWork = Depends(get_uow)) -> dict:
    row = _service(uow).get_definition(strategy_key)
    if row is None:
        raise HTTPException(status_code=404, detail="strategy not found")
    return {
        "strategy_key": row.strategy_key,
        "strategy_name": row.strategy_name,
        "category": row.category,
        "default_params": loads_json(row.default_params),
        "enabled": row.enabled,
        "validation_status": row.validation_status,
        "validation_report": loads_json(row.validation_report_json),
    }


@router.post("/evaluate")
def strategy_evaluate(payload: StrategyEvaluateRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    run_id, results = _service(uow).evaluate(
        symbol=payload.symbol,
        strategy_keys=payload.strategy_keys,
        context=payload.context,
    )
    return {
        "strategy_run_id": run_id,
        "items": [
            {
                "symbol": item.symbol,
                "strategy_key": item.strategy_key,
                "hit": item.hit,
                "score": item.score,
                "confidence": item.confidence,
                "reasons": item.reasons,
                "risk_tags": item.risk_tags,
                "feature_snapshot": item.feature_snapshot,
                "market_fit_score": item.market_fit_score,
                "conflict_tags": item.conflict_tags,
            }
            for item in results
        ],
    }


@router.post("/toggle")
def strategy_toggle(payload: StrategyToggleRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    row = _service(uow).toggle(payload.strategy_key, payload.enabled)
    if row is None:
        raise HTTPException(status_code=404, detail="strategy not found")
    return {"strategy_key": row.strategy_key, "enabled": row.enabled}


@router.post("/params/update")
def strategy_params_update(payload: StrategyParamsRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    key, version = _service(uow).update_params(
        payload.strategy_key, payload.version, payload.params
    )
    return {"strategy_key": key, "version": version}
