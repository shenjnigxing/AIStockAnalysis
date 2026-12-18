"""Data sync repositories."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import desc, select

from stock_db.models import DataQualityIssue, SyncCheckpoint, SyncJob
from stock_db.repositories.base import BaseRepository


class SyncJobRepository(BaseRepository[SyncJob]):
    model = SyncJob

    def recent(self, limit: int = 50) -> list[SyncJob]:
        stmt = select(SyncJob).order_by(desc(SyncJob.created_at)).limit(limit)
        return list(self.session.scalars(stmt).all())

    def latest(self) -> SyncJob | None:
        stmt = select(SyncJob).order_by(desc(SyncJob.created_at)).limit(1)
        return self.session.scalar(stmt)


class SyncCheckpointRepository(BaseRepository[SyncCheckpoint]):
    model = SyncCheckpoint

    def get_or_create(self, job_type: str, scope_key: str) -> SyncCheckpoint:
        existing = self.session.scalar(
            select(SyncCheckpoint).where(
                SyncCheckpoint.job_type == job_type,
                SyncCheckpoint.scope_key == scope_key,
            )
        )
        if existing is None:
            existing = SyncCheckpoint(job_type=job_type, scope_key=scope_key, checkpoint_value="")
            self.session.add(existing)
            self.session.flush()
        return existing


class DataQualityIssueRepository(BaseRepository[DataQualityIssue]):
    model = DataQualityIssue

    def recent(self, limit: int = 100) -> list[DataQualityIssue]:
        stmt = select(DataQualityIssue).order_by(desc(DataQualityIssue.created_at)).limit(limit)
        return list(self.session.scalars(stmt).all())
