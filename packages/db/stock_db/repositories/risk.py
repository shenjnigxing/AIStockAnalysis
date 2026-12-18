"""Risk repositories."""

from __future__ import annotations

from sqlalchemy import desc, select

from stock_db.models import KillSwitchStatus, RiskConfig, RiskEvent
from stock_db.repositories.base import BaseRepository


class RiskConfigRepository(BaseRepository[RiskConfig]):
    model = RiskConfig

    def current(self) -> RiskConfig | None:
        stmt = select(RiskConfig).order_by(desc(RiskConfig.updated_at)).limit(1)
        return self.session.scalar(stmt)


class RiskEventRepository(BaseRepository[RiskEvent]):
    model = RiskEvent

    def recent(self, limit: int = 100) -> list[RiskEvent]:
        stmt = select(RiskEvent).order_by(desc(RiskEvent.created_at)).limit(limit)
        return list(self.session.scalars(stmt).all())


class KillSwitchRepository(BaseRepository[KillSwitchStatus]):
    model = KillSwitchStatus

    def current(self) -> KillSwitchStatus | None:
        stmt = select(KillSwitchStatus).order_by(desc(KillSwitchStatus.updated_at)).limit(1)
        return self.session.scalar(stmt)
