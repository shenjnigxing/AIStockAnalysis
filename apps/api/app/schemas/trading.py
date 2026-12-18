"""Request models for the simulation and live trading channels."""

from __future__ import annotations

from pydantic import BaseModel, Field


class OrderRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=16)
    side: str = Field(default="buy", pattern="^(buy|sell|BUY|SELL)$")
    price: float = Field(gt=0)
    quantity: int = Field(gt=0)
    recommendation_level: str = Field(default="C", pattern="^[ABCDabcd]$")
    manual_ack: bool = False
    auto_submit: bool = False
    strategy_key: str = ""


class PaperOrderRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=16)
    side: str = Field(default="buy", pattern="^(buy|sell|BUY|SELL)$")
    price: float = Field(gt=0)
    quantity: int = Field(gt=0)
    recommendation_level: str = Field(default="C", pattern="^[ABCDabcd]$")


class RiskConfigRequest(BaseModel):
    max_single_order_amount: float | None = None
    max_position_ratio: float | None = None
    max_total_position_ratio: float | None = None
    max_daily_loss: float | None = None
    max_daily_trade_count: int | None = None
    max_consecutive_losses: int | None = None
    min_recommendation_level: str | None = Field(default=None, pattern="^[ABCDabcd]$")
    trading_session_only: bool | None = None


class LiveGrayConfigRequest(BaseModel):
    live_gray_mode_enabled: bool | None = None
    live_gray_max_notional: float | None = None
    live_gray_whitelist: list[str] | None = None
    live_gray_blocklist: list[str] | None = None
    live_auto_submit: bool | None = None


class KillSwitchRequest(BaseModel):
    reason: str = ""
