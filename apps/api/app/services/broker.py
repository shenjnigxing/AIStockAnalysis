"""Deprecated shim: use broker_adapter_core.broker directly."""

from broker_adapter_core.broker import (
    BrokerBase,
    BrokerOrderResult,
    EastMoneyAdapter,
    MockBroker,
    get_broker,
)

__all__ = [
    "BrokerBase",
    "BrokerOrderResult",
    "EastMoneyAdapter",
    "MockBroker",
    "get_broker",
]
