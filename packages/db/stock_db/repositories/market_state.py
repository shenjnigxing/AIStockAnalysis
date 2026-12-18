"""Append-only repository for point-in-time daily market-state evidence."""

from __future__ import annotations

import math
from datetime import date, datetime

from sqlalchemy import select

from stock_db.models import MarketStateSnapshot


class MarketStateSnapshotRepository:
    """Persist one immutable, auditable market-state record per trading date."""

    _IMMUTABLE_FIELDS = (
        "market_state",
        "benchmark_symbol",
        "index_return_pct",
        "advances",
        "declines",
        "unchanged",
        "total_amount",
        "volatility_pct",
        "source_as_of_at",
        "published_at",
        "source_provider",
        "upstream_provider",
        "evidence_sha256",
    )
    _VALID_STATES = {"bullish", "neutral", "weak", "panic"}

    def __init__(self, session) -> None:
        self.session = session

    def by_trade_date(self, trade_date: date) -> MarketStateSnapshot | None:
        return self.session.scalar(
            select(MarketStateSnapshot).where(
                MarketStateSnapshot.trade_date == trade_date
            )
        )

    def for_date_as_of(
        self, trade_date: date, available_as_of: datetime
    ) -> MarketStateSnapshot | None:
        """Return a snapshot only if its publication time was known by cutoff."""
        return self.session.scalar(
            select(MarketStateSnapshot).where(
                MarketStateSnapshot.trade_date == trade_date,
                MarketStateSnapshot.published_at <= available_as_of,
            )
        )

    @classmethod
    def _validate(cls, values: dict) -> None:
        trade_date = values.get("trade_date")
        if type(trade_date) is not date:
            raise ValueError("market-state snapshot requires date-only trade_date")
        if values.get("market_state") not in cls._VALID_STATES:
            raise ValueError("market_state must be bullish, neutral, weak or panic")
        if not str(values.get("benchmark_symbol") or "").strip():
            raise ValueError("market-state snapshot requires benchmark_symbol")
        for field in ("source_as_of_at", "published_at"):
            value = values.get(field)
            if not isinstance(value, datetime):
                raise ValueError(f"market-state snapshot requires {field}")
            if value.tzinfo is not None:
                raise ValueError(f"{field} must be naive UTC to match database timestamp convention")
        if values["source_as_of_at"] > values["published_at"]:
            raise ValueError("source_as_of_at cannot be later than published_at")
        if values.get("source_provider") in (None, "", "unknown"):
            raise ValueError("market-state snapshot requires source_provider")
        if values.get("upstream_provider") in (None, "", "unknown"):
            raise ValueError("market-state snapshot requires upstream_provider")
        digest = str(values.get("evidence_sha256") or "")
        if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest.lower()):
            raise ValueError("evidence_sha256 must be a 64-character SHA-256 hex digest")
        for field in ("index_return_pct", "total_amount", "volatility_pct"):
            value = values.get(field)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                raise ValueError(f"{field} must be a finite number")
        if float(values["total_amount"]) < 0 or float(values["volatility_pct"]) < 0:
            raise ValueError("total_amount and volatility_pct cannot be negative")
        breadth = [values.get(field) for field in ("advances", "declines", "unchanged")]
        if any(type(value) is not int or value < 0 for value in breadth):
            raise ValueError("advances, declines and unchanged must be non-negative integers")
        if sum(breadth) <= 0:
            raise ValueError("market breadth must contain at least one security")

    def append(self, rows: list[dict]) -> int:
        """Append immutable daily evidence; identical retries are idempotent."""
        pending: dict[date, dict] = {}
        for values in rows:
            self._validate(values)
            trade_date = values["trade_date"]
            existing = self.by_trade_date(trade_date)
            prior = existing or pending.get(trade_date)
            if prior is not None:
                conflicts = [
                    field
                    for field in self._IMMUTABLE_FIELDS
                    if (
                        prior.get(field)
                        if isinstance(prior, dict)
                        else getattr(prior, field)
                    ) != values.get(field)
                ]
                if conflicts:
                    raise ValueError(
                        f"immutable market-state snapshot conflict for {trade_date}: "
                        + ", ".join(conflicts)
                    )
                continue
            pending[trade_date] = values

        for values in pending.values():
            self.session.add(MarketStateSnapshot(**values))
        return len(pending)
