"""Settings centre endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app import container
from app.api.deps import get_uow
from app.schemas.ops import SettingsUpdateRequest
from stock_db.repositories.unit_of_work import UnitOfWork

router = APIRouter()


@router.get("")
def settings_get(uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.settings_service(uow).get_all()
    items = [{"config_key": row.config_key, "config_value": row.config_value} for row in rows]
    return {"count": len(items), "items": items}


@router.post("/update")
def settings_update(payload: SettingsUpdateRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    row = container.settings_service(uow).update(payload.config_key, payload.config_value)
    return {"config_key": row.config_key, "config_value": row.config_value}


@router.post("/reset-default")
def settings_reset(uow: UnitOfWork = Depends(get_uow)) -> dict:
    return {"defaults": container.settings_service(uow).reset_default()}
