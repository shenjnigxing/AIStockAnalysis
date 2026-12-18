"""Risk centre endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app import container
from app.api.deps import get_uow
from app.schemas.trading import KillSwitchRequest, LiveGrayConfigRequest, RiskConfigRequest
from stock_common.json_utils import loads_json
from stock_db.repositories.unit_of_work import UnitOfWork

router = APIRouter()


@router.get("/config")
def risk_config(uow: UnitOfWork = Depends(get_uow)) -> dict:
    row = container.risk(uow).get_config()
    return {"config": loads_json(row.config_json)}


@router.post("/config")
def risk_update(payload: RiskConfigRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    updates = {key: value for key, value in payload.model_dump(exclude_none=True).items()}
    row = container.risk(uow).update_config(updates)
    return {"config": loads_json(row.config_json)}


@router.get("/live-gray/config")
def risk_live_gray_get(uow: UnitOfWork = Depends(get_uow)) -> dict:
    return {"config": container.risk(uow).get_live_gray_config()}


@router.post("/live-gray/config")
def risk_live_gray_update(payload: LiveGrayConfigRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    updates = {key: value for key, value in payload.model_dump(exclude_none=True).items()}
    return {"config": container.risk(uow).update_live_gray_config(updates)}


@router.get("/status")
def risk_status(uow: UnitOfWork = Depends(get_uow)) -> dict:
    return container.risk(uow).status()


@router.get("/events")
def risk_events(limit: int = 100, uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.risk(uow).list_events(limit=limit)
    return {
        "items": [
            {
                "id": row.id,
                "event_type": row.event_type,
                "level": row.level,
                "summary": row.summary,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]
    }


@router.post("/kill-switch/enable")
def risk_enable(payload: KillSwitchRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    row = container.risk(uow).set_kill_switch(True, payload.reason or "manual_enable")
    return {"enabled": row.enabled, "reason": row.reason}


@router.post("/kill-switch/disable")
def risk_disable(payload: KillSwitchRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    row = container.risk(uow).set_kill_switch(False, payload.reason or "manual_disable")
    return {"enabled": row.enabled, "reason": row.reason}
