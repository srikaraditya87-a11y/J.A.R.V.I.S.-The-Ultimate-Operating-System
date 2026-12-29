from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class ExpenseRecord(BaseModel):
    """Voice-logged personal spending entry (Section 31, under Agent 09)."""

    expense_id: UUID = Field(default_factory=uuid4)
    amount: Decimal = Field(..., gt=Decimal("0"))
    currency: str = Field(default="INR", min_length=3, max_length=3)
    category: str                             # e.g. "food", "transport", "tech", "books"
    description: str
    payment_method: str | None = None         # e.g. "UPI", "card", "cash"
    logged_via: str = "voice"
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class IdeaCaptureEntry(BaseModel):
    """Zero-friction Idea Capture Bank record (Section 31, under Agent 11)."""

    idea_id: UUID = Field(default_factory=uuid4)
    title: str
    body: str
    domain_tags: list[str] = Field(default_factory=list)
    related_project: str | None = None
    priority: int = Field(default=3, ge=1, le=5)
    archived: bool = False
    captured_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ConversationalToneState(StrEnum):
    CALM_FOCUSED = "calm_focused"
    FORMAL_NEUTRAL = "formal_neutral"
    RUSHED_TERSE = "rushed_terse"
    FRUSTRATED_STRESSED = "frustrated_stressed"
    FATIGUED_LATE_HOURS = "fatigued_late_hours"


class WellbeingTonePulse(BaseModel):
    """Opt-in, local-only, strictly non-medical tone & fatigue indicator (Section 32)."""

    pulse_id: UUID = Field(default_factory=uuid4)
    opt_in_enabled: bool = True
    detected_tone: ConversationalToneState = ConversationalToneState.FORMAL_NEUTRAL
    continuous_work_minutes: int = Field(default=0, ge=0)
    is_late_night_session: bool = False
    recommended_assistant_style: str = "composed_concise"
    suggest_break: bool = False
    disclaimer: str = "Non-medical local heuristic based solely on text/session signals."
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class OvernightResearchJob(BaseModel):
    """Sleep-queued deep research piped into the 8:00 AM Morning Briefing (Section 31)."""

    job_id: UUID = Field(default_factory=uuid4)
    topic: str
    focus_questions: list[str] = Field(default_factory=list)
    deliver_in_morning_briefing: bool = True
    briefing_time_local: str = "08:00"
    status: str = "queued"
    report_memory_id: UUID | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class LaptopNavigationSession(BaseModel):
    """Reserved contract for Section 9.6 ('Use my laptop') — currently ON HOLD."""

    session_id: UUID = Field(default_factory=uuid4)
    feature_status: str = "ON_HOLD"
    active: bool = False
    grid_overlay_enabled: bool = False
    require_confirmation_for_clicks: bool = True
