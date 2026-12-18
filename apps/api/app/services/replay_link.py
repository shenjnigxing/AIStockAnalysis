"""Deprecated shim.

Replay entries are written through the replay record repository:
uow.replay_records.append(...).
"""

from stock_db.repositories.replay import ReplayRecordRepository

__all__ = ["ReplayRecordRepository"]
