"""Simulation and live trading repositories."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import desc, func, select

from stock_db.models import (
    BrokerSessionStatus,
    LiveAsset,
    LiveOrder,
    LivePosition,
    LiveTrade,
    OrderPreview,
    PaperAccount,
    PaperAsset,
    PaperOrder,
    PaperPosition,
    PaperTrade,
)
from stock_db.repositories.base import BaseRepository


class PaperAccountRepository(BaseRepository[PaperAccount]):
    model = PaperAccount

    def default(self) -> PaperAccount | None:
        stmt = select(PaperAccount).order_by(PaperAccount.id).limit(1)
        return self.session.scalar(stmt)

    def get_or_create_default(self) -> PaperAccount:
        account = self.default()
        if account is None:
            account = PaperAccount(account_name="default")
            self.session.add(account)
            self.session.flush()
        return account


class PaperOrderRepository(BaseRepository[PaperOrder]):
    model = PaperOrder

    def recent(self, limit: int = 100) -> list[PaperOrder]:
        stmt = select(PaperOrder).order_by(desc(PaperOrder.created_at)).limit(limit)
        return list(self.session.scalars(stmt).all())

    def count_since(self, since: datetime) -> int:
        stmt = select(PaperOrder).where(PaperOrder.created_at >= since)
        return int(self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)


class PaperTradeRepository(BaseRepository[PaperTrade]):
    model = PaperTrade

    def recent(self, limit: int = 100) -> list[PaperTrade]:
        stmt = select(PaperTrade).order_by(desc(PaperTrade.trade_time)).limit(limit)
        return list(self.session.scalars(stmt).all())


class PaperPositionRepository(BaseRepository[PaperPosition]):
    model = PaperPosition

    def for_account(self, account_id: int) -> list[PaperPosition]:
        stmt = select(PaperPosition).where(PaperPosition.account_id == account_id)
        return list(self.session.scalars(stmt).all())

    def get(self, account_id: int, symbol: str) -> PaperPosition | None:  # type: ignore[override]
        return self.session.scalar(
            select(PaperPosition).where(
                PaperPosition.account_id == account_id,
                PaperPosition.symbol == symbol,
            )
        )


class PaperAssetRepository(BaseRepository[PaperAsset]):
    model = PaperAsset

    def recent(self, limit: int = 30) -> list[PaperAsset]:
        stmt = select(PaperAsset).order_by(desc(PaperAsset.snapshot_time)).limit(limit)
        return list(self.session.scalars(stmt).all())


class OrderPreviewRepository(BaseRepository[OrderPreview]):
    model = OrderPreview

    def recent(self, limit: int = 50) -> list[OrderPreview]:
        stmt = select(OrderPreview).order_by(desc(OrderPreview.created_at)).limit(limit)
        return list(self.session.scalars(stmt).all())


class LiveOrderRepository(BaseRepository[LiveOrder]):
    model = LiveOrder

    def recent(self, limit: int = 100) -> list[LiveOrder]:
        stmt = select(LiveOrder).order_by(desc(LiveOrder.created_at)).limit(limit)
        return list(self.session.scalars(stmt).all())


class LiveTradeRepository(BaseRepository[LiveTrade]):
    model = LiveTrade

    def recent(self, limit: int = 100) -> list[LiveTrade]:
        stmt = select(LiveTrade).order_by(desc(LiveTrade.trade_time)).limit(limit)
        return list(self.session.scalars(stmt).all())


class LivePositionRepository(BaseRepository[LivePosition]):
    model = LivePosition

    def get(self, symbol: str) -> LivePosition | None:  # type: ignore[override]
        return self.session.scalar(select(LivePosition).where(LivePosition.symbol == symbol))

    def all_positions(self) -> list[LivePosition]:
        stmt = select(LivePosition).order_by(desc(LivePosition.updated_at))
        return list(self.session.scalars(stmt).all())


class LiveAssetRepository(BaseRepository[LiveAsset]):
    model = LiveAsset

    def recent(self, limit: int = 30) -> list[LiveAsset]:
        stmt = select(LiveAsset).order_by(desc(LiveAsset.snapshot_time)).limit(limit)
        return list(self.session.scalars(stmt).all())


class BrokerStatusRepository(BaseRepository[BrokerSessionStatus]):
    model = BrokerSessionStatus

    def recent(self, limit: int = 20) -> list[BrokerSessionStatus]:
        stmt = select(BrokerSessionStatus).order_by(desc(BrokerSessionStatus.created_at)).limit(limit)
        return list(self.session.scalars(stmt).all())
