"""Deprecated shim: use strategy_core directly."""

from strategy_core.strategy_engine import (
    STRATEGY_SPECS,
    HeuristicStrategy,
    StrategyBase,
    StrategyRegistry,
    StrategySignalResult,
)
from strategy_core.strategy_service import StrategyService

__all__ = [
    "STRATEGY_SPECS",
    "HeuristicStrategy",
    "StrategyBase",
    "StrategyRegistry",
    "StrategyService",
    "StrategySignalResult",
]
