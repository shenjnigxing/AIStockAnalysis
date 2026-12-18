"""Administration endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app import container
from app.api.deps import get_uow
from app.schemas.ops import RestoreRequest
from stock_db.repositories.unit_of_work import UnitOfWork

router = APIRouter()


@router.get("/audit-logs")
def admin_audit_logs(uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.admin(uow).audit_logs()
    return {
        "items": [
            {
                "id": row.id,
                "action": row.action,
                "actor": row.actor,
                "detail": row.detail,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]
    }


@router.get("/metrics")
def admin_metrics(uow: UnitOfWork = Depends(get_uow)) -> dict:
    return container.admin(uow).metrics()


@router.post("/backup")
def admin_backup(uow: UnitOfWork = Depends(get_uow)) -> dict:
    return container.admin(uow).backup()


@router.get("/backup/list")
def admin_backup_list(uow: UnitOfWork = Depends(get_uow)) -> dict:
    return {"items": container.admin(uow).list_backups()}


@router.post("/restore")
def admin_restore(payload: RestoreRequest | None = None, uow: UnitOfWork = Depends(get_uow)) -> dict:
    marker = (payload.marker if payload else "") or None
    return container.admin(uow).restore(marker=marker)


@router.get("/system-health")
def admin_system_health(uow: UnitOfWork = Depends(get_uow)) -> dict:
    runtime = container.admin(uow).runtime_health()
    components = {"api": "ok", "db": runtime.get("services", {}).get("db", "unknown")}
    return {"status": runtime.get("status", "ok"), "components": components}


@router.get("/runtime-health")
def admin_runtime_health(uow: UnitOfWork = Depends(get_uow)) -> dict:
    return container.admin(uow).runtime_health()


@router.get("/dr/readiness")
def admin_dr_readiness(uow: UnitOfWork = Depends(get_uow)) -> dict:
    return container.admin(uow).disaster_recovery_readiness()
