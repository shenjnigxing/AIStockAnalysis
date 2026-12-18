"""Replay repositories."""

from __future__ import annotations

from datetime import date

from sqlalchemy import desc, select

from stock_common.clock import trading_day
from stock_common.json_utils import dumps_json
from stock_db.models import ReplayComment, ReplayRecord
from stock_db.repositories.base import BaseRepository


class ReplayRecordRepository(BaseRepository[ReplayRecord]):
    model = ReplayRecord

    def days(self) -> list[str]:
        stmt = select(ReplayRecord.trade_date).distinct().order_by(desc(ReplayRecord.trade_date))
        return [value.isoformat() for value in self.session.scalars(stmt).all()]

    def by_day(self, trade_date: date) -> list[ReplayRecord]:
        stmt = select(ReplayRecord).where(ReplayRecord.trade_date == trade_date)
        return list(self.session.scalars(stmt).all())

    def by_symbol(self, symbol: str) -> list[ReplayRecord]:
        stmt = select(ReplayRecord).where(ReplayRecord.symbol == symbol)
        return list(self.session.scalars(stmt).all())

    def by_strategy(self, strategy_key: str) -> list[ReplayRecord]:
        stmt = select(ReplayRecord).where(ReplayRecord.strategy_key == strategy_key)
        return list(self.session.scalars(stmt).all())

    def append(
        self,
        *,
        symbol: str,
        strategy_key: str,
        recommendation_level: str,
        source_type: str,
        payload: dict,
        trade_date: date | None = None,
    ) -> ReplayRecord:
        """Append a replay entry for the given market day."""
        record = {"source_type": source_type, **payload}
        row = ReplayRecord(
            trade_date=trade_date or trading_day(),
            symbol=symbol,
            strategy_key=strategy_key or "",
            recommendation_level=(recommendation_level or "C").upper(),
            record_json=dumps_json(record),
        )
        self.session.add(row)
        return row


class ReplayCommentRepository(BaseRepository[ReplayComment]):
    model = ReplayComment

    def for_record(self, replay_record_id: int) -> list[ReplayComment]:
        stmt = select(ReplayComment).where(ReplayComment.replay_record_id == replay_record_id)
        return list(self.session.scalars(stmt).all())
