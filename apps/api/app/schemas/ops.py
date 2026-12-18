"""Request models for notifications, settings and administration."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class NotificationCreateRequest(BaseModel):
    source_type: str = "system"
    level: str = Field(default="info", pattern="^(info|warning|critical)$")
    title: str = Field(default="test notification", max_length=128)
    body: str = "test"
    dedupe_key: str = Field(default="", max_length=128)


class MarkReadRequest(BaseModel):
    ids: list[int] = Field(default_factory=list)


class NotificationSettingsRequest(BaseModel):
    notification: dict[str, Any] = Field(default_factory=dict)


class SettingsUpdateRequest(BaseModel):
    config_key: str = Field(min_length=1, max_length=64)
    config_value: dict[str, Any] = Field(default_factory=dict)


class InitStepRequest(BaseModel):
    step: str


class RestoreRequest(BaseModel):
    marker: str = ""
