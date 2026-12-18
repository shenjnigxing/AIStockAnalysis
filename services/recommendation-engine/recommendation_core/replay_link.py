"""Replay link helper.

Writes a replay entry for the current unit of work. The trade date is the
market trading day, not the machine's local date.
"""

from __future__ import annotations

from typing import Any

from stock_db.repositories.unit_of_work import UnitOfWork


def append_replay_record(
    uow: UnitOfWork,
    *,
    symbol: str,
    strategy_key: str,
    recommendation_level: str,
    source_type: str,
    payload: dict[str, Any],
) -> None:
    """Append a replay entry for the current market day."""
    uow.replay_records.append(
        symbol=symbol,
        strategy_key=strategy_key,
        recommendation_level=recommendation_level,
        source_type=source_type,
        payload=payload,
    )
