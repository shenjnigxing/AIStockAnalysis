"""Risk engine: one policy for every pre-trade decision.

Every order, simulated or live, must pass through evaluate_order. The result
explains itself: which rule fired, at which level, and what the estimated
exposure is.
"""

from __future__ import annotations

import json
from datetime import datetime, time, timezone

from stock_common.clock import MARKET_TIMEZONE, is_trading_session, trading_day, utcnow
from stock_common.json_utils import dumps_json, loads_json
from stock_config.settings import settings
from stock_db.models import KillSwitchStatus, RiskConfig, RiskEvent
from stock_db.repositories.unit_of_work import UnitOfWork
from stock_logger.audit import write_audit

DEFAULT_RISK_CONFIG: dict = {
    "max_single_order_amount": 100000,
    "max_position_ratio": 0.3,
    "max_total_position_ratio": 0.8,
    "max_daily_loss": 20000,
    "max_daily_trade_count": 20,
    "max_consecutive_losses": 5,
    "min_recommendation_level": "B",
    "trading_session_only": False,
    "live_gray_mode_enabled": True,
    "live_gray_max_notional": 50000,
    "live_gray_whitelist": ["000001", "600000", "600519"],
    "live_gray_blocklist": [],
    "live_auto_submit": False,
}

_LEVEL_RANK = {"A": 4, "B": 3, "C": 2, "D": 1}


def _global_manual_ack_required(channel: str, manual_ack: bool) -> bool:
    """Require explicit acknowledgement for every live order when configured."""
    return channel == "live" and settings.require_manual_ack and not manual_ack


class RiskService:
    """Evaluates orders against the configured risk policy."""

    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    # ------------------------------------------------------------------
    # configuration
    # ------------------------------------------------------------------
    def get_config(self) -> RiskConfig:
        config = self.uow.risk_configs.current()
        if config is None:
            config = RiskConfig(config_json=dumps_json(DEFAULT_RISK_CONFIG))
            self.uow.session.add(config)
            self.uow.commit()
            self.uow.refresh(config)
        return config

    def config_values(self) -> dict:
        values = loads_json(self.get_config().config_json, default={})
        merged = dict(DEFAULT_RISK_CONFIG)
        merged.update(values)
        return merged

    def update_config(self, payload: dict) -> RiskConfig:
        config = self.get_config()
        current = loads_json(config.config_json, default={})
        current.update(payload)
        config.config_json = dumps_json(current)
        config.updated_at = utcnow()
        write_audit(self.uow.audit_logs, action="risk.config_update", detail="updated=true")
        self.uow.commit()
        self.uow.refresh(config)
        return config

    def get_live_gray_config(self) -> dict:
        config = self.config_values()
        return {
            "live_gray_mode_enabled": bool(config.get("live_gray_mode_enabled", True)),
            "live_gray_max_notional": float(config.get("live_gray_max_notional", 50000)),
            "live_gray_whitelist": config.get("live_gray_whitelist", []),
            "live_gray_blocklist": config.get("live_gray_blocklist", []),
            "live_auto_submit": bool(config.get("live_auto_submit", False)),
        }

    def update_live_gray_config(self, payload: dict) -> dict:
        config = self.config_values()
        config["live_gray_mode_enabled"] = bool(
            payload.get("live_gray_mode_enabled", config.get("live_gray_mode_enabled", True))
        )
        config["live_gray_max_notional"] = float(
            payload.get("live_gray_max_notional", config.get("live_gray_max_notional", 50000))
        )
        config["live_gray_whitelist"] = payload.get(
            "live_gray_whitelist", config.get("live_gray_whitelist", [])
        )
        config["live_gray_blocklist"] = payload.get(
            "live_gray_blocklist", config.get("live_gray_blocklist", [])
        )
        config["live_auto_submit"] = bool(
            payload.get("live_auto_submit", config.get("live_auto_submit", False))
        )
        row = self.update_config(config)
        write_audit(self.uow.audit_logs, action="risk.live_gray_update", detail="updated=true")
        self.uow.commit()
        return loads_json(row.config_json, default={})

    def status(self) -> dict:
        kill_switch = self.uow.kill_switch.current()
        enabled = bool(kill_switch.enabled) if kill_switch else False
        return {
            "kill_switch_enabled": enabled,
            "kill_switch_reason": kill_switch.reason if kill_switch else "",
            "trading_session_only": bool(self.config_values().get("trading_session_only", False)),
            "current_session_open": is_trading_session(),
        }

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _recommendation_rank(level: str) -> int:
        return _LEVEL_RANK.get(str(level).upper(), 0)

    @staticmethod
    def _to_symbol_set(value: object) -> set[str]:
        if isinstance(value, list):
            return {str(item).strip() for item in value if str(item).strip()}
        return set()

    def _market_day_start_utc(self) -> datetime:
        """UTC instant of the market-day boundary used for daily counters."""
        zone = MARKET_TIMEZONE
        local_start = datetime.combine(trading_day(), time(0, 0), tzinfo=zone)
        return local_start.astimezone(timezone.utc).replace(tzinfo=None)

    def _consecutive_losses(self) -> int:
        """Count trailing losing simulation trades on the active account."""
        account = self.uow.paper_accounts.default()
        if account is None:
            return 0
        trades = self.uow.paper_trades.recent(limit=50)
        losses = 0
        for trade in trades:
            if trade.side != "sell":
                break
            position = self.uow.paper_positions.get(account.id, trade.symbol)
            cost_basis = float(position.avg_price if position else 0.0) * int(trade.quantity)
            proceeds = float(trade.price) * int(trade.quantity)
            if proceeds - cost_basis < 0:
                losses += 1
            else:
                break
        return losses

    # ------------------------------------------------------------------
    # evaluation
    # ------------------------------------------------------------------
    def evaluate_order(
        self,
        symbol: str,
        side: str,
        price: float,
        quantity: int,
        recommendation_level: str = "C",
        channel: str = "paper",
        manual_ack: bool = False,
        auto_submit: bool = False,
        strategy_key: str = "",
    ) -> dict:
        config = self.config_values()
        amount = float(price) * int(quantity)
        account = self.uow.paper_accounts.default()
        cash = float(account.cash) if account else 1_000_000.0
        total_assets = float(account.total_assets) if account else 1_000_000.0
        side = side.lower().strip()

        hard: list[str] = []
        warnings: list[str] = []
        manual: list[str] = []

        kill_switch = self.uow.kill_switch.current()
        if kill_switch and kill_switch.enabled:
            hard.append("kill_switch_enabled")
        if quantity <= 0 or price <= 0:
            hard.append("invalid_order_params")
        if side not in {"buy", "sell"}:
            hard.append("invalid_side")
        if amount > float(config.get("max_single_order_amount", 100000)):
            hard.append("single_order_amount_exceeded")
        if side == "buy" and amount > cash:
            hard.append("insufficient_cash")

        min_level = str(config.get("min_recommendation_level", "B")).upper()
        if self._recommendation_rank(recommendation_level) < self._recommendation_rank(min_level) and not manual_ack:
            manual.append("recommendation_level_low")

        position = self.uow.paper_positions.get(account.id, symbol) if account else None
        current_qty = int(position.quantity) if position else 0
        current_avg_price = float(position.avg_price) if position else 0.0
        current_position_value = current_qty * current_avg_price

        if side == "buy":
            projected_position_value = current_position_value + amount
        else:
            if current_qty < quantity:
                hard.append("insufficient_position")
            remaining_qty = max(0, current_qty - int(quantity))
            projected_position_value = remaining_qty * current_avg_price

        projected_ratio = projected_position_value / max(total_assets, 1e-6)
        if side == "buy" and projected_ratio > float(config.get("max_position_ratio", 0.3)):
            hard.append("position_ratio_exceeded")
        if side == "buy" and projected_ratio > float(config.get("max_total_position_ratio", 0.8)):
            manual.append("total_position_ratio_warning")

        day_start = self._market_day_start_utc()
        trade_count = self.uow.paper_orders.count_since(day_start)
        if trade_count >= int(config.get("max_daily_trade_count", 20)) and not manual_ack:
            manual.append("daily_trade_count_limit")

        if account and account.daily_pnl <= -abs(float(config.get("max_daily_loss", 20000))):
            hard.append("max_daily_loss_exceeded")

        consecutive_losses = self._consecutive_losses()
        if consecutive_losses >= int(config.get("max_consecutive_losses", 5)):
            manual.append("consecutive_loss_limit")

        session_only = bool(config.get("trading_session_only", False)) or settings.trading_session_enabled
        if session_only and not is_trading_session():
            hard.append("outside_trading_session")

        if amount > cash * 0.2:
            warnings.append("large_order_warning")
        if projected_ratio > float(config.get("max_position_ratio", 0.3)) * 0.8:
            warnings.append("position_ratio_warning")

        if _global_manual_ack_required(channel, manual_ack):
            manual.append("manual_ack_required")

        if channel == "live":
            live_gray = bool(config.get("live_gray_mode_enabled", True))
            if auto_submit and not bool(config.get("live_auto_submit", False)):
                manual.append("auto_submit_disabled")
            if live_gray:
                whitelist = self._to_symbol_set(config.get("live_gray_whitelist"))
                blocklist = self._to_symbol_set(config.get("live_gray_blocklist"))
                gray_max = float(config.get("live_gray_max_notional", 50000))
                if symbol in blocklist:
                    hard.append("live_gray_blocklist_symbol")
                if whitelist and symbol not in whitelist:
                    manual.append("live_gray_symbol_not_whitelisted")
                if side == "buy" and amount > gray_max:
                    manual.append("live_gray_notional_exceeded")
            if strategy_key:
                allowed = self.uow.strategy_live_whitelist.enabled_keys()
                if allowed and strategy_key not in allowed:
                    manual.append("strategy_not_live_whitelisted")

        if hard:
            decision = "reject"
        elif manual:
            decision = "manual_review_required"
        elif warnings:
            decision = "pass_with_warning"
        else:
            decision = "pass"

        event = RiskEvent(
            event_type=f"{channel}_order_preview",
            level="critical" if decision == "reject" else "warning" if warnings else "info",
            summary=f"decision={decision}",
            detail=dumps_json(
                {
                    "symbol": symbol,
                    "side": side,
                    "amount": round(amount, 2),
                    "channel": channel,
                    "manual_ack": manual_ack,
                }
            ),
        )
        self.uow.session.add(event)

        if decision != "pass" or warnings:
            self.uow.replay_records.append(
                symbol=symbol,
                strategy_key="",
                recommendation_level=recommendation_level,
                source_type="risk_event",
                payload={
                    "channel": channel,
                    "decision": decision,
                    "hard_reject_rules": hard,
                    "warning_rules": warnings,
                    "manual_review_rules": manual,
                    "estimated_cost": round(amount, 2),
                    "estimated_position_ratio": round(min(1.0, projected_ratio), 4),
                    "is_paper": channel == "paper",
                    "is_live": channel == "live",
                },
            )
        self.uow.commit()

        return {
            "decision": decision,
            "summary": f"risk decision for {symbol}",
            "hard_reject_rules": hard,
            "warning_rules": warnings,
            "manual_review_rules": manual,
            "estimated_cost": round(amount, 2),
            "estimated_position_ratio": round(min(1.0, projected_ratio), 4),
            "recommendation_snapshot": {"recommendation_level": recommendation_level},
            "risk_context": {
                "cash": cash,
                "total_assets": total_assets,
                "position_qty": current_qty,
                "trade_count_today": trade_count,
                "consecutive_losses": consecutive_losses,
                "channel": channel,
                "manual_ack": manual_ack,
                "auto_submit": auto_submit,
            },
            "requires_manual_ack": decision == "manual_review_required",
        }

    # ------------------------------------------------------------------
    # events and kill switch
    # ------------------------------------------------------------------
    def list_events(self, limit: int = 100) -> list[RiskEvent]:
        return self.uow.risk_events.recent(limit=limit)

    def set_kill_switch(self, enabled: bool, reason: str = "") -> KillSwitchStatus:
        kill_switch = self.uow.kill_switch.current()
        if kill_switch is None:
            kill_switch = KillSwitchStatus(enabled=enabled, reason=reason)
            self.uow.session.add(kill_switch)
        else:
            kill_switch.enabled = enabled
            kill_switch.reason = reason
            kill_switch.updated_at = utcnow()
        action = "risk.kill_switch_enable" if enabled else "risk.kill_switch_disable"
        write_audit(self.uow.audit_logs, action=action, detail=f"enabled={enabled}; reason={reason}")
        self.uow.commit()
        self.uow.refresh(kill_switch)
        return kill_switch
