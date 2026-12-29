"""Layer 0 contracts for Universal Live Feeds and 5+ Continent World Clocks."""

from __future__ import annotations

from datetime import datetime
from typing import Dict, Optional

from pydantic import BaseModel, Field

from .enums import LiveFeedType


class LiveFeedEvent(BaseModel):
    """Real-time tick published on `jarvis:live.feeds`."""

    feed_id: str = Field(..., min_length=4, max_length=64)
    feed_type: LiveFeedType
    source: str = Field(..., min_length=2, max_length=80)
    headline: str = Field(..., min_length=1, max_length=300)
    symbol_or_topic: Optional[str] = None
    numeric_value: Optional[float] = None
    delta_percent: Optional[float] = None
    is_live: bool = True
    metadata: Dict[str, str] = Field(default_factory=dict)
    observed_at: datetime

    class Config:
        extra = "forbid"


class LiveSubscription(BaseModel):
    """User-configurable proactive alert rule for live feeds."""

    subscription_id: str = Field(..., min_length=4, max_length=64)
    feed_type: LiveFeedType
    topic: str = Field(..., min_length=1, max_length=120)
    threshold_percent: Optional[float] = Field(default=None, ge=0.0)
    verbal_alert_enabled: bool = True
    cooldown_seconds: int = Field(default=300, ge=0, le=86400)
    enabled: bool = True

    class Config:
        extra = "forbid"


class WorldClockEntry(BaseModel):
    """World clock definition for the Home HUD (5+ continents)."""

    clock_id: str = Field(..., min_length=2, max_length=40)
    label: str = Field(..., min_length=2, max_length=80)
    continent: str = Field(..., min_length=2, max_length=40)
    iana_timezone: str = Field(..., min_length=3, max_length=80)
    is_primary: bool = False

    class Config:
        extra = "forbid"
