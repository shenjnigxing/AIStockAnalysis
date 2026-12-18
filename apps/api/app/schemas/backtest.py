"""Request models for the backtest centre."""

from __future__ import annotations

from pydantic import BaseModel, Field


class BacktestRunRequest(BaseModel):
    name: str = ""
    type: str = Field(default="strategy", pattern="^(strategy|recommendation|compare)$")
    symbol: str = Field(default="000001", max_length=16)
    strategy_key: str | None = Field(default=None, min_length=1, max_length=64)
    market_state: str = Field(default="neutral", pattern="^(bullish|neutral|weak|panic)$")
    strategy_params: dict = Field(default_factory=dict)
    start_date: str | None = None
    end_date: str | None = None
    initial_cash: float = Field(default=1_000_000, gt=0)
    position_limit: float = Field(default=0.3, ge=0.01, le=1.0)
    commission: float = Field(default=0.0003, ge=0, le=0.01)
    stamp_tax: float | None = Field(default=None, ge=0, le=0.01)
    slippage: float = Field(default=0.0008, ge=0, le=0.05)
    market_impact_bps: float = Field(default=5.0, ge=0, le=100)
    max_participation_rate: float = Field(default=0.1, gt=0, le=0.3)
    stop_loss: float = Field(default=0.06, gt=0, le=0.5)
    take_profit: float = Field(default=0.14, gt=0, le=1.0)


class BacktestCompareRequest(BaseModel):
    left_job_id: int
    right_job_id: int


class WalkForwardRunRequest(BacktestRunRequest):
    strategy_key: str = Field(min_length=1, max_length=64)
