"""Research pipeline run repository."""

from __future__ import annotations

from sqlalchemy import desc, select

from stock_db.models import ResearchPipelineRun
from stock_db.repositories.base import BaseRepository


class ResearchPipelineRunRepository(BaseRepository[ResearchPipelineRun]):
    model = ResearchPipelineRun

    def latest(self) -> ResearchPipelineRun | None:
        stmt = (
            select(ResearchPipelineRun)
            .order_by(desc(ResearchPipelineRun.created_at))
            .limit(1)
        )
        return self.session.scalar(stmt)

    def recent(self, limit: int = 20) -> list[ResearchPipelineRun]:
        stmt = (
            select(ResearchPipelineRun)
            .order_by(desc(ResearchPipelineRun.created_at))
            .limit(limit)
        )
        return list(self.session.scalars(stmt).all())
