"""Broker adapter abstraction.

The domain only ever talks to BrokerBase. The mock broker simulates a local
exchange and never reaches a real account. A real adapter must implement the
same eight methods before it can be enabled.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from stock_common.clock import utcnow
from stock_config.settings import settings


@dataclass
class BrokerOrderResult:
    status: str
    broker_order_id: str
    detail: dict = field(default_factory=dict)


class BrokerBase:
    """Interface every broker integration must implement."""

    provider: str = "base"

    def provider_name(self) -> str:
        return self.provider

    def capabilities(self) -> dict:
        return {
            "provider": self.provider_name(),
            "ready": False,
            "supports": {
                "preview_order": False,
                "place_order": False,
                "cancel_order": False,
                "query_assets": False,
                "query_positions": False,
                "query_orders": False,
                "query_trades": False,
            },
        }

    def preview_order(self, payload: dict) -> dict:
        raise NotImplementedError

    def place_order(self, payload: dict) -> BrokerOrderResult:
        raise NotImplementedError

    def cancel_order(self, broker_order_id: str) -> dict:
        raise NotImplementedError

    def query_assets(self) -> dict:
        raise NotImplementedError

    def query_positions(self) -> list[dict]:
        raise NotImplementedError

    def query_orders(self) -> list[dict]:
        raise NotImplementedError

    def query_trades(self) -> list[dict]:
        raise NotImplementedError

    def ping(self) -> dict:
        return {"status": "ok", "time": utcnow().isoformat()}


class MockBroker(BrokerBase):
    """Deterministic local simulation. It never submits a real order."""

    provider = "mock"

    def preview_order(self, payload: dict) -> dict:
        return {"status": "ok", "estimated_cost": round(payload["price"] * payload["quantity"], 2)}

    def place_order(self, payload: dict) -> BrokerOrderResult:
        # The mock exchange fills immediately at the requested price.
        return BrokerOrderResult(
            status="filled",
            broker_order_id=f"mock-{int(utcnow().timestamp() * 1000)}",
            detail={"payload": payload, "simulated": True},
        )

    def cancel_order(self, broker_order_id: str) -> dict:
        return {"status": "cancelled", "broker_order_id": broker_order_id}

    def query_assets(self) -> dict:
        return {"cash": 500000.0, "market_value": 200000.0, "total_assets": 700000.0}

    def query_positions(self) -> list[dict]:
        return [{"symbol": "600519", "quantity": 100, "avg_price": 1600.0}]

    def query_orders(self) -> list[dict]:
        return []

    def query_trades(self) -> list[dict]:
        return []

    def capabilities(self) -> dict:
        return {
            "provider": self.provider_name(),
            "ready": True,
            "supports": {
                "preview_order": True,
                "place_order": True,
                "cancel_order": True,
                "query_assets": True,
                "query_positions": True,
                "query_orders": True,
                "query_trades": True,
            },
            "note": "mock broker for local simulation; no real order is ever sent",
        }


class EastMoneyAdapter(BrokerBase):
    """Placeholder for a future East Money integration.

    No private broker protocol is implemented. The adapter reports that it is
    not ready so the risk engine can refuse live trading instead of failing
    halfway through.
    """

    provider = "eastmoney"

    def preview_order(self, payload: dict) -> dict:
        return {"status": "not_implemented", "message": "eastmoney adapter placeholder"}

    def place_order(self, payload: dict) -> BrokerOrderResult:
        return BrokerOrderResult(
            status="rejected", broker_order_id="N/A", detail={"reason": "not_implemented"}
        )

    def cancel_order(self, broker_order_id: str) -> dict:
        return {"status": "not_implemented", "broker_order_id": broker_order_id}

    def query_assets(self) -> dict:
        return {"status": "not_implemented"}

    def query_positions(self) -> list[dict]:
        return []

    def query_orders(self) -> list[dict]:
        return []

    def query_trades(self) -> list[dict]:
        return []

    def capabilities(self) -> dict:
        return {
            "provider": self.provider_name(),
            "ready": False,
            "supports": {
                "preview_order": True,
                "place_order": False,
                "cancel_order": False,
                "query_assets": False,
                "query_positions": False,
                "query_orders": False,
                "query_trades": False,
            },
            "required_fields": ["broker account", "session token", "signature config"],
            "note": "skeleton only, no private protocol implemented",
        }


def get_broker(provider: str | None = None) -> BrokerBase:
    """Return the configured broker adapter."""
    target = (provider or settings.broker_provider).lower().strip()
    if target == "eastmoney":
        return EastMoneyAdapter()
    return MockBroker()
