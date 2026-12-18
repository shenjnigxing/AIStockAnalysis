"""Simulation trading endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app import container
from app.api.deps import get_uow
from app.schemas.trading import PaperOrderRequest
from stock_db.repositories.unit_of_work import UnitOfWork

router = APIRouter()


@router.post("/order/preview")
def paper_preview(payload: PaperOrderRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    return container.paper(uow).preview_order(
        symbol=payload.symbol,
        side=payload.side,
        price=payload.price,
        quantity=payload.quantity,
        recommendation_level=payload.recommendation_level,
    )


@router.post("/orders")
def paper_place(payload: PaperOrderRequest, uow: UnitOfWork = Depends(get_uow)) -> dict:
    order = container.paper(uow).place_order(
        symbol=payload.symbol,
        side=payload.side,
        price=payload.price,
        quantity=payload.quantity,
        recommendation_level=payload.recommendation_level,
    )
    return {"order_id": order.id, "status": order.status}


@router.post("/orders/{order_id}/cancel")
def paper_cancel(order_id: int, uow: UnitOfWork = Depends(get_uow)) -> dict:
    order = container.paper(uow).cancel_order(order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="order not found")
    return {"order_id": order.id, "status": order.status}


@router.get("/orders")
def paper_orders(uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.paper(uow).list_orders()
    return {
        "items": [
            {
                "order_id": row.id,
                "symbol": row.symbol,
                "side": row.side,
                "status": row.status,
                "price": row.price,
                "quantity": row.quantity,
            }
            for row in rows
        ]
    }


@router.get("/trades")
def paper_trades(uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.paper(uow).list_trades()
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
def paper_positions(uow: UnitOfWork = Depends(get_uow)) -> dict:
    rows = container.paper(uow).list_positions()
    return {
        "items": [
            {"symbol": row.symbol, "quantity": row.quantity, "avg_price": row.avg_price}
            for row in rows
        ]
    }


@router.get("/assets")
def paper_assets(uow: UnitOfWork = Depends(get_uow)) -> dict:
    return container.paper(uow).latest_asset()


@router.get("/pnl")
def paper_pnl(uow: UnitOfWork = Depends(get_uow)) -> dict:
    asset = container.paper(uow).latest_asset()
    return {"daily_pnl": asset["daily_pnl"], "total_pnl": asset["total_pnl"]}
