"""Live trading endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app import container
from app.api.deps import get_uow
from app.schemas.trading import OrderRequest
from stock_db.repositories.unit_of_work import UnitOfWork

router = APIRouter()


@router.post("/order/preview")
def live_preview(payload: OrderRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    row = container.live(uow).preview(
        symbol=payload.symbol,
        side=payload.side,
        price=payload.price,
        quantity=payload.quantity,
        recommendation_level=payload.recommendation_level,
        manual_ack=payload.manual_ack,
        auto_submit=payload.auto_submit,
        strategy_key=payload.strategy_key,
    )
    return {"preview_id": row.id, "decision": row.decision, "summary": row.summary}


@router.post("/order")
def live_place(payload: OrderRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    row = container.live(uow).place(
        symbol=payload.symbol,
        side=payload.side,
        price=payload.price,
        quantity=payload.quantity,
        recommendation_level=payload.recommendation_level,
        manual_ack=payload.manual_ack,
        auto_submit=payload.auto_submit,
        strategy_key=payload.strategy_key,
    )
    return {"order_id": row.id, "status": row.status}


@router.post("/order/{order_id}/cancel")
def live_cancel(order_id: int, uow: UnitOfWork = Depends(get_uow)) -> dict:
    row = container.live(uow).cancel(order_id)
    if row is None:
        raise HTTPException(status_code=404, detail="order not found")
    return {"order_id": row.id, "status": row.status}


@router.get("/orders")
def live_orders(uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.live(uow).orders()
    return {
        "items": [
            {
                "order_id": row.id,
                "symbol": row.symbol,
                "side": row.side,
                "price": row.price,
                "quantity": row.quantity,
                "status": row.status,
            }
            for row in rows
        ]
    }


@router.get("/trades")
def live_trades(uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.live(uow).trades()
    return {
        "items": [
            {
                "trade_id": row.id,
                "order_id": row.order_id,
                "symbol": row.symbol,
                "side": row.side,
                "price": row.price,
                "quantity": row.quantity,
            }
            for row in rows
        ]
    }


@router.get("/positions")
def live_positions(uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.live(uow).positions()
    return {
        "items": [
            {"symbol": row.symbol, "quantity": row.quantity, "avg_price": row.avg_price}
            for row in rows
        ]
    }


@router.get("/assets")
def live_assets(uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.live(uow).assets()
    return {
        "items": [
            {
                "snapshot_time": row.snapshot_time.isoformat(),
                "cash": row.cash,
                "market_value": row.market_value,
                "total_assets": row.total_assets,
            }
            for row in rows
        ]
    }


@router.post("/sync/account")
def live_sync(uow: UnitOfWork = Depends(get_uow)) -> dict:
    return container.live(uow).sync_account()


@router.get("/broker/status")
def live_broker_status(uow: UnitOfWork = Depends(get_uow)) -> dict:
    return container.live(uow).broker_status()


@router.get("/broker/capabilities")
def live_broker_capabilities(provider: str | None = None, uow: UnitOfWork = Depends(get_uow)) -> dict:
    return container.live(uow).broker_capabilities(provider=provider)
