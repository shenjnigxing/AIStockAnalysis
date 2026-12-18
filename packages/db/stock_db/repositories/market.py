"""Market data repositories."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import desc, func, select

from stock_db.models import (
    DailyBar,
    EventFeed,
    MinuteBar,
    RealtimeQuote,
    StockMaster,
    TradingCalendar,
)
from stock_db.repositories.base import BaseRepository


class StockMasterRepository(BaseRepository[StockMaster]):
    model = StockMaster

    def upsert(self, rows: list[dict]) -> int:
        """Insert or update securities master rows; returns the row count."""
        count = 0
        for row in rows:
            existing = self.session.scalar(
                select(StockMaster).where(StockMaster.symbol == row["symbol"])
            )
            if existing is None:
                self.session.add(StockMaster(**row))
            else:
                existing.name = row.get("name", existing.name)
                existing.market = row.get("market", existing.market)
                existing.is_active = row.get("is_active", True)
            count += 1
        return count

    def names_by_symbols(self, symbols: list[str]) -> dict[str, str]:
        """Return display names for the requested security symbols."""
        if not symbols:
            return {}
        stmt = select(StockMaster).where(StockMaster.symbol.in_(symbols))
        return {
            row.symbol: row.name
            for row in self.session.scalars(stmt).all()
            if row.name
        }

    def active_symbols(self, limit: int | None = None) -> list[str]:
        stmt = select(StockMaster.symbol).where(StockMaster.is_active.is_(True))
        if limit is not None:
            stmt = stmt.limit(limit)
        return [str(symbol) for symbol in self.session.scalars(stmt).all()]

    def count_active(self) -> int:
        return self.count(is_active=True)


class TradingCalendarRepository(BaseRepository[TradingCalendar]):
    model = TradingCalendar

    def is_open(self, trade_date: date) -> bool | None:
        row = self.session.scalar(
            select(TradingCalendar).where(TradingCalendar.trade_date == trade_date)
        )
        if row is None:
            return None
        return bool(row.is_open)

    def open_dates_between(self, start_date: date, end_date: date) -> set[date]:
        """Return known exchange-open dates in an inclusive interval."""
        stmt = select(TradingCalendar.trade_date).where(
            TradingCalendar.trade_date >= start_date,
            TradingCalendar.trade_date <= end_date,
            TradingCalendar.is_open.is_(True),
        )
        return set(self.session.scalars(stmt).all())

    def upsert(self, rows: list[dict]) -> int:
        count = 0
        for row in rows:
            existing = self.session.scalar(
                select(TradingCalendar).where(TradingCalendar.trade_date == row["trade_date"])
            )
            if existing is None:
                self.session.add(TradingCalendar(**row))
            else:
                existing.is_open = row.get("is_open", True)
            count += 1
        return count


class EventFeedRepository(BaseRepository[EventFeed]):
    model = EventFeed

    def for_symbols(self, symbols: list[str], limit: int = 500) -> list[EventFeed]:
        if not symbols:
            return []
        stmt = (
            select(EventFeed)
            .where(EventFeed.symbol.in_(symbols))
            .order_by(desc(EventFeed.event_date))
            .limit(limit)
        )
        return list(self.session.scalars(stmt).all())

    def for_symbols_as_of(
        self, symbols: list[str], available_as_of: datetime, limit: int = 500
    ) -> list[EventFeed]:
        """Return only events with explicit publication timestamps at/before cutoff."""
        if not symbols:
            return []
        stmt = (
            select(EventFeed)
            .where(
                EventFeed.symbol.in_(symbols),
                EventFeed.published_at.is_not(None),
                EventFeed.published_at <= available_as_of,
            )
            .order_by(desc(EventFeed.published_at), desc(EventFeed.event_date))
            .limit(limit)
        )
        return list(self.session.scalars(stmt).all())


class DailyBarRepository(BaseRepository[DailyBar]):
    model = DailyBar

    def upsert(self, rows: list[dict]) -> int:
        count = 0
        for row in rows:
            existing = self.session.scalar(
                select(DailyBar).where(
                    DailyBar.symbol == row["symbol"],
                    DailyBar.trade_date == row["trade_date"],
                )
            )
            if existing is None:
                self.session.add(DailyBar(**row))
            else:
                existing.open = row["open"]
                existing.high = row["high"]
                existing.low = row["low"]
                existing.close = row["close"]
                existing.volume = row.get("volume", 0)
                existing.amount = row.get("amount", 0)
                existing.source_provider = row.get("source_provider", "unknown")
                existing.upstream_provider = row.get("upstream_provider", "unknown")
                existing.adjustment_basis = row.get("adjustment_basis", existing.adjustment_basis)
                existing.ingested_at = row.get("ingested_at", existing.ingested_at)
                existing.is_suspended = row.get("is_suspended", existing.is_suspended)
                existing.limit_up_price = row.get("limit_up_price", existing.limit_up_price)
                existing.limit_down_price = row.get("limit_down_price", existing.limit_down_price)
                existing.limit_rule_source = row.get("limit_rule_source", existing.limit_rule_source)
                existing.limit_rule_version = row.get("limit_rule_version", existing.limit_rule_version)
            count += 1
        return count

    def recent(self, symbol: str, provider: str, limit: int = 20) -> list[DailyBar]:
        stmt = (
            select(DailyBar)
            .where(DailyBar.symbol == symbol, DailyBar.source_provider == provider)
            .order_by(desc(DailyBar.trade_date))
            .limit(limit)
        )
        return list(self.session.scalars(stmt).all())

    def between(
        self,
        symbol: str,
        provider: str,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> list[DailyBar]:
        stmt = select(DailyBar).where(
            DailyBar.symbol == symbol, DailyBar.source_provider == provider
        )
        if start_date is not None:
            stmt = stmt.where(DailyBar.trade_date >= start_date)
        if end_date is not None:
            stmt = stmt.where(DailyBar.trade_date <= end_date)
        stmt = stmt.order_by(DailyBar.trade_date)
        return list(self.session.scalars(stmt).all())

    def count_for(self, symbol: str, provider: str) -> int:
        stmt = select(DailyBar).where(
            DailyBar.symbol == symbol, DailyBar.source_provider == provider
        )
        return int(self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)


class MinuteBarRepository(BaseRepository[MinuteBar]):
    model = MinuteBar

    def upsert(self, rows: list[dict]) -> int:
        count = 0
        for row in rows:
            existing = self.session.scalar(
                select(MinuteBar).where(
                    MinuteBar.symbol == row["symbol"],
                    MinuteBar.bar_time == row["bar_time"],
                )
            )
            if existing is None:
                self.session.add(MinuteBar(**row))
            else:
                existing.open = row["open"]
                existing.high = row["high"]
                existing.low = row["low"]
                existing.close = row["close"]
                existing.volume = row.get("volume", 0)
                existing.amount = row.get("amount", 0)
                existing.source_provider = row.get("source_provider", "unknown")
                existing.upstream_provider = row.get("upstream_provider", "unknown")
            count += 1
        return count



    def recent(self, symbol: str, provider: str, limit: int = 2000) -> list[MinuteBar]:
        """Return the latest minute bars in chronological order."""
        stmt = (
            select(MinuteBar)
            .where(MinuteBar.symbol == symbol, MinuteBar.source_provider == provider)
            .order_by(desc(MinuteBar.bar_time))
            .limit(limit)
        )
        rows = list(self.session.scalars(stmt).all())
        rows.reverse()
        return rows


class RealtimeQuoteRepository(BaseRepository[RealtimeQuote]):
    model = RealtimeQuote

    def upsert(self, rows: list[dict]) -> int:
        count = 0
        for row in rows:
            existing = self.session.scalar(
                select(RealtimeQuote).where(
                    RealtimeQuote.symbol == row["symbol"],
                    RealtimeQuote.quote_time == row["quote_time"],
                )
            )
            if existing is None:
                self.session.add(RealtimeQuote(**row))
            else:
                existing.price = row["price"]
                existing.change_pct = row.get("change_pct", 0)
                existing.volume = row.get("volume", 0)
                existing.amount = row.get("amount", 0)
                existing.source_provider = row.get("source_provider", "unknown")
                existing.upstream_provider = row.get("upstream_provider", "unknown")
            count += 1
        return count

    def latest_by_symbol(self, symbols: list[str], provider: str) -> dict[str, RealtimeQuote]:
        if not symbols:
            return {}
        stmt = (
            select(RealtimeQuote)
            .where(
                RealtimeQuote.symbol.in_(symbols),
                RealtimeQuote.source_provider == provider,
            )
            .order_by(desc(RealtimeQuote.quote_time))
        )
        latest: dict[str, RealtimeQuote] = {}
        for row in self.session.scalars(stmt).all():
            if row.symbol not in latest:
                latest[row.symbol] = row
        return latest

    def latest_all(self, provider: str, limit: int = 2000) -> list[RealtimeQuote]:
        stmt = (
            select(RealtimeQuote)
            .where(RealtimeQuote.source_provider == provider)
            .order_by(desc(RealtimeQuote.quote_time))
            .limit(limit)
        )
        return list(self.session.scalars(stmt).all())
