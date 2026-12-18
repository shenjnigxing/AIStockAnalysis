"""Canonical state vocabularies.

The state machines are defined in the product requirements; these enums are the
single place where the allowed values are written down.
"""

from __future__ import annotations

from enum import Enum


class StrEnum(str, Enum):
    """String enum that serialises to its value."""

    def __str__(self) -> str:  # pragma: no cover - trivial
        return str(self.value)


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"


class OrderStatus(StrEnum):
    # Simulation orders
    CREATED = "created"
    SUBMITTED = "submitted"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCEL_REQUESTED = "cancel_requested"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    EXPIRED = "expired"
    # Live orders additionally
    DRAFT = "draft"
    PREVIEWED = "previewed"
    ACCEPTED = "accepted"
    SYNC_ERROR = "sync_error"


class RecommendationLevel(StrEnum):
    A = "A"
    B = "B"
    C = "C"
    D = "D"


class MarketState(StrEnum):
    BULLISH = "bullish"
    NEUTRAL = "neutral"
    WEAK = "weak"
    PANIC = "panic"


class RiskDecision(StrEnum):
    PASS = "pass"
    PASS_WITH_WARNING = "pass_with_warning"
    MANUAL_REVIEW_REQUIRED = "manual_review_required"
    REJECT = "reject"


class RiskRuleLevel(StrEnum):
    HARD_REJECT = "hard_reject"
    SOFT_WARNING = "soft_warning"
    MANUAL_REVIEW = "manual_review"
    MONITOR_ONLY = "monitor_only"


class SyncJobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL_FAILED = "partial_failed"
    FAILED = "failed"
    RETRYING = "retrying"
    CANCELLED = "cancelled"


class StrategyCategory(StrEnum):
    EMOTION = "emotion"
    TREND = "trend"
    VOLUME_PRICE = "volume_price"
    FUND = "fund"
    EVENT = "event"
    GENERIC = "generic"


class NotificationLevel(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class NotificationStatus(StrEnum):
    UNREAD = "unread"
    READ = "read"
    ARCHIVED = "archived"


class StrategyLifecycle(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    ENABLED = "enabled"
    DISABLED = "disabled"
    DEPRECATED = "deprecated"
