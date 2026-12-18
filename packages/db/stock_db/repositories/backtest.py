"""Backtest repositories."""

from __future__ import annotations

from sqlalchemy import desc, select

from stock_db.models import (
    BacktestCompareRecord,
    BacktestEquityCurve,
    BacktestJob,
    BacktestReport,
    BacktestTrade,
    ResearchDataSnapshot,
)
from stock_db.repositories.base import BaseRepository


class ResearchDataSnapshotRepository:
    """Append-only access to immutable research data snapshots.

    There are deliberately no update or delete methods on this repository.
    A changed source bar produces a new content hash and therefore a new row.
    """

    def __init__(self, session) -> None:
        self.session = session

    def get(self, snapshot_id: int) -> ResearchDataSnapshot | None:
        return self.session.get(ResearchDataSnapshot, snapshot_id)

    def by_sha256(self, snapshot_sha256: str) -> ResearchDataSnapshot | None:
        return self.session.scalar(
            select(ResearchDataSnapshot).where(
                ResearchDataSnapshot.snapshot_sha256 == snapshot_sha256
            )
        )

    def create_if_absent(self, **values) -> tuple[ResearchDataSnapshot, bool]:
        existing = self.by_sha256(str(values["snapshot_sha256"]))
        if existing is not None:
            return existing, False
        snapshot = ResearchDataSnapshot(**values)
        self.session.add(snapshot)
        self.session.flush()
        return snapshot, True


class BacktestJobRepository(BaseRepository[BacktestJob]):
    model = BacktestJob

    def recent(self, limit: int = 50) -> list[BacktestJob]:
        stmt = select(BacktestJob).order_by(desc(BacktestJob.created_at)).limit(limit)
        return list(self.session.scalars(stmt).all())


class BacktestReportRepository(BaseRepository[BacktestReport]):
    model = BacktestReport

    def for_job(self, job_id: int) -> BacktestReport | None:
        return self.session.scalar(select(BacktestReport).where(BacktestReport.job_id == job_id))


class BacktestTradeRepository(BaseRepository[BacktestTrade]):
    model = BacktestTrade

    def for_job(self, job_id: int) -> list[BacktestTrade]:
        stmt = select(BacktestTrade).where(BacktestTrade.job_id == job_id).order_by(BacktestTrade.trade_time)
        return list(self.session.scalars(stmt).all())


class BacktestEquityCurveRepository(BaseRepository[BacktestEquityCurve]):
    model = BacktestEquityCurve

    def for_job(self, job_id: int) -> list[BacktestEquityCurve]:
        stmt = (
            select(BacktestEquityCurve)
            .where(BacktestEquityCurve.job_id == job_id)
            .order_by(BacktestEquityCurve.point_time)
        )
        return list(self.session.scalars(stmt).all())


class BacktestCompareRepository(BaseRepository[BacktestCompareRecord]):
    model = BacktestCompareRecord
