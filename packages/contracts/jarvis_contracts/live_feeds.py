from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from .enums import NotificationPriority


class FeedCategory(StrEnum):
    SPORTS_UNIVERSAL = "sports_universal"     # Cricket, Football, F1, Tennis, NBA, UFC, Esports...
    MARKETS_UNIVERSAL = "markets_universal"   # NIFTY/SENSEX, US equities, Crypto, Gold, Forex...
    NEWS_GLOBAL = "news_global"               # BBC & multi-network feeds
    HYPER_LOCAL = "hyper_local"               # City/area weather, traffic, local events
    WEATHER = "weather"
    TRENDING = "trending"
    CUSTOM_TOPIC = "custom_topic"


class DataFreshness(StrEnum):
    LIVE = "live"
    DELAYED = "delayed"
    STALE = "stale"
    UNAVAILABLE = "unavailable"


class LiveSubscription(BaseModel):
    """User-configurable subscription for anything with a verified live source."""

    subscription_id: UUID = Field(default_factory=uuid4)
    category: FeedCategory
    topic_key: str                            # e.g. "crypto:BTC-USD", "sport:cricket:IND", "stock:NSE:RELIANCE"
    display_label: str
    provider_name: str
    threshold_pct: float | None = Field(default=None, ge=0.01)
    notify_priority: NotificationPriority = NotificationPriority.IMPORTANT
    speak_proactively: bool = True
    pin_to_globe: bool = False
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    poll_interval_seconds: int = Field(default=60, ge=10, le=86400)
    enabled: bool = True


class LiveFeedSnapshot(BaseModel):
    """Strict data-integrity envelope (Section 15.3 — never fabricate live values)."""

    subscription_id: UUID
    category: FeedCategory
    source_name: str
    source_url: str | None = None
    status: DataFreshness
    payload: dict[str, Any] = Field(default_factory=dict)
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    error_reason: str | None = None


class ScheduledRoutineRule(BaseModel):
    """Built-in proactive routines (Section 29: 2h break, 10 PM night mode, 8 AM briefing)."""

    routine_id: str
    name: str
    trigger_type: str                         # "cron" | "continuous_work_duration" | "event"
    schedule_expr: str                        # e.g. "0 8 * * *" or "120m"
    timezone: str = "Asia/Kolkata"
    actions: list[str] = Field(default_factory=list)
    enabled: bool = True
