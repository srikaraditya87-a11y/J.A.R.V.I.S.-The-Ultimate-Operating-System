"""Layer 0 contracts for Voice Runtime, Wake Words, and Tone Well-Being Pulse."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from .enums import VoiceMode, WakeWord


class VoiceEvent(BaseModel):
    """Event published on `jarvis:voice.events`."""

    event_id: str = Field(..., min_length=4, max_length=64)
    session_id: str = Field(..., min_length=4, max_length=64)
    event_type: str = Field(
        ...,
        min_length=2,
        max_length=64,
        description="wake_word | barge_in | f9_kill | stand_down | stt_final | tts_start | tts_stop",
    )
    wake_word: Optional[WakeWord] = None
    transcript: Optional[str] = None
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    false_trigger_guard_passed: bool = True
    latency_ms: Optional[int] = Field(default=None, ge=0)
    occurred_at: datetime

    class Config:
        extra = "forbid"


class VoiceSessionState(BaseModel):
    """Active voice runtime session state."""

    session_id: str = Field(..., min_length=4, max_length=64)
    mode: VoiceMode = VoiceMode.COMPANION_TALK_FIRST
    is_listening: bool = True
    is_speaking: bool = False
    tts_provider: str = Field(default="piper_offline")
    stt_provider: str = Field(default="faster_whisper")
    j_short_wake_enabled: bool = Field(
        default=False,
        description="Single-letter 'J' trigger starts disabled until mic calibration in Phase 4.",
    )
    last_interrupt_reason: Optional[str] = None
    updated_at: datetime

    class Config:
        extra = "forbid"


class TonePulseSnapshot(BaseModel):
    """Opt-in local conversational tone & session fatigue gauge (strictly non-medical)."""

    snapshot_id: str = Field(..., min_length=4, max_length=64)
    opt_in_enabled: bool = False
    session_minutes: int = Field(default=0, ge=0)
    fatigue_score: float = Field(default=0.0, ge=0.0, le=1.0)
    tone_label: str = Field(default="neutral", max_length=40)
    non_medical_disclaimer: str = Field(
        default="Informational pacing signal only; not a medical or clinical assessment."
    )
    suggested_break: bool = False
    captured_at: datetime

    class Config:
        extra = "forbid"
