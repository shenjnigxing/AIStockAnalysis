"""Simulation trading.

Matching follows the product spec: a limit order only fills when the market
price satisfies it (buy fills at market <= limit, sell fills at market >=
limit). Cash, positions and assets stay in lockstep, and the daily P&L is
marked against the latest known price.
"""

from __future__ import annotations

from datetime import datetime, time, timezone

from stock_common.clock import MARKET_TIMEZONE, trading_day, utcnow
from stock_config.settings import settings
from stock_db.models import PaperAccount, PaperAsset, PaperOrder, PaperPosition, PaperTrade
from stock_db.repositories.unit_of_work import UnitOfWork
from stock_logger.audit import write_audit
from risk_core.risk import RiskService

#: A-share board lot for buying.
LOT_SIZE = 100


class PaperTradingService:
    """Simulation account, order book, matching engine and asset ledger."""

    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.risk = RiskService(uow)
        self.commission_rate = 0.0003
        self.stamp_tax_rate = 0.001
        self.slippage_rate = 0.0008

    # ------------------------------------------------------------------
    # account
    # ------------------------------------------------------------------
    def ensure_account(self) -> PaperAccount:
        return self.uow.paper_accounts.get_or_create_default()

    def _audit(self, action: str, detail: str) -> None:
        write_audit(self.uow.audit_logs, action=action, detail=detail)

    # ------------------------------------------------------------------
    # preview
    # ------------------------------------------------------------------
    def preview_order(
        self,
        symbol: str,
        side: str,
        price: float,
        quantity: int,
        recommendation_level: str = "C",
    ) -> dict:
        result = self.risk.evaluate_order(
            symbol=symbol,
            side=side,
            price=price,
            quantity=quantity,
            recommendation_level=recommendation_level,
            channel="paper",
        )
        self._audit(
            "paper.preview",
            f"symbol={symbol}; side={side}; price={price}; quantity={quantity}; decision={result['decision']}",
        )
        self.uow.commit()
        return result

    # ------------------------------------------------------------------
    # orders
    # ------------------------------------------------------------------
    def place_order(
        self,
        symbol: str,
        side: str,
        price: float,
        quantity: int,
        recommendation_level: str = "C",
    ) -> PaperOrder:
        account = self.ensure_account()
        preview = self.preview_order(
            symbol, side, price, quantity, recommendation_level=recommendation_level
        )
        decision = preview["decision"]

        order = PaperOrder(
            account_id=account.id,
            symbol=symbol,
            side=side.lower(),
            price=price,
            quantity=quantity,
            status="created",
        )
        self.uow.session.add(order)
        self.uow.flush()

        if decision == "reject":
            order.status = "rejected"
        elif decision == "manual_review_required":
            order.status = "created"
        else:
            order.status = "submitted"
            filled = self._match(order)
            if filled:
                order.status = "filled"

        self.uow.replay_records.append(
            symbol=symbol,
            strategy_key="",
            recommendation_level=recommendation_level,
            source_type="paper_order",
            payload={
                "order_id": order.id,
                "status": order.status,
                "side": side.lower(),
                "price": price,
                "quantity": quantity,
                "decision": decision,
                "is_paper": True,
                "is_live": False,
            },
        )
        self._audit("paper.place", f"order_id={order.id}; final_status={order.status}")
        self.uow.commit()
        self.uow.refresh(order)
        return order

    # ------------------------------------------------------------------
    # matching engine
    # ------------------------------------------------------------------
    def _market_price(self, symbol: str) -> float | None:
        provider = settings.effective_market_data_provider
        quotes = self.uow.realtime_quotes.latest_by_symbol([symbol], provider)
        quote = quotes.get(symbol)
        if quote is None or quote.price <= 0:
            return None
        return float(quote.price)

    @staticmethod
    def _limit_satisfied(side: str, limit_price: float, market_price: float) -> bool:
        if side == "buy":
            return market_price <= limit_price
        return market_price >= limit_price

    def _match(self, order: PaperOrder) -> bool:
        """Try to fill an order against the latest market price."""
        account = self.ensure_account()
        # A-share buy orders must be whole board lots. Odd-lot sells remain
        # allowed so an existing residual position can be fully liquidated.
        if order.side == "buy" and (
            order.quantity < LOT_SIZE or order.quantity % LOT_SIZE != 0
        ):
            return False

        market_price = self._market_price(order.symbol)
        if market_price is None:
            # No market price available: the order stays pending. The system
            # never fabricates a fill price.
            return False
        if not self._limit_satisfied(order.side, float(order.price), market_price):
            return False

        position = self.uow.paper_positions.get(account.id, order.symbol)
        if position is None:
            position = PaperPosition(account_id=account.id, symbol=order.symbol, quantity=0, avg_price=0)
            self.uow.session.add(position)
            self.uow.flush()

        if order.side == "buy":
            execution_price = market_price * (1 + self.slippage_rate)
            gross = execution_price * order.quantity
            commission = max(5.0, gross * self.commission_rate)
            total_cost = gross + commission
            if account.cash < total_cost:
                return False
            new_qty = position.quantity + order.quantity
            new_avg = (position.quantity * position.avg_price + gross + commission) / max(new_qty, 1)
            position.quantity = new_qty
            position.avg_price = round(new_avg, 4)
            account.cash -= total_cost
        else:
            if position.quantity < order.quantity:
                return False
            execution_price = market_price * (1 - self.slippage_rate)
            gross = execution_price * order.quantity
            commission = max(5.0, gross * self.commission_rate)
            stamp_tax = gross * self.stamp_tax_rate
            net = gross - commission - stamp_tax
            position.quantity -= order.quantity
            account.cash += net
            if position.quantity == 0:
                position.avg_price = 0

        self.uow.session.add(
            PaperTrade(
                order_id=order.id,
                symbol=order.symbol,
                side=order.side,
                price=round(execution_price, 4),
                quantity=order.quantity,
                trade_time=utcnow(),
            )
        )
        self._recalc_account(account.id)
        return True

    # ------------------------------------------------------------------
    # assets
    # ------------------------------------------------------------------
    def _day_baseline_assets(self, account: PaperAccount) -> float:
        """Total assets at the previous market-day boundary."""
        local_start = datetime.combine(trading_day(), time(0, 0), tzinfo=MARKET_TIMEZONE)
        day_start_utc = local_start.astimezone(timezone.utc).replace(tzinfo=None)
        for asset in self.uow.paper_assets.recent(limit=200):
            if asset.snapshot_time < day_start_utc:
                return float(asset.total_assets)
        return float(account.initial_cash)

    def _recalc_account(self, account_id: int) -> None:
        account = self.uow.paper_accounts.get(account_id)
        if account is None:
            return
        positions = self.uow.paper_positions.for_account(account_id)
        market_value = 0.0
        for position in positions:
            price = self._market_price(position.symbol)
            mark = price if price is not None else float(position.avg_price)
            market_value += position.quantity * mark
        account.market_value = round(market_value, 2)
        account.total_assets = round(account.cash + market_value, 2)
        account.total_pnl = round(account.total_assets - account.initial_cash, 2)
        baseline = self._day_baseline_assets(account)
        account.daily_pnl = round(account.total_assets - baseline, 2)
        account.last_valuation_date = trading_day()
        self.uow.session.add(
            PaperAsset(
                account_id=account_id,
                snapshot_time=utcnow(),
                total_assets=account.total_assets,
                cash=account.cash,
                market_value=account.market_value,
            )
        )

    def cancel_order(self, order_id: int) -> PaperOrder | None:
        order = self.uow.paper_orders.get(order_id)
        if order is None:
            return None
        if order.status in {"filled", "cancelled", "rejected", "expired"}:
            return order
        order.status = "cancelled"
        order.updated_at = utcnow()
        self._audit("paper.cancel", f"order_id={order_id}; status=cancelled")
        self.uow.commit()
        self.uow.refresh(order)
        return order

    # ------------------------------------------------------------------
    # queries
    # ------------------------------------------------------------------
    def list_orders(self, limit: int = 100) -> list[PaperOrder]:
        return self.uow.paper_orders.recent(limit=limit)

    def list_trades(self, limit: int = 100) -> list[PaperTrade]:
        return self.uow.paper_trades.recent(limit=limit)

    def list_positions(self) -> list[PaperPosition]:
        account = self.ensure_account()
        return self.uow.paper_positions.for_account(account.id)

    def latest_asset(self) -> dict:
        account = self.ensure_account()
        self._recalc_account(account.id)
        self.uow.commit()
        return {
            "account_id": account.id,
            "cash": round(account.cash, 2),
            "frozen_cash": round(account.frozen_cash, 2),
            "market_value": round(account.market_value, 2),
            "total_assets": round(account.total_assets, 2),
            "daily_pnl": round(account.daily_pnl, 2),
            "total_pnl": round(account.total_pnl, 2),
        }
