"""Point-in-time adapter from persisted daily bars to strategy signals.

The adapter deliberately exposes only bars through the signal date. Strategies
that require event, fund-flow, VWAP or other external evidence remain
unavailable until those fields are supplied from a point-in-time snapshot.
"""
from __future__ import annotations

from typing import Mapping, Sequence

from strategy_core.strategy_engine import StrategyRegistry, StrategySignalResult


UNAVAILABLE_STRATEGY_REASONS = {
    "vwap_reversion": "缺少按交易日快照保存的 VWAP 数据",
    "main_fund_inflow": "缺少按交易日快照保存的主力资金净流入数据",
    "event_catalyst": "缺少按发布时间和交易日保存的事件数据",
    "lhb_resonance": "缺少按交易日快照保存的龙虎榜数据",
    "large_order_netbuy": "缺少按交易日快照保存的大单资金数据",
    "buyback_support": "缺少按交易日快照保存的回购/业绩数据",
}


class StrategyBacktestEvaluator:
    """Evaluate one registered strategy using only point-in-time daily bars."""

    version = "strategy-registry-bars-v1"

    def __init__(self, registry: StrategyRegistry | None = None) -> None:
        self.registry = registry or StrategyRegistry()

    def validate_strategy(self, strategy_key: str) -> None:
        if self.registry.get(strategy_key) is None:
            raise ValueError(f"未知策略：{strategy_key}")
        unavailable_reason = UNAVAILABLE_STRATEGY_REASONS.get(strategy_key)
        if unavailable_reason:
            raise ValueError(f"策略 {strategy_key} 暂不可用于历史回测：{unavailable_reason}")

    def evaluate(
        self,
        symbol: str,
        strategy_key: str,
        bars: Sequence,
        index: int,
        market_state: str = "neutral",
        parameters: Mapping[str, object] | None = None,
    ) -> StrategySignalResult:
        self.validate_strategy(strategy_key)
        supplied_parameters = dict(parameters or {})
        unsupported_parameters = set(supplied_parameters) - {"hit_threshold"}
        if unsupported_parameters:
            raise ValueError(
                "当前策略回测适配器不支持参数：" + ", ".join(sorted(unsupported_parameters))
            )
        if index < 20 or index >= len(bars):
            raise ValueError("策略信号索引无效或历史预热不足")
        visible_bars = bars[: index + 1]
        current = visible_bars[-1]
        previous_close = float(visible_bars[-2].close)
        close = float(current.close)
        quote = {
            "price": close,
            "close": close,
            "open": float(current.open),
            "high": float(current.high),
            "low": float(current.low),
            "prev_close": previous_close,
            "change_pct": (close - previous_close) / max(previous_close, 1e-9) * 100.0,
            "volume": float(current.volume or 0),
            "amount": float(current.amount or 0),
        }
        context = {
            "daily_bars": [
                {
                    "trade_date": item.trade_date.isoformat(),
                    "open": float(item.open),
                    "high": float(item.high),
                    "low": float(item.low),
                    "close": float(item.close),
                    "volume": float(item.volume or 0),
                    "amount": float(item.amount or 0),
                }
                for item in visible_bars
            ],
            "quote": quote,
            "market_state": market_state,
            "strategy_params": supplied_parameters,
        }
        results = self.registry.evaluate(symbol, [strategy_key], context)
        if len(results) != 1:
            raise ValueError(f"策略 {strategy_key} 未返回唯一信号")
        return results[0]
