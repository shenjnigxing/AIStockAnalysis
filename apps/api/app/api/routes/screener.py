"""Screener endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app import container
from app.api.deps import get_uow
from app.schemas.market import ScreenerPresetRequest, ScreenerPresetUpdateRequest, ScreenerRunRequest
from stock_common.json_utils import loads_json
from stock_db.repositories.unit_of_work import UnitOfWork

router = APIRouter()


def _candidate_items(rows) -> list[dict]:
    return [
        {"symbol": row.symbol, "base_score": row.base_score, "rank_no": row.rank_no}
        for row in rows
    ]


@router.post("/run")
def run_screener(payload: ScreenerRunRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    filters = payload.filters.model_dump(exclude_none=True)
    run = container.screener(uow).run(filters=filters, mode=payload.mode)
    return {"screener_run_id": run.id, "status": run.status}


@router.get("/presets")
def list_presets(uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.screener(uow).list_presets()
    items = [{"id": row.id, "name": row.name, "params": loads_json(row.params_json)} for row in rows]
    return {"items": items, "count": len(items)}


@router.post("/presets")
def create_preset(payload: ScreenerPresetRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    preset = container.screener(uow).create_preset(name=payload.name, params=payload.params)
    return {"id": preset.id, "name": preset.name}


@router.post("/presets/{preset_id}/update")
def update_preset(
    preset_id: int, payload: ScreenerPresetUpdateRequest, uow: UnitOfWork = Depends(get_uow)
) -> dict:
    preset = container.screener(uow).update_preset(preset_id, payload.params)
    if preset is None:
        raise HTTPException(status_code=404, detail="preset not found")
    return {"id": preset.id, "name": preset.name}


@router.get("/candidates/latest")
def latest_candidates(uow: UnitOfWork = Depends(get_uow)) -> dict:
    items = _candidate_items(container.screener(uow).latest_candidates())
    return {"items": items, "count": len(items)}


@router.get("/candidates/top100")
def top100(uow: UnitOfWork = Depends(get_uow)) -> dict:
    items = _candidate_items(container.screener(uow).top100())
    return {"items": items, "count": len(items)}
