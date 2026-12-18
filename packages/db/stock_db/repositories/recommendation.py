"""Recommendation repositories."""

from __future__ import annotations

from datetime import date

from sqlalchemy import desc, select

from stock_db.models import (
    RecommendationResult,
    RecommendationRun,
    RecommendationSnapshot,
)
from stock_db.repositories.base import BaseRepository


class RecommendationRunRepository(BaseRepository[RecommendationRun]):
    model = RecommendationRun

    def latest(self) -> RecommendationRun | None:
        stmt = select(RecommendationRun).order_by(desc(RecommendationRun.created_at)).limit(1)
        return self.session.scalar(stmt)

    def recent(self, limit: int = 20) -> list[RecommendationRun]:
        stmt = select(RecommendationRun).order_by(desc(RecommendationRun.created_at)).limit(limit)
        return list(self.session.scalars(stmt).all())


class RecommendationResultRepository(BaseRepository[RecommendationResult]):
    model = RecommendationResult

    def for_run(self, run_id: int) -> list[RecommendationResult]:
        stmt = (
            select(RecommendationResult)
            .where(RecommendationResult.recommendation_run_id == run_id)
            .order_by(RecommendationResult.final_rank)
        )
        return list(self.session.scalars(stmt).all())

    def for_run_and_symbol(self, run_id: int, symbol: str) -> RecommendationResult | None:
        return self.session.scalar(
            select(RecommendationResult).where(
                RecommendationResult.recommendation_run_id == run_id,
                RecommendationResult.symbol == symbol,
            )
        )


class RecommendationSnapshotRepository(BaseRepository[RecommendationSnapshot]):
    model = RecommendationSnapshot

    def for_symbol(self, symbol: str, limit: int = 50) -> list[RecommendationSnapshot]:
        stmt = (
            select(RecommendationSnapshot)
            .where(RecommendationSnapshot.symbol == symbol)
            .order_by(desc(RecommendationSnapshot.trade_date), desc(RecommendationSnapshot.created_at))
            .limit(limit)
        )
        return list(self.session.scalars(stmt).all())

    def for_day(self, trade_date: date) -> list[RecommendationSnapshot]:
        stmt = select(RecommendationSnapshot).where(
            RecommendationSnapshot.trade_date == trade_date
        )
        return list(self.session.scalars(stmt).all())
