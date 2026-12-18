from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import risk_core.risk as risk_module
import broker_adapter_core.live_trading as live_trading_module
from stock_db.base import Base
from stock_db.repositories.unit_of_work import UnitOfWork
from broker_adapter_core.live_trading import LiveTradingService


class _FakeBroker:
    def __init__(self):
        self.preview_calls = 0
        self.place_calls = 0

    def preview_order(self, payload):
        self.preview_calls += 1
        return {"status": "previewed"}

    def place_order(self, payload):
        self.place_calls += 1
        return SimpleNamespace(status="accepted", broker_order_id="test-broker-order")


def _service(monkeypatch, session, broker):
    monkeypatch.setattr(
        risk_module,
        "settings",
        SimpleNamespace(require_manual_ack=True, trading_session_enabled=False),
    )
    monkeypatch.setattr(live_trading_module, "get_broker", lambda: broker)
    return LiveTradingService(UnitOfWork(session))


def test_live_order_without_manual_ack_is_parked_before_broker_submission(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    broker = _FakeBroker()
    with Session(engine) as session:
        service = _service(monkeypatch, session, broker)
        order = service.place(
            symbol="000001",
            side="buy",
            price=10.0,
            quantity=100,
            recommendation_level="A",
            manual_ack=False,
        )
        assert order.status == "previewed"
        assert broker.preview_calls == 1
        assert broker.place_calls == 0
    engine.dispose()


def test_live_order_with_manual_ack_can_reach_mock_broker(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    broker = _FakeBroker()
    with Session(engine) as session:
        service = _service(monkeypatch, session, broker)
        order = service.place(
            symbol="000001",
            side="buy",
            price=10.0,
            quantity=100,
            recommendation_level="A",
            manual_ack=True,
        )
        assert order.status == "accepted"
        assert broker.preview_calls == 1
        assert broker.place_calls == 1
    engine.dispose()
