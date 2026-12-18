"""Research pipeline endpoints.

The pipeline is the one click entry point: it syncs the market data, picks
the research universe, screens it, evaluates the strategy catalogue and
produces the recommendation list.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app import container
from app.api.deps import get_uow
from app.schemas.pipeline import PipelineRunRequest
from stock_db.repositories.unit_of_work import UnitOfWork

router = APIRouter()


@router.post("/run")
def run_pipeline(payload: PipelineRunRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    report = container.pipeline(uow).run(
        symbols=payload.symbols,
        market_state=payload.market_state,
        llm_enabled=payload.llm_enabled,
        top_n=payload.top_n,
        lookback_days=payload.lookback_days,
    )
    return report.as_dict()


@router.get("/latest")
def latest_pipeline(uow: UnitOfWork = Depends(get_uow)) -> dict:
    """The most recent pipeline run, if the pipeline history is available."""
    return container.pipeline(uow).latest()
