"""Append-only repository for point-in-time security universe snapshots."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select

from stock_db.models import SecurityPITSnapshot


class SecurityPITSnapshotRepository:
    """Store dated security facts without rewriting an existing historical row."""

    _IMMUTABLE_FIELDS = (
        "security_name",
        "is_st",
        "industry_standard",
        "industry_code",
        "industry_name",
        "total_market_cap",
        "float_market_cap",
        "source_as_of_date",
        "source_provider",
        "upstream_provider",
    )

    def __init__(self, session) -> None:
        self.session = session

    def for_date(
        self, trade_date: date, symbols: list[str] | None = None
    ) -> list[SecurityPITSnapshot]:
        stmt = select(SecurityPITSnapshot).where(
            SecurityPITSnapshot.trade_date == trade_date
        )
        if symbols is not None:
            if not symbols:
                return []
            stmt = stmt.where(SecurityPITSnapshot.symbol.in_(symbols))
        stmt = stmt.order_by(SecurityPITSnapshot.symbol)
        return list(self.session.scalars(stmt).all())

    def by_symbol_date(
        self, symbol: str, trade_date: date
    ) -> SecurityPITSnapshot | None:
        return self.session.scalar(
            select(SecurityPITSnapshot).where(
                SecurityPITSnapshot.symbol == symbol,
                SecurityPITSnapshot.trade_date == trade_date,
            )
        )

    def append(self, rows: list[dict]) -> int:
        """Append new facts atomically; identical duplicates are idempotent."""
        pending: dict[tuple[str, date], dict] = {}
        for values in rows:
            symbol = str(values.get("symbol") or "").strip()
            trade_date = values.get("trade_date")
            if not symbol or type(trade_date) is not date:
                raise ValueError("PIT snapshot requires a symbol and a date-only trade_date")
            key = (symbol, trade_date)
            existing = self.by_symbol_date(symbol, trade_date)
            prior = existing or pending.get(key)
            if prior is not None:
                conflicts = [
                    field for field in self._IMMUTABLE_FIELDS
                    if (prior.get(field) if isinstance(prior, dict) else getattr(prior, field)) != values.get(field)
                ]
                if conflicts:
                    raise ValueError(
                        f"immutable PIT snapshot conflict for {symbol} {trade_date}: "
                        + ", ".join(conflicts)
                    )
                continue
            pending[key] = values

        for values in pending.values():
            self.session.add(SecurityPITSnapshot(**values))
        return len(pending)
