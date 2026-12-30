from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class StreamChannel(StrEnum):
    """Canonical Layer 2 event streams across PROJECT J.A.R.V.I.S."""

    VOICE_EVENTS = "jarvis:voice.events"
    TASK_LIFECYCLE = "jarvis:task.lifecycle"
    LIVE_FEEDS = "jarvis:live.feeds"
    SECURITY_AUDIT = "jarvis:security.audit"
    TELEMETRY_60HZ = "jarvis:telemetry.60hz"


class BusEvent(BaseModel):
    """Immutable typed event envelope transported over the EventBus."""

    model_config = ConfigDict(frozen=True)

    event_id: UUID = Field(default_factory=uuid4)
    stream: StreamChannel
    event_type: str
    producer: str
    payload: dict[str, Any] = Field(default_factory=dict)
    correlation_id: str | None = None
    sequence_id: int | None = None
    published_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
