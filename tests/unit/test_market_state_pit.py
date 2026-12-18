from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from research_core.market_state import MarketStateCoverageError, MarketStatePITService
from stock_db.base import Base
from stock_db.repositories.market_state import MarketStateSnapshotRepository
from stock_db.repositories.unit_of_work import UnitOfWork


TRADE_DATE = date(2026, 12, 17)
PUBLISHED_AT = datetime(2026, 12, 17, 15, 30)


def _snapshot(**overrides):
    values = {
        "trade_date": TRADE_DATE,
        "market_state": "bullish",
        "benchmark_symbol": "000300",
        "index_return_pct": 0.85,
        "advances": 3200,
        "declines": 1800,
        "unchanged": 120,
        "total_amount": 1_800_000_000_000.0,
        "volatility_pct": 1.25,
        "source_as_of_at": datetime(2026, 12, 17, 15, 0),
        "published_at": PUBLISHED_AT,
        "source_provider": "akshare",
        "upstream_provider": "eastmoney",
        "evidence_sha256": "a" * 64,
    }
    values.update(overrides)
    return values


def _session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return engine, Session(engine)


def test_market_state_repository_is_append_only_and_idempotent():
    engine, session = _session()
    try:
        repository = MarketStateSnapshotRepository(session)
        assert repository.append([_snapshot()]) == 1
        session.flush()
        assert repository.append([_snapshot()]) == 0
        with pytest.raises(ValueError, match="immutable market-state snapshot conflict"):
            repository.append([_snapshot(market_state="weak")])
        assert repository.by_trade_date(TRADE_DATE).market_state == "bullish"
    finally:
        session.close()
        engine.dispose()


@pytest.mark.parametrize(
    "overrides",
    [
        {"market_state": "unknown"},
        {"source_provider": "unknown"},
        {"evidence_sha256": "not-a-hash"},
        {"advances": -1},
        {"total_amount": float("nan")},
        {"volatility_pct": -0.1},
        {"source_as_of_at": PUBLISHED_AT + timedelta(minutes=1)},
        {"published_at": datetime(2026, 12, 17, 15, 30, tzinfo=__import__("datetime").timezone.utc)},
    ],
)
def test_market_state_repository_rejects_incomplete_or_invalid_evidence(overrides):
    engine, session = _session()
    try:
        with pytest.raises(ValueError):
            MarketStateSnapshotRepository(session).append([_snapshot(**overrides)])
    finally:
        session.close()
        engine.dispose()


def test_market_state_pit_service_rejects_snapshot_published_after_decision_cutoff():
    engine, session = _session()
    try:
        repository = MarketStateSnapshotRepository(session)
        repository.append([_snapshot()])
        session.flush()
        service = MarketStatePITService(UnitOfWork(session))
        cutoff = datetime(2026, 12, 17, 15, 20)
        report = service.coverage({TRADE_DATE: cutoff})
        assert report["status"] == "insufficient"
        assert report["not_yet_published"] == [TRADE_DATE.isoformat()]
        with pytest.raises(MarketStateCoverageError):
            service.require_for_dates({TRADE_DATE: cutoff})
    finally:
        session.close()
        engine.dispose()


def test_market_state_pit_service_returns_only_published_snapshot():
    engine, session = _session()
    try:
        MarketStateSnapshotRepository(session).append([_snapshot()])
        session.flush()
        service = MarketStatePITService(UnitOfWork(session))
        result = service.require_for_dates(
            {TRADE_DATE: datetime(2026, 12, 17, 15, 31)}
        )
        assert result[TRADE_DATE].market_state == "bullish"
        assert result[TRADE_DATE].published_at == PUBLISHED_AT
    finally:
        session.close()
        engine.dispose()


def test_market_state_pit_service_fails_closed_for_missing_trading_date():
    engine, session = _session()
    try:
        service = MarketStatePITService(UnitOfWork(session))
        report = service.coverage(
            {TRADE_DATE: datetime(2026, 12, 17, 16, 0)}
        )
        assert report["status"] == "insufficient"
        assert report["missing_trade_dates"] == [TRADE_DATE.isoformat()]
    finally:
        session.close()
        engine.dispose()
