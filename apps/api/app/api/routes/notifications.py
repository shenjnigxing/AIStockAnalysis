"""Notification centre endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app import container
from app.api.deps import get_uow
from app.schemas.ops import MarkReadRequest, NotificationCreateRequest, NotificationSettingsRequest
from stock_db.repositories.unit_of_work import UnitOfWork

router = APIRouter()


@router.get("")
def notifications(unread_only: bool = False, uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.notifications(uow).list(unread_only=unread_only)
    items = [
        {
            "id": row.id,
            "source_type": row.source_type,
            "level": row.level,
            "title": row.title,
            "body": row.body,
            "status": row.status,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]
    return {"count": len(items), "items": items}


@router.post("/mark-read")
def mark_read(payload: MarkReadRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    return {"marked": container.notifications(uow).mark_read(payload.ids)}


@router.post("/test")
def notify_test(payload: NotificationCreateRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    notification = container.notifications(uow).create(
        source_type=payload.source_type,
        level=payload.level,
        title=payload.title,
        body=payload.body,
        dedupe_key=payload.dedupe_key,
    )
    return {"id": notification.id}


@router.get("/settings")
def notification_settings(uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.settings_service(uow).get_all()
    target = [row for row in rows if row.config_key == "notification"]
    if not target:
        return {"notification": {"in_app": True, "email": False}}
    return {"notification": target[0].config_value}


@router.post("/settings")
def notification_settings_update(
    payload: NotificationSettingsRequest, uow: UnitOfWork = Depends(get_uow)
) -> dict:
    row = container.settings_service(uow).update("notification", payload.notification)
    return {"config_key": row.config_key, "config_value": row.config_value}
