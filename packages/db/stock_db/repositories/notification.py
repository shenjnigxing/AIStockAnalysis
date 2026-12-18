"""Notification repository."""

from __future__ import annotations

from sqlalchemy import desc, func, select

from stock_db.models import Notification
from stock_db.repositories.base import BaseRepository


class NotificationRepository(BaseRepository[Notification]):
    model = Notification

    def recent(self, unread_only: bool = False, limit: int = 100) -> list[Notification]:
        stmt = select(Notification).order_by(desc(Notification.created_at)).limit(limit)
        if unread_only:
            stmt = stmt.where(Notification.status == "unread")
        return list(self.session.scalars(stmt).all())

    def by_dedupe_key(self, dedupe_key: str) -> Notification | None:
        return self.session.scalar(
            select(Notification).where(Notification.dedupe_key == dedupe_key)
        )

    def count_unread(self) -> int:
        stmt = select(Notification).where(Notification.status == "unread")
        return int(self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
