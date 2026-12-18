"""System configuration and audit repositories."""

from __future__ import annotations

from sqlalchemy import desc, select

from stock_db.models import AuditLog, SystemConfig
from stock_db.repositories.base import BaseRepository


class SystemConfigRepository(BaseRepository[SystemConfig]):
    model = SystemConfig

    def all_ordered(self) -> list[SystemConfig]:
        stmt = select(SystemConfig).order_by(SystemConfig.config_key)
        return list(self.session.scalars(stmt).all())

    def by_key(self, config_key: str) -> SystemConfig | None:
        return self.session.scalar(
            select(SystemConfig).where(SystemConfig.config_key == config_key)
        )


class AuditLogRepository(BaseRepository[AuditLog]):
    model = AuditLog

    def recent(self, limit: int = 200) -> list[AuditLog]:
        stmt = select(AuditLog).order_by(desc(AuditLog.created_at)).limit(limit)
        return list(self.session.scalars(stmt).all())

    def add_audit(self, action: str, detail: str = "", actor: str = "system") -> AuditLog:
        """Add an audit entry. Signature matches stock_logger.audit.AuditSink."""
        entry = AuditLog(action=action, actor=actor, detail=detail)
        self.session.add(entry)
        return entry

    def add(self, action: str, detail: str = "", actor: str = "system") -> AuditLog:
        """Alias kept so the repository also satisfies the generic add() API."""
        return self.add_audit(action=action, detail=detail, actor=actor)
