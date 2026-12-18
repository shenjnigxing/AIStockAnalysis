"""Backtest repositories."""

from __future__ import annotations

from sqlalchemy import desc, select

from stock_db.models import (
    BacktestCompareRecord,
    BacktestEquityCurve,
    BacktestJob,
    BacktestReport,
    BacktestTrade,
)
from stock_db.repositories.base import BaseRepository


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
