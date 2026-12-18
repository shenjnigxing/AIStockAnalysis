"""Request and response models for the research pipeline."""

from __future__ import annotations

from pydantic import BaseModel, Field


class PipelineRunRequest(BaseModel):
    """Parameters of one end to end research run."""

    symbols: list[str] | None = Field(
        default=None,
        description="Optional research universe; empty means the configured universe.",
    )
    market_state: str = Field(default="neutral", pattern="^(bullish|neutral|weak|panic)$")
    llm_enabled: bool = False
    top_n: int = Field(default=20, ge=1, le=200)
    lookback_days: int = Field(default=120, ge=30, le=1000)
