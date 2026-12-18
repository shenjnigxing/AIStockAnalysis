"""API-to-database integration tests for market data synchronization.

These tests exercise the same FastAPI routes used by the web app, while
replacing only the external AkShare boundary. They verify that fallback
upstream provenance survives the service and persistence layers.
"""
from __future__ import annotations

from datetime import date, datetime
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_uow
from app.api.routes.data import router as data_router
from app.api.routes.recommendation import router as recommendation_router
from data_ingest.data_sync import DataSyncService
from research_core.pipeline import ResearchPipelineService
from stock_db.base import Base
from stock_db.models import (
    DailyBar,
    MinuteBar,
    RealtimeQuote,
    RecommendationResult,
    RecommendationRun,
    StockMaster,
)
from stock_db.repositories.unit_of_work import UnitOfWork


class FakeFallbackAdapter:
    provider_name = "akshare"
    upstream_usage = {
        "daily": "sina",
        "realtime": "sina",
        "minute": "sina",
    }

    def fetch_daily_bars(self, symbol: str, start_date: date, end_date: date):
        if symbol == "000001":
            raise RuntimeError("simulated upstream outage")
        return [{
            "symbol": symbol,
            "trade_date": date(2026, 12, 17),
            "open": 100.0,
            "high": 105.0,
            "low": 99.0,
            "close": 103.0,
            "volume": 1000.0,
            "amount": 103000.0,
        }]

    def fetch_realtime_quotes(self, symbols: list[str]):
        return [{
            "symbol": symbol,
            "quote_time": datetime(2026, 12, 18, 2, 20, 0),
            "price": 103.5,
            "change_pct": 0.5,
            "volume": 1200.0,
            "amount": 124200.0,
        } for symbol in symbols]

    def fetch_minute_bars(self, symbol: str, start_time: datetime, end_time: datetime):
        return [{
            "symbol": symbol,
            "bar_time": datetime(2026, 12, 18, 2, 20, 0),
            "open": 103.0,
            "high": 104.0,
            "low": 102.5,
            "close": 103.5,
            "volume": 100.0,
            "amount": 10350.0,
        }]


@pytest.fixture()
def api_client(monkeypatch: pytest.MonkeyPatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_uow():
        session = session_factory()
        try:
            yield UnitOfWork.for_session(session)
        finally:
            session.close()

    monkeypatch.setattr(
        DataSyncService,
        "_build_adapter",
        staticmethod(lambda: FakeFallbackAdapter()),
    )
    app = FastAPI()
    app.include_router(data_router, prefix="/api/data")
    app.include_router(recommendation_router, prefix="/api/recommendation")
    app.dependency_overrides[get_uow] = override_uow

    with TestClient(app) as client:
        yield client, session_factory

    engine.dispose()


def test_sync_routes_persist_actual_fallback_source_provider(api_client) -> None:
    client, session_factory = api_client

    daily_response = client.post(
        "/api/data/sync/daily",
        json={
            "symbols": ["600519"],
            "start_date": "2026-12-17",
            "end_date": "2026-12-17",
        },
    )
    assert daily_response.status_code == 200
    daily_job = daily_response.json()
    assert daily_job["status"] == "completed"
    assert daily_job["result"]["source_provider"] == "akshare"
    assert daily_job["result"]["upstream_provider"] == "sina"
    assert daily_job["result"]["upstream_by_symbol"] == {"600519": "sina"}

    realtime_response = client.post(
        "/api/data/sync/realtime",
        json={"symbols": ["600519"]},
    )
    assert realtime_response.status_code == 200
    realtime_job = realtime_response.json()
    assert realtime_job["result"]["source_provider"] == "akshare"
    assert realtime_job["result"]["upstream_provider"] == "sina"

    minute_response = client.post(
        "/api/data/sync/minute",
        json={
            "symbols": ["600519"],
            "start_time": "2026-12-18T02:20:00",
            "end_time": "2026-12-18T02:20:00",
        },
    )
    assert minute_response.status_code == 200
    minute_job = minute_response.json()
    assert minute_job["result"]["source_provider"] == "akshare"
    assert minute_job["result"]["upstream_provider"] == "sina"
    assert minute_job["result"]["upstream_by_symbol"] == {"600519": "sina"}

    with session_factory() as session:
        daily = session.scalar(select(DailyBar).where(DailyBar.symbol == "600519"))
        quote = session.scalar(select(RealtimeQuote).where(RealtimeQuote.symbol == "600519"))
        minute = session.scalar(select(MinuteBar).where(MinuteBar.symbol == "600519"))

        assert daily is not None and daily.source_provider == "akshare"
        assert daily.upstream_provider == "sina"
        assert quote is not None and quote.source_provider == "akshare"
        assert quote.upstream_provider == "sina"
        assert minute is not None and minute.source_provider == "akshare"
        assert minute.upstream_provider == "sina"



def test_daily_sync_reports_partial_when_one_symbol_fails(api_client) -> None:
    client, session_factory = api_client
    response = client.post(
        "/api/data/sync/daily",
        json={
            "symbols": ["600519", "000001"],
            "start_date": "2026-12-17",
            "end_date": "2026-12-17",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "partial"
    assert payload["result"]["failed_symbols"] == ["000001"]
    assert payload["result"]["source_provider"] == "akshare"

    with session_factory() as session:
        persisted = session.scalar(select(DailyBar).where(DailyBar.symbol == "600519"))
        missing = session.scalar(select(DailyBar).where(DailyBar.symbol == "000001"))
        assert persisted is not None
        assert persisted.source_provider == "akshare"
        assert persisted.upstream_provider == "sina"
        assert missing is None



def test_research_pipeline_accepts_partial_daily_sync(api_client, monkeypatch) -> None:
    _, session_factory = api_client
    with session_factory() as session:
        service = ResearchPipelineService(UnitOfWork.for_session(session))
        service.universe = ["600519"]
        service.sync.sync_daily = lambda **_: SimpleNamespace(
            id=77,
            status="partial",
            error_message="",
            result_json=json.dumps({
                "rows": 33,
                "symbols": 2,
                "failed_symbols": ["000001"],
                "upstream_provider": "sina",
                "upstream_providers": ["sina"],
            }),
        )

        detail, metrics = service._sync_daily()

        assert "1 只失败" in detail
        assert metrics["rows"] == 33
        assert metrics["failed_symbols"] == ["000001"]
        assert metrics["upstream"] == "sina"



def test_recommendation_api_includes_stock_name_and_explanation_fields(api_client) -> None:
    client, session_factory = api_client
    with session_factory() as session:
        run = RecommendationRun(status="completed", market_state="neutral")
        session.add(run)
        session.flush()
        session.add(StockMaster(
            symbol="600519",
            name="贵州茅台",
            market="sh",
            is_active=True,
        ))
        session.add(RecommendationResult(
            recommendation_run_id=run.id,
            symbol="600519",
            final_rank=1,
            recommendation_level="A",
            total_score=86.5,
            quant_score=88.5,
            risk_score=2.0,
            llm_score_adjustment=0.0,
            hit_strategies='["momentum"]',
            reasons='["趋势结构保持完整", "多策略信号共振"]',
            llm_explanation="趋势与量价结构相互验证。",
            counter_arguments='["注意短期波动"]',
            risk_tags='["high_volatility"]',
            action_suggestion="execute_with_caution",
            confidence_level=0.82,
        ))
        session.commit()

    response = client.get("/api/recommendation/top?limit=20")
    assert response.status_code == 200
    payload = response.json()
    assert payload["count"] == 1
    item = payload["items"][0]
    assert item["symbol"] == "600519"
    assert item["name"] == "贵州茅台"
    assert item["reasons"] == ["趋势结构保持完整", "多策略信号共振"]
    assert item["llm_explanation"] == "趋势与量价结构相互验证。"
    assert item["counter_arguments"] == ["注意短期波动"]
    assert item["risk_tags"] == ["high_volatility"]
