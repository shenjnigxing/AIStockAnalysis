from datetime import date, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from stock_db.base import Base
from stock_db.models import SecurityPITSnapshot, StockMaster
from stock_db.repositories.pit_universe import SecurityPITSnapshotRepository
from stock_db.repositories.unit_of_work import UnitOfWork
from research_core.pit_universe import PITUniverseCoverageError, PITUniverseService


TRADE_DATE = date(2026, 12, 18)


def _snapshot(**overrides):
    values = {
        "symbol": "000001",
        "trade_date": TRADE_DATE,
        "security_name": "平安银行",
        "is_st": False,
        "industry_standard": "申万2021",
        "industry_code": "银行",
        "industry_name": "银行",
        "total_market_cap": 200_000_000_000.0,
        "float_market_cap": 180_000_000_000.0,
        "source_as_of_date": TRADE_DATE,
        "source_provider": "akshare",
        "upstream_provider": "eastmoney",
        "ingested_at": datetime(2026, 12, 18, 8, 0),
    }
    values.update(overrides)
    return values


def test_pit_coverage_fails_closed_without_historical_snapshot_even_if_master_exists():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(StockMaster(symbol="000001", name="平安银行", market="SZ", is_active=True))
        session.flush()
        report = PITUniverseService(UnitOfWork(session)).coverage(TRADE_DATE, ["000001"])
        assert report["status"] == "insufficient"
        assert report["missing_snapshot_symbols"] == ["000001"]
        with pytest.raises(PITUniverseCoverageError):
            PITUniverseService(UnitOfWork(session)).require_complete(TRADE_DATE, ["000001"])
    engine.dispose()


def test_pit_coverage_requires_all_point_in_time_fields_and_matching_as_of_date():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        repo = SecurityPITSnapshotRepository(session)
        repo.append([_snapshot(is_st=None, source_as_of_date=date(2026, 12, 17), industry_code="")])
        session.flush()
        report = PITUniverseService(UnitOfWork(session)).coverage(TRADE_DATE, ["000001"])
        assert report["status"] == "insufficient"
        missing_fields = set(report["incomplete_snapshots"][0]["missing_fields"])
        assert {"is_st", "industry_code", "source_as_of_date"}.issubset(missing_fields)
    engine.dispose()


def test_complete_pit_snapshot_is_accepted_for_its_exact_trading_date():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        SecurityPITSnapshotRepository(session).append([_snapshot()])
        session.flush()
        service = PITUniverseService(UnitOfWork(session))
        report = service.require_complete(TRADE_DATE, ["000001"])
        assert report["status"] == "complete"
        assert report["coverage_ratio"] == 1.0
    engine.dispose()


def test_pit_repository_is_append_only_and_identical_retries_are_idempotent():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        repo = SecurityPITSnapshotRepository(session)
        assert repo.append([_snapshot()]) == 1
        session.flush()
        assert repo.append([_snapshot()]) == 0
        with pytest.raises(ValueError, match="immutable PIT snapshot conflict"):
            repo.append([_snapshot(symbol="600000"), _snapshot(is_st=True)])
        assert not session.new
    engine.dispose()


def test_pit_coverage_rejects_float_market_cap_above_total_market_cap():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        SecurityPITSnapshotRepository(session).append([
            _snapshot(float_market_cap=220_000_000_000.0)
        ])
        session.flush()
        report = PITUniverseService(UnitOfWork(session)).coverage(TRADE_DATE, ["000001"])
        assert report["status"] == "insufficient"
        assert "float_market_cap_gt_total_market_cap" in report["incomplete_snapshots"][0]["missing_fields"]
    engine.dispose()
