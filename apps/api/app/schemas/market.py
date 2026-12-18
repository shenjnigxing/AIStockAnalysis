"""Request models for the screener, strategies and recommendations."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ScreenerFilters(BaseModel):
    min_change_pct: float | None = None
    max_change_pct: float | None = None
    min_price: float | None = None
    max_price: float | None = None
    min_amount: float | None = None
    min_volume_ratio: float | None = None
    max_volatility: float | None = None
    exclude_symbols: list[str] = Field(default_factory=list)
    top_n: int | None = Field(default=None, ge=1, le=200)


class ScreenerRunRequest(BaseModel):
    mode: str = Field(default="intraday", pattern="^(pre|intraday|post)$")
    filters: ScreenerFilters = Field(default_factory=ScreenerFilters)


class ScreenerPresetRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    params: dict[str, Any] = Field(default_factory=dict)


class ScreenerPresetUpdateRequest(BaseModel):
    params: dict[str, Any] = Field(default_factory=dict)


class StrategyEvaluateRequest(BaseModel):
    symbol: str = Field(default="", max_length=16)
    strategy_keys: list[str] | None = None
    context: dict[str, Any] = Field(default_factory=dict)


class StrategyToggleRequest(BaseModel):
    strategy_key: str = Field(min_length=1, max_length=64)
    enabled: bool = True


class StrategyParamsRequest(BaseModel):
    strategy_key: str = Field(min_length=1, max_length=64)
    version: str = "1.0.1"
    params: dict[str, Any] = Field(default_factory=dict)


class RecommendationRunRequest(BaseModel):
    market_state: str = Field(default="neutral", pattern="^(bullish|neutral|weak|panic)$")
    llm_enabled: bool = False
    llm_provider: str | None = None
