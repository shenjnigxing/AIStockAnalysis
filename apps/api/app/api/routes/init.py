"""Initialisation wizard endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app import container
from app.api.deps import get_uow
from app.schemas.ops import InitStepRequest
from stock_db.repositories.unit_of_work import UnitOfWork

router = APIRouter()


@router.get("/status")
def init_status(uow: UnitOfWork = Depends(get_uow)) -> dict:
    return container.init_wizard(uow).status()


@router.post("/run-step")
def init_run_step(payload: InitStepRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    return container.init_wizard(uow).run_step(payload.step)


@router.post("/finish")
def init_finish(uow: UnitOfWork = Depends(get_uow)) -> dict:
    return container.init_wizard(uow).finish()
