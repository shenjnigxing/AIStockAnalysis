"""Screener repositories."""

from __future__ import annotations

from sqlalchemy import desc, select

from stock_db.models import ScreenerCandidate, ScreenerPreset, ScreenerRun
from stock_db.repositories.base import BaseRepository


class ScreenerRunRepository(BaseRepository[ScreenerRun]):
    model = ScreenerRun

    def latest_for_provider(self, provider: str) -> ScreenerRun | None:
        stmt = (
            select(ScreenerRun)
            .where(ScreenerRun.source_provider == provider)
            .order_by(desc(ScreenerRun.created_at))
            .limit(1)
        )
        return self.session.scalar(stmt)


class ScreenerCandidateRepository(BaseRepository[ScreenerCandidate]):
    model = ScreenerCandidate

    def for_run(self, run_id: int, limit: int = 500) -> list[ScreenerCandidate]:
        stmt = (
            select(ScreenerCandidate)
            .where(ScreenerCandidate.screener_run_id == run_id)
            .order_by(ScreenerCandidate.rank_no, desc(ScreenerCandidate.base_score))
            .limit(limit)
        )
        return list(self.session.scalars(stmt).all())


class ScreenerPresetRepository(BaseRepository[ScreenerPreset]):
    model = ScreenerPreset

    def all_ordered(self) -> list[ScreenerPreset]:
        stmt = select(ScreenerPreset).order_by(desc(ScreenerPreset.updated_at))
        return list(self.session.scalars(stmt).all())

    def by_name(self, name: str) -> ScreenerPreset | None:
        return self.session.scalar(select(ScreenerPreset).where(ScreenerPreset.name == name))
