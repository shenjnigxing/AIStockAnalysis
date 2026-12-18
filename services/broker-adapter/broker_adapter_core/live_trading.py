"""Live trading.

Live orders are never submitted before the risk engine has approved them and
the caller has explicitly confirmed. The broker adapter owns the actual
submission; this service owns the state machine and the audit trail.
"""

from __future__ import annotations

from stock_common.clock import utcnow
from stock_db.models import (
    BrokerSessionStatus,
    LiveAsset,
    LiveOrder,
    LivePosition,
    LiveTrade,
    OrderPreview,
)
from stock_db.repositories.unit_of_work import UnitOfWork
from stock_logger.audit import write_audit
from broker_adapter_core.broker import get_broker
from risk_core.risk import RiskService


class LiveTradingService:
    """Preview, submit and track live orders through a broker adapter."""

    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.broker = get_broker()
        self.risk = RiskService(uow)

    def _audit(self, action: str, detail: str) -> None:
        write_audit(self.uow.audit_logs, action=action, detail=detail)

    # ------------------------------------------------------------------
    # preview
    # ------------------------------------------------------------------
    def preview(
        self,
        symbol: str,
        side: str,
        price: float,
        quantity: int,
        recommendation_level: str = "C",
        manual_ack: bool = False,
        auto_submit: bool = False,
        strategy_key: str = "",
    ) -> OrderPreview:
        risk = self.risk.evaluate_order(
            symbol,
            side,
            price,
            quantity,
            recommendation_level=recommendation_level,
            channel="live",
            manual_ack=manual_ack,
            auto_submit=auto_submit,
            strategy_key=strategy_key,
        )
        broker_preview = self.broker.preview_order(
            {"symbol": symbol, "side": side, "price": price, "quantity": quantity}
        )
        summary = f"{risk['summary']}; broker={broker_preview.get('status', 'unknown')}"
        preview = OrderPreview(
            symbol=symbol,
            side=side.lower(),
            price=price,
            quantity=quantity,
            decision=risk["decision"],
            summary=summary,
        )
        self.uow.session.add(preview)
        self._audit(
            "live.preview",
            f"symbol={symbol}; side={side}; price={price}; quantity={quantity}; "
            f"decision={preview.decision}; manual_ack={manual_ack}; auto_submit={auto_submit}",
        )
        self.uow.commit()
        self.uow.refresh(preview)
        return preview

    # ------------------------------------------------------------------
    # place
    # ------------------------------------------------------------------
    def place(
        self,
        symbol: str,
        side: str,
        price: float,
        quantity: int,
        recommendation_level: str = "C",
        manual_ack: bool = False,
        auto_submit: bool = False,
        strategy_key: str = "",
    ) -> LiveOrder:
        preview = self.preview(
            symbol,
            side,
            price,
            quantity,
            recommendation_level=recommendation_level,
            manual_ack=manual_ack,
            auto_submit=auto_submit,
            strategy_key=strategy_key,
        )
        order = LiveOrder(
            symbol=symbol,
            side=side.lower(),
            price=price,
            quantity=quantity,
            status="previewed",
        )
        self.uow.session.add(order)
        self.uow.flush()

        if preview.decision == "reject":
            order.status = "rejected"
        elif preview.decision == "manual_review_required":
            # A manual review is required: the order stays parked and is never
            # submitted to the broker.
            order.status = "previewed"
        else:
            broker_result = self.broker.place_order(
                {"symbol": symbol, "side": side, "price": price, "quantity": quantity}
            )
            order.status = broker_result.status
            order.broker_order_id = broker_result.broker_order_id
            if order.status == "filled":
                self.uow.session.add(
                    LiveTrade(
                        order_id=order.id,
                        symbol=symbol,
                        side=side.lower(),
                        price=price,
                        quantity=quantity,
                        trade_time=utcnow(),
                    )
                )
                self._update_position(symbol, side.lower(), price, quantity)

        self.uow.replay_records.append(
            symbol=symbol,
            strategy_key=strategy_key,
            recommendation_level=recommendation_level,
            source_type="live_order",
            payload={
                "order_id": order.id,
                "status": order.status,
                "side": side.lower(),
                "price": price,
                "quantity": quantity,
                "manual_ack": manual_ack,
                "auto_submit": auto_submit,
                "is_paper": False,
                "is_live": True,
            },
        )
        self._audit("live.place", f"order_id={order.id}; final_status={order.status}")
        self.uow.commit()
        self.uow.refresh(order)
        return order

    def _update_position(self, symbol: str, side: str, price: float, quantity: int) -> None:
        position = self.uow.live_positions.get(symbol)
        if position is None:
            position = LivePosition(symbol=symbol, quantity=0, avg_price=0)
            self.uow.session.add(position)
            self.uow.flush()

        if side == "buy":
            new_qty = position.quantity + quantity
            position.avg_price = (
                position.avg_price * position.quantity + price * quantity
            ) / max(new_qty, 1)
            position.quantity = new_qty
        else:
            position.quantity = max(0, position.quantity - quantity)
            if position.quantity == 0:
                position.avg_price = 0
        position.updated_at = utcnow()

    def cancel(self, order_id: int) -> LiveOrder | None:
        order = self.uow.live_orders.get(order_id)
        if order is None:
            return None
        if order.status in {"filled", "cancelled", "rejected", "expired"}:
            return order
        self.broker.cancel_order(order.broker_order_id or str(order.id))
        order.status = "cancelled"
        order.updated_at = utcnow()
        self._audit("live.cancel", f"order_id={order_id}; status=cancelled")
        self.uow.commit()
        self.uow.refresh(order)
        return order

    # ------------------------------------------------------------------
    # sync and status
    # ------------------------------------------------------------------
    def sync_account(self) -> dict:
        assets = self.broker.query_assets()
        snapshot = LiveAsset(
            snapshot_time=utcnow(),
            total_assets=float(assets.get("total_assets", 0)),
            cash=float(assets.get("cash", 0)),
            market_value=float(assets.get("market_value", 0)),
        )
        self.uow.session.add(snapshot)
        self._audit("live.sync_account", detail=f"total_assets={snapshot.total_assets}")
        self.uow.commit()
        return assets

    def broker_status(self) -> dict:
        status = self.broker.ping()
        status["provider"] = self.broker.provider_name()
        self.uow.session.add(
            BrokerSessionStatus(status=status.get("status", "unknown"), detail=str(status))
        )
        self._audit("live.broker_status", detail=f"status={status.get('status', 'unknown')}")
        self.uow.commit()
        return status

    def broker_capabilities(self, provider: str | None = None) -> dict:
        broker = get_broker(provider)
        caps = broker.capabilities()
        self._audit("live.broker_capabilities", detail=f"provider={caps.get('provider', 'unknown')}")
        self.uow.commit()
        return caps

    # ------------------------------------------------------------------
    # queries
    # ------------------------------------------------------------------
    def orders(self, limit: int = 100) -> list[LiveOrder]:
        return self.uow.live_orders.recent(limit=limit)

    def trades(self, limit: int = 100) -> list[LiveTrade]:
        return self.uow.live_trades.recent(limit=limit)

    def positions(self) -> list[LivePosition]:
        return self.uow.live_positions.all_positions()

    def assets(self, limit: int = 30) -> list[LiveAsset]:
        return self.uow.live_assets.recent(limit=limit)
