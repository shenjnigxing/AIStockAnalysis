"""Recommendation engine endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app import container
from app.api.deps import get_uow
from app.schemas.market import RecommendationRunRequest
from stock_common.json_utils import loads_json_list
from stock_db.repositories.unit_of_work import UnitOfWork
from recommendation_core.profiles import RecommendationProfileService
from strategy_core.strategy_service import StrategyService

router = APIRouter()


def _serialize(row, stock_names: dict[str, str] | None = None) -> dict:
    return {
        "symbol": row.symbol,
        "name": (stock_names or {}).get(row.symbol, ""),
        "final_rank": row.final_rank,
        "recommendation_level": row.recommendation_level,
        "total_score": row.total_score,
        "quant_score": row.quant_score,
        "risk_score": row.risk_score,
        "llm_score_adjustment": row.llm_score_adjustment,
        "hit_strategies": loads_json_list(row.hit_strategies),
        "reasons": loads_json_list(row.reasons),
        "llm_explanation": row.llm_explanation,
        "counter_arguments": loads_json_list(row.counter_arguments),
        "risk_tags": loads_json_list(row.risk_tags),
        "action_suggestion": row.action_suggestion,
        "confidence_level": row.confidence_level,
    }


@router.post("/run")
def run_recommendation(payload: RecommendationRunRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    # Materialise definitions as disabled before the recommendation gate runs;
    # first-use state must never trigger an implicit built-in-strategy fallback.
    StrategyService(uow).ensure_definitions()
    run, meta = container.recommendation(uow).run(
        market_state=payload.market_state,
        llm_enabled=payload.llm_enabled,
        llm_provider=payload.llm_provider,
    )
    return {
        "recommendation_run_id": run.id,
        "status": run.status,
        "llm_provider": meta.llm_provider,
        "llm_degraded_count": meta.llm_degraded_count,
        "candidates": meta.candidates,
    }


@router.get("/latest")
def recommendation_latest(uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.recommendation(uow).latest()
    stock_names = uow.stock_master.names_by_symbols([row.symbol for row in rows])
    items = [_serialize(row, stock_names) for row in rows]
    return {"items": items, "count": len(items)}


@router.get("/top")
def recommendation_top(limit: int = 20, uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.recommendation(uow).latest()[:limit]
    stock_names = uow.stock_master.names_by_symbols([row.symbol for row in rows])
    items = [_serialize(row, stock_names) for row in rows]
    return {"items": items, "count": len(items)}


@router.get("/history/list")
def recommendation_history(uow: UnitOfWork = Depends(get_uow)) -> dict:
    runs = uow.recommendation_runs.recent(limit=20)
    return {
        "items": [
            {
                "id": run.id,
                "status": run.status,
                "market_state": run.market_state,
                "created_at": run.created_at.isoformat(),
            }
            for run in runs
        ]
    }


@router.get("/history")
def recommendation_history_alias(uow: UnitOfWork = Depends(get_uow)) -> dict:
    return recommendation_history(uow)


@router.get("/profiles")
def recommendation_profiles(uow: UnitOfWork = Depends(get_uow)) -> dict:
    """Return independent preference-aware strategy profile rankings."""
    latest_run = uow.recommendation_runs.latest()
    market_state = latest_run.market_state if latest_run is not None else "neutral"
    return RecommendationProfileService(uow).run(market_state=market_state, limit=8)


@router.get("/{symbol}")
def recommendation_symbol(symbol: str, uow: UnitOfWork = Depends(get_uow)) -> dict:
    run = uow.recommendation_runs.latest()
    if run is None:
        raise HTTPException(status_code=404, detail="no recommendation run")
    row = uow.recommendations.for_run_and_symbol(run.id, symbol)
    if row is None:
        raise HTTPException(status_code=404, detail="symbol not found")
    stock_names = uow.stock_master.names_by_symbols([row.symbol])
    return _serialize(row, stock_names)
