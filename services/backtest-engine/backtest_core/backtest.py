"""Backtest engine.

The engine only replays persisted daily bars from the active market data
provider. It never synthesises candles to pad a history, because a backtest
over invented data is worse than no backtest at all.
"""

from __future__ import annotations

from datetime import date, datetime
from hashlib import sha256
import json
import math
from statistics import mean
from types import SimpleNamespace
from typing import Callable

from stock_common.clock import utcnow
from stock_common.errors import ConflictError
from stock_common.json_utils import dumps_json, loads_json
from stock_config.settings import settings
from stock_db.models import (
    BacktestEquityCurve,
    BacktestJob,
    BacktestReport,
    BacktestTrade,
)
from stock_db.repositories.unit_of_work import UnitOfWork
from stock_logger.audit import write_audit

#: Default minimum is roughly three trading years; unit tests may inject a smaller threshold.
MIN_BARS = 756

#: Bump these values whenever their calculation or execution semantics change.
NORMALIZATION_VERSION = "daily-bars-v1"
STRATEGY_VERSION = "ma5-ma20-momentum-stop-v1"
COST_MODEL_VERSION = "cn-a-share-cost-v3-date-aware-stamp-and-impact"
DEFAULT_STAMP_TAX_RATE = 0.0005
STAMP_TAX_EFFECTIVE_DATE = date(2023, 8, 28)

#: Trading days per year, used for the annualised metrics.
TRADING_DAYS_PER_YEAR = 252


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _std(values: list[float]) -> float:
    if len(values) <= 1:
        return 0.0
    avg = mean(values)
    variance = sum((value - avg) ** 2 for value in values) / (len(values) - 1)
    return variance ** 0.5


def _snapshot_bar_rows(bars: list) -> tuple[list[dict], int]:
    """Return canonical bar values and the count of rows without ingestion time."""
    rows: list[dict] = []
    missing_ingestion_timestamp_count = 0
    for bar in bars:
        ingested_at = getattr(bar, "ingested_at", None)
        if ingested_at is None:
            missing_ingestion_timestamp_count += 1
        row = {
            "trade_date": bar.trade_date.isoformat(),
            "open": float(bar.open),
            "high": float(bar.high),
            "low": float(bar.low),
            "close": float(bar.close),
            "volume": float(bar.volume or 0),
            "amount": float(bar.amount or 0),
            "source_provider": str(getattr(bar, "source_provider", "unknown") or "unknown"),
            "upstream_provider": str(getattr(bar, "upstream_provider", "unknown") or "unknown"),
            "adjustment_basis": str(getattr(bar, "adjustment_basis", "unknown") or "unknown"),
            "ingested_at": ingested_at.isoformat() if ingested_at else None,
            "is_suspended": getattr(bar, "is_suspended", None),
            "limit_up_price": float(bar.limit_up_price) if getattr(bar, "limit_up_price", None) is not None else None,
            "limit_down_price": float(bar.limit_down_price) if getattr(bar, "limit_down_price", None) is not None else None,
            "limit_rule_source": str(getattr(bar, "limit_rule_source", "unknown") or "unknown"),
            "limit_rule_version": str(getattr(bar, "limit_rule_version", "unknown") or "unknown"),
        }
        if not all(math.isfinite(row[key]) for key in ("open", "high", "low", "close", "volume", "amount")):
            raise ConflictError("行情包含 NaN 或无穷值，拒绝创建研究快照。")
        rows.append(row)
    return rows, missing_ingestion_timestamp_count


def _bars_from_snapshot(snapshot_json: str, expected_sha256: str) -> list:
    """Verify and materialise the persisted snapshot, never mutable daily_bars."""
    actual_sha256 = sha256(snapshot_json.encode("utf-8")).hexdigest()
    if actual_sha256 != expected_sha256:
        raise ConflictError("研究数据快照哈希校验失败，拒绝运行回测。")
    payload = json.loads(snapshot_json)
    return [
        SimpleNamespace(
            trade_date=date.fromisoformat(row["trade_date"]),
            open=float(row["open"]),
            high=float(row["high"]),
            low=float(row["low"]),
            close=float(row["close"]),
            volume=float(row["volume"]),
            amount=float(row["amount"]),
            source_provider=row["source_provider"],
            upstream_provider=row["upstream_provider"],
            adjustment_basis=row["adjustment_basis"],
            ingested_at=datetime.fromisoformat(row["ingested_at"]) if row["ingested_at"] else None,
            is_suspended=row["is_suspended"],
            limit_up_price=float(row["limit_up_price"]) if row["limit_up_price"] is not None else None,
            limit_down_price=float(row["limit_down_price"]) if row["limit_down_price"] is not None else None,
            limit_rule_source=row["limit_rule_source"],
            limit_rule_version=row["limit_rule_version"],
        )
        for row in payload["bars"]
    ]


def _execution_block_reason(bar, side: str, trade_date: date, entry_date: date | None) -> str | None:
    """Fail closed when A-share execution restrictions are not evidenced."""
    if bar.is_suspended is None:
        return "suspension_status_unknown"
    if bar.is_suspended:
        return "suspended"
    if (
        bar.limit_up_price is None
        or bar.limit_down_price is None
        or bar.limit_rule_source == "unknown"
        or bar.limit_rule_version == "unknown"
    ):
        return "price_limit_rule_unknown"
    if side == "buy" and float(bar.open) >= float(bar.limit_up_price) - 1e-8:
        return "limit_up_unfillable"
    if side == "sell" and float(bar.open) <= float(bar.limit_down_price) + 1e-8:
        return "limit_down_unfillable"
    if side == "sell" and (entry_date is None or trade_date <= entry_date):
        return "t_plus_1_not_sellable"
    return None


def _market_impact_rate(
    order_notional: float,
    trailing_average_turnover: float,
    impact_bps: float,
    max_participation_rate: float,
) -> tuple[float | None, str | None]:
    """Estimate impact from only the preceding sessions' turnover."""
    if trailing_average_turnover <= 0 or not math.isfinite(trailing_average_turnover):
        return None, "liquidity_history_unknown"
    if order_notional <= 0 or not math.isfinite(order_notional):
        return None, "invalid_order_notional"
    if order_notional > trailing_average_turnover * max_participation_rate:
        return None, "participation_limit_exceeded"
    participation = order_notional / trailing_average_turnover
    impact_rate = (impact_bps / 10_000.0) * math.sqrt(participation)
    return impact_rate, None


def _max_drawdown(equity: list[float]) -> float:
    peak = 0.0
    drawdown = 0.0
    for value in equity:
        peak = max(peak, value)
        if peak > 0:
            drawdown = max(drawdown, (peak - value) / peak)
    return drawdown


class BacktestService:
    """Runs a single-symbol, long-only backtest over persisted daily bars."""

    def __init__(self, uow: UnitOfWork, min_bars: int = MIN_BARS, entry_signal_provider: Callable | None = None) -> None:
        if min_bars < 21:
            raise ValueError("min_bars cannot be lower than the strategy warm-up requirement (21).")
        self.uow = uow
        self.min_bars = int(min_bars)
        self.entry_signal_provider = entry_signal_provider

    def _load_bars(self, symbol: str, start_date: str | None, end_date: str | None) -> list:
        provider = settings.effective_market_data_provider
        start = date.fromisoformat(start_date) if isinstance(start_date, str) else start_date
        end = date.fromisoformat(end_date) if isinstance(end_date, str) else end_date
        return self.uow.daily_bars.between(symbol, provider, start_date=start, end_date=end)

    def run(self, payload: dict, *, bars_override: list | tuple | None = None) -> BacktestJob:
        name = payload.get("name") or f"backtest-{utcnow().strftime('%Y%m%d%H%M%S')}"
        symbol = str(payload.get("symbol", "000001"))
        strategy_key = str(payload.get("strategy_key") or "legacy_ma5_ma20_momentum")
        strategy_market_state = str(payload.get("market_state") or "neutral")
        if strategy_key != "legacy_ma5_ma20_momentum":
            if self.entry_signal_provider is None:
                raise ConflictError("策略回测信号适配器未配置，拒绝退回默认策略。")
            try:
                self.entry_signal_provider.validate_strategy(strategy_key)
            except ValueError as exc:
                raise ConflictError(str(exc)) from exc
        bars = list(bars_override) if bars_override is not None else self._load_bars(symbol, payload.get("start_date"), payload.get("end_date"))
        if len(bars) < self.min_bars:
            raise ConflictError(
                f"{symbol} 在所选区间只有 {len(bars)} 条已入库日线，至少需要 {self.min_bars} 条才能执行回测。"
                "请先同步真实日线行情；系统不会生成模拟 K 线补齐历史数据。"
            )

        adjustment_bases = {
            str(getattr(bar, "adjustment_basis", "unknown") or "unknown").lower()
            for bar in bars
        }
        if adjustment_bases != {"raw"}:
            raise ConflictError(
                "回测仅接受明确标记为 raw（未复权）的原始日线；"
                "qfq、hfq 或 unknown 数据不能用于历史成交回放。"
            )

        snapshot_rows, missing_ingestion_timestamp_count = _snapshot_bar_rows(bars)
        snapshot_payload = {
            "normalization_version": NORMALIZATION_VERSION,
            "symbol": symbol,
            "bars": snapshot_rows,
        }
        snapshot_json = json.dumps(
            snapshot_payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        snapshot_sha256 = sha256(snapshot_json.encode("utf-8")).hexdigest()
        source_providers = sorted({row["source_provider"] for row in snapshot_rows})
        upstream_providers = sorted({row["upstream_provider"] for row in snapshot_rows})
        snapshot, _created = self.uow.research_data_snapshots.create_if_absent(
            snapshot_sha256=snapshot_sha256,
            symbol=symbol,
            source_provider=source_providers[0] if len(source_providers) == 1 else "mixed",
            upstream_providers_json=dumps_json(upstream_providers),
            start_date=bars[0].trade_date,
            end_date=bars[-1].trade_date,
            bar_count=len(snapshot_rows),
            normalization_version=NORMALIZATION_VERSION,
            missing_ingestion_timestamp_count=missing_ingestion_timestamp_count,
            bars_json=snapshot_json,
        )
        # Replay from the immutable serialised snapshot, so later upserts to
        # daily_bars cannot change the inputs used by this run.
        bars = _bars_from_snapshot(snapshot.bars_json, snapshot.snapshot_sha256)

        init_cash = float(payload.get("initial_cash", 1_000_000))
        commission_rate = float(payload.get("commission", 0.0003))
        stamp_tax_override = payload.get("stamp_tax")
        if stamp_tax_override is None and bars[0].trade_date < STAMP_TAX_EFFECTIVE_DATE:
            raise ConflictError(
                "所选回测区间早于 2023-08-28；默认印花税规则不适用于该历史区间。"
                "请在回测参数中显式指定 stamp_tax，避免将当前税率套用于历史交易。"
            )
        stamp_tax_rate = (
            float(stamp_tax_override) if stamp_tax_override is not None else DEFAULT_STAMP_TAX_RATE
        )
        slippage_rate = float(payload.get("slippage", 0.0008))
        market_impact_bps = float(payload.get("market_impact_bps", 5.0))
        max_participation_rate = float(payload.get("max_participation_rate", 0.1))
        position_limit = _clip(float(payload.get("position_limit", 0.3)), 0.05, 1.0)
        stop_loss = _clip(float(payload.get("stop_loss", 0.06)), 0.01, 0.5)
        take_profit = _clip(float(payload.get("take_profit", 0.14)), 0.01, 1.0)
        if not 0 <= market_impact_bps <= 100:
            raise ConflictError("市场冲击成本必须在 0 到 100 个基点之间。")
        if not 0 < max_participation_rate <= 0.3:
            raise ConflictError("最大成交量参与率必须大于 0 且不超过 30%。")

        effective_params = {
            **payload,
            "initial_cash": init_cash,
            "commission": commission_rate,
            "stamp_tax": stamp_tax_rate,
            "stamp_tax_mode": "user_override" if stamp_tax_override is not None else "date_effective_default",
            "slippage": slippage_rate,
            "market_impact_bps": market_impact_bps,
            "max_participation_rate": max_participation_rate,
            "position_limit": position_limit,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "strategy_key": strategy_key,
            "market_state": strategy_market_state,
        }

        job = BacktestJob(
            name=name,
            job_type=payload.get("type", "strategy"),
            params_json=dumps_json(effective_params),
            data_snapshot_id=snapshot.id,
            data_snapshot_sha256=snapshot.snapshot_sha256,
            code_commit_sha=settings.build_commit_sha,
            strategy_version=(
                STRATEGY_VERSION if strategy_key == "legacy_ma5_ma20_momentum"
                else "strategy-evaluator-v1-" + sha256(
                    f"{strategy_key}:{getattr(self.entry_signal_provider, 'version', 'unversioned')}".encode("utf-8")
                ).hexdigest()[:16]
            ),
            cost_model_version=COST_MODEL_VERSION,
        )
        self.uow.session.add(job)
        self.uow.flush()

        cash = init_cash
        quantity = 0
        avg_price = 0.0
        holding_days = 0
        total_holding_days = 0
        turnover_amount = 0.0
        fee_total = 0.0
        slippage_cost_total = 0.0
        market_impact_cost_total = 0.0
        position_entry_date: date | None = None
        execution_restriction_counts: dict[str, int] = {}
        win_trades = 0
        loss_trades = 0
        trade_profits: list[float] = []
        equity_curve: list[float] = []
        benchmark_curve: list[float] = []
        total_trade_days = max(1, len(bars))

        closes = [bar.close for bar in bars]
        pending_order: dict | None = None
        unfilled_order_count = 0
        unknown_suspension_bars = sum(getattr(item, "is_suspended", None) is None for item in bars)
        unknown_price_limit_bars = sum(
            getattr(item, "limit_up_price", None) is None
            or getattr(item, "limit_down_price", None) is None
            or getattr(item, "limit_rule_source", "unknown") == "unknown"
            or getattr(item, "limit_rule_version", "unknown") == "unknown"
            for item in bars
        )

        for index, bar in enumerate(bars):
            current_open = float(bar.open)
            current_close = float(bar.close)
            benchmark_curve.append(current_close)

            # A signal is created after the previous session closes. It can
            # only be filled at this session's open, never at the signal close.
            order = pending_order
            pending_order = None
            if order is not None:
                signal_date = order["signal_date"]
                signal_price = float(order["signal_price"])
                side = str(order["side"])
                blocked_reason = _execution_block_reason(
                    bar, side, bar.trade_date, position_entry_date
                )
                if blocked_reason:
                    execution_restriction_counts[blocked_reason] = (
                        execution_restriction_counts.get(blocked_reason, 0) + 1
                    )
                    unfilled_order_count += 1
                else:
                    trailing_amounts = [
                        float(item.amount or 0)
                        for item in bars[max(0, index - 20):index]
                    ]
                    trailing_average_turnover = (
                        mean(trailing_amounts)
                        if len(trailing_amounts) == 20 and all(value > 0 for value in trailing_amounts)
                        else 0.0
                    )

                    if side == "buy":
                        order_cash = float(order["order_cash"])
                        impact_rate, impact_error = _market_impact_rate(
                            order_cash,
                            trailing_average_turnover,
                            market_impact_bps,
                            max_participation_rate,
                        )
                        if impact_error:
                            execution_restriction_counts[impact_error] = (
                                execution_restriction_counts.get(impact_error, 0) + 1
                            )
                            unfilled_order_count += 1
                        else:
                            exec_price = current_open * (1 + slippage_rate + float(impact_rate))
                            buy_qty = int(order_cash / max(exec_price, 1e-6) // 100 * 100)
                            if buy_qty > 0:
                                gross = buy_qty * exec_price
                                baseline_gross = buy_qty * current_open
                                commission = max(5.0, gross * commission_rate)
                                total_cost = gross + commission
                                if total_cost <= cash:
                                    cash -= total_cost
                                    quantity += buy_qty
                                    avg_price = exec_price
                                    position_entry_date = bar.trade_date
                                    turnover_amount += gross
                                    slippage_cost = baseline_gross * slippage_rate
                                    impact_cost = baseline_gross * float(impact_rate)
                                    slippage_cost_total += slippage_cost
                                    market_impact_cost_total += impact_cost
                                    fee_total += commission + slippage_cost + impact_cost
                                    self.uow.session.add(
                                        BacktestTrade(
                                            job_id=job.id,
                                            symbol=symbol,
                                            side="buy",
                                            price=round(exec_price, 4),
                                            quantity=buy_qty,
                                            trade_time=datetime.combine(bar.trade_date, datetime.min.time()),
                                            signal_date=signal_date,
                                            signal_price=round(signal_price, 4),
                                        )
                                    )
                                else:
                                    unfilled_order_count += 1
                            else:
                                unfilled_order_count += 1
                    elif side == "sell" and quantity > 0:
                        baseline_gross = quantity * current_open
                        impact_rate, impact_error = _market_impact_rate(
                            baseline_gross,
                            trailing_average_turnover,
                            market_impact_bps,
                            max_participation_rate,
                        )
                        if impact_error:
                            execution_restriction_counts[impact_error] = (
                                execution_restriction_counts.get(impact_error, 0) + 1
                            )
                            unfilled_order_count += 1
                        else:
                            exec_price = current_open * (1 - slippage_rate - float(impact_rate))
                            gross = quantity * exec_price
                            commission = max(5.0, gross * commission_rate)
                            stamp = gross * stamp_tax_rate
                            net = gross - commission - stamp
                            pnl = net - quantity * avg_price
                            cash += net
                            turnover_amount += gross
                            slippage_cost = baseline_gross * slippage_rate
                            impact_cost = baseline_gross * float(impact_rate)
                            slippage_cost_total += slippage_cost
                            market_impact_cost_total += impact_cost
                            fee_total += commission + stamp + slippage_cost + impact_cost
                            if pnl >= 0:
                                win_trades += 1
                            else:
                                loss_trades += 1
                            trade_profits.append(pnl)
                            total_holding_days += holding_days
                            self.uow.session.add(
                                BacktestTrade(
                                    job_id=job.id,
                                    symbol=symbol,
                                    side="sell",
                                    price=round(exec_price, 4),
                                    quantity=quantity,
                                    trade_time=datetime.combine(bar.trade_date, datetime.min.time()),
                                    signal_date=signal_date,
                                    signal_price=round(signal_price, 4),
                                )
                            )
                            quantity = 0
                            avg_price = 0.0
                            holding_days = 0
                            position_entry_date = None
                    else:
                        unfilled_order_count += 1

            ma5 = mean(closes[max(0, index - 4): index + 1])
            ma20 = mean(closes[max(0, index - 19): index + 1])
            momentum = (
                (current_close - closes[max(0, index - 5)]) / max(closes[max(0, index - 5)], 1e-6)
                if index >= 5
                else 0.0
            )

            # Signals use information available at this close. Orders remain
            # pending until the next available bar's open.
            if strategy_key == "legacy_ma5_ma20_momentum":
                entry_signal = index >= 20 and current_close > ma5 > ma20 and momentum > 0.01
            else:
                signal = self.entry_signal_provider.evaluate(
                    symbol=symbol,
                    strategy_key=strategy_key,
                    bars=bars,
                    index=index,
                    market_state=strategy_market_state,
                    parameters=payload.get("strategy_params") or {},
                )
                entry_signal = bool(signal.hit)
            signal_buy = quantity == 0 and entry_signal
            stop_by_loss = quantity > 0 and current_close <= avg_price * (1 - stop_loss)
            stop_by_gain = quantity > 0 and current_close >= avg_price * (1 + take_profit)
            trend_break = quantity > 0 and current_close < ma20
            signal_sell = stop_by_loss or stop_by_gain or trend_break

            if signal_buy:
                pending_order = {
                    "side": "buy",
                    "signal_date": bar.trade_date,
                    "signal_price": current_close,
                    "order_cash": (cash + quantity * current_close) * position_limit,
                }
            elif signal_sell and quantity > 0:
                pending_order = {
                    "side": "sell",
                    "signal_date": bar.trade_date,
                    "signal_price": current_close,
                }

            if quantity > 0:
                holding_days += 1
            equity = cash + quantity * current_close
            equity_curve.append(round(equity, 2))
            equity_point = BacktestEquityCurve(
                job_id=job.id,
                point_time=datetime.combine(bar.trade_date, datetime.min.time()),
                equity=round(equity, 2),
            )
            self.uow.session.add(equity_point)

        # A signal on the final bar has no following open and therefore stays
        # unfilled. Open positions are marked to the final close, not forcibly
        # liquidated using a same-day close that was not an executable order.
        pending_orders_at_end = int(pending_order is not None)
        ending_market_value = quantity * float(bars[-1].close)
        ending_equity = cash + ending_market_value

        total_return = (ending_equity - init_cash) / max(init_cash, 1e-6)
        benchmark_return = (
            (benchmark_curve[-1] - benchmark_curve[0]) / max(benchmark_curve[0], 1e-6)
            if len(benchmark_curve) >= 2
            else 0.0
        )
        daily_returns = [
            (equity_curve[idx] - equity_curve[idx - 1]) / max(equity_curve[idx - 1], 1e-6)
            for idx in range(1, len(equity_curve))
        ]
        downside_returns = [value for value in daily_returns if value < 0]
        volatility = _std(daily_returns) * (TRADING_DAYS_PER_YEAR ** 0.5)
        downside_vol = _std(downside_returns) * (TRADING_DAYS_PER_YEAR ** 0.5) if downside_returns else 0.0
        annual_return = (
            (1 + total_return) ** (TRADING_DAYS_PER_YEAR / max(total_trade_days, 1)) - 1
            if total_trade_days > 0
            else 0.0
        )
        max_dd = _max_drawdown(equity_curve)
        sharpe = annual_return / max(volatility, 1e-6)
        sortino = annual_return / max(downside_vol, 1e-6)
        calmar = annual_return / max(max_dd, 1e-6)
        total_trades = win_trades + loss_trades
        win_rate = (win_trades / total_trades) if total_trades else 0.0
        avg_profit = mean([v for v in trade_profits if v > 0]) if any(v > 0 for v in trade_profits) else 0.0
        avg_loss = abs(mean([v for v in trade_profits if v < 0])) if any(v < 0 for v in trade_profits) else 0.0
        pnl_ratio = (avg_profit / max(avg_loss, 1e-6)) if avg_profit and avg_loss else (1.0 if avg_profit else 0.0)

        metrics = {
            "total_return": round(total_return, 4),
            "annual_return": round(annual_return, 4),
            "benchmark_return": round(benchmark_return, 4),
            "excess_return": round(total_return - benchmark_return, 4),
            "max_drawdown": round(max_dd, 4),
            "volatility": round(volatility, 4),
            "downside_volatility": round(downside_vol, 4),
            "sharpe": round(sharpe, 4),
            "sortino": round(sortino, 4),
            "calmar": round(calmar, 4),
            "win_rate": round(win_rate, 4),
            "pnl_ratio": round(pnl_ratio, 4),
            "turnover": round(turnover_amount / max(init_cash, 1e-6), 4),
            "avg_holding_days": round((total_holding_days / max(total_trades, 1)), 2),
            "total_trades": total_trades,
            "ending_cash": round(cash, 2),
            "ending_market_value": round(ending_market_value, 2),
            "ending_equity": round(ending_equity, 2),
            "pending_orders_at_end": pending_orders_at_end,
            "unfilled_order_count": unfilled_order_count,
            "execution_restriction_counts": execution_restriction_counts,
            "execution_constraints_verified": unknown_suspension_bars == 0 and unknown_price_limit_bars == 0,
            "unknown_suspension_bars": unknown_suspension_bars,
            "unknown_price_limit_bars": unknown_price_limit_bars,
            "market_impact_bps": round(market_impact_bps, 4),
            "market_impact_cost": round(market_impact_cost_total / max(init_cash, 1e-6), 6),
            "slippage_cost": round(slippage_cost_total / max(init_cash, 1e-6), 6),
            "max_participation_rate": round(max_participation_rate, 4),
            "execution_model": "signal_after_close_fill_next_session_open",
            "stamp_tax_rate": round(stamp_tax_rate, 6),
            "cost_assumptions": {
                "commission": round(commission_rate, 8),
                "stamp_tax": round(stamp_tax_rate, 8),
                "slippage": round(slippage_rate, 8),
                "market_impact_bps": round(market_impact_bps, 4),
            },
            "research_provenance": {
                "snapshot_id": snapshot.id,
                "snapshot_sha256": snapshot.snapshot_sha256,
                "normalization_version": snapshot.normalization_version,
                "source_provider": snapshot.source_provider,
                "upstream_providers": json.loads(snapshot.upstream_providers_json or "[]"),
                "start_date": snapshot.start_date.isoformat(),
                "end_date": snapshot.end_date.isoformat(),
                "bar_count": snapshot.bar_count,
                "adjustment_bases": sorted({row["adjustment_basis"] for row in snapshot_rows}),
                "missing_ingestion_timestamp_count": snapshot.missing_ingestion_timestamp_count,
                "ingestion_provenance_complete": snapshot.missing_ingestion_timestamp_count == 0,
                "provenance_complete": (
                    snapshot.missing_ingestion_timestamp_count == 0
                    and "unknown" not in {row["adjustment_basis"] for row in snapshot_rows}
                    and "unknown" not in {row["source_provider"] for row in snapshot_rows}
                    and "unknown" not in {row["upstream_provider"] for row in snapshot_rows}
                ),
                "code_commit_sha": settings.build_commit_sha,
                "strategy_version": job.strategy_version,
                "cost_model_version": COST_MODEL_VERSION,
            },
            "slippage_impact": round(slippage_rate, 4),
            "cost_impact": round(fee_total / max(init_cash, 1e-6), 4),
            "capacity_hint": (
                "low" if turnover_amount < init_cash * 1.2 else "medium" if turnover_amount < init_cash * 3.0 else "high"
            ),
        }
        execution_constraints_verified = bool(metrics["execution_constraints_verified"])
        job.status = "completed" if execution_constraints_verified else "degraded"
        metrics["performance_status"] = (
            "execution_constraints_verified"
            if execution_constraints_verified
            else "degraded_execution_constraints_unknown"
        )
        self.uow.session.add(BacktestReport(job_id=job.id, metrics_json=dumps_json(metrics)))
        write_audit(
            self.uow.audit_logs,
            action="backtest.run",
            detail=f"job_id={job.id}; name={name}; symbol={symbol}; total_return={metrics['total_return']}",
        )
        self.uow.commit()
        self.uow.refresh(job)
        return job

    # ------------------------------------------------------------------
    # queries
    # ------------------------------------------------------------------
    def jobs(self, limit: int = 50) -> list[BacktestJob]:
        return self.uow.backtest_jobs.recent(limit=limit)

    def report(self, job_id: int) -> BacktestReport | None:
        return self.uow.backtest_reports.for_job(job_id)

    def trades(self, job_id: int) -> list[BacktestTrade]:
        return self.uow.backtest_trades.for_job(job_id)

    def equity(self, job_id: int) -> list[BacktestEquityCurve]:
        return self.uow.backtest_equity_curves.for_job(job_id)

    def report_detail(self, job_id: int) -> dict | None:
        report = self.report(job_id)
        if report is None:
            return None
        metrics = loads_json(report.metrics_json, default={})
        trades = self.trades(job_id)
        equities = sorted(self.equity(job_id), key=lambda item: item.point_time)
        if len(equities) < 2:
            return {
                "metrics": metrics,
                "granularity": {"daily_returns": [], "rolling_drawdown": [], "trade_distribution": {}},
            }

        values = [float(item.equity) for item in equities]
        daily_returns = [
            {
                "point_time": equities[idx].point_time.isoformat(),
                "return": round((values[idx] - values[idx - 1]) / max(values[idx - 1], 1e-6), 6),
            }
            for idx in range(1, len(values))
        ]
        rolling_drawdown: list[dict] = []
        peak = values[0]
        for idx, value in enumerate(values):
            peak = max(peak, value)
            rolling_drawdown.append(
                {
                    "point_time": equities[idx].point_time.isoformat(),
                    "drawdown": round((peak - value) / max(peak, 1e-6), 6),
                }
            )
        buy_count = len([t for t in trades if t.side == "buy"])
        sell_count = len([t for t in trades if t.side == "sell"])
        avg_trade_notional = round(
            mean([float(t.price) * int(t.quantity) for t in trades]) if trades else 0.0,
            2,
        )
        return {
            "metrics": metrics,
            "granularity": {
                "daily_returns": daily_returns,
                "rolling_drawdown": rolling_drawdown,
                "trade_distribution": {
                    "buy_count": buy_count,
                    "sell_count": sell_count,
                    "avg_trade_notional": avg_trade_notional,
                },
            },
        }
