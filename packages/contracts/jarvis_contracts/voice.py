from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from .enums import ConversationMode, PersonalityProfile, WakeWordTrigger


class VoiceProvider(StrEnum):
    ELEVENLABS = "elevenlabs"
    PIPER_LOCAL = "piper_local"


class InterruptSource(StrEnum):
    GLOBAL_F9 = "global_f9"
    VOICE_BARGE_IN = "voice_barge_in"
    STAND_DOWN_MACRO = "stand_down_macro"
    UI_BUTTON = "ui_button"


class WakeWordConfig(BaseModel):
    """Dual-tier wake-word thresholds to prevent false triggers on single-syllable 'J'."""

    model_config = ConfigDict(validate_assignment=True)

    enabled_triggers: list[WakeWordTrigger] = Field(
        default_factory=lambda: [
            WakeWordTrigger.HEY_JARVIS,
            WakeWordTrigger.JARVIS,
            WakeWordTrigger.HEY_J,
            WakeWordTrigger.J,
            WakeWordTrigger.DADDYS_HOME,
        ]
    )
    default_threshold: float = Field(default=0.65, ge=0.1, le=0.99)
    short_trigger_idle_threshold: float = Field(default=0.88, ge=0.5, le=0.99)
    short_trigger_active_threshold: float = Field(default=0.62, ge=0.3, le=0.95)
    short_trigger_trailing_pause_ms: int = Field(default=220, ge=50, le=1000)
    vad_aggressiveness: int = Field(default=2, ge=0, le=3)


class PersonalityParameters(BaseModel):
    """User-configurable behavioural sliders (Section 3.2 & 3.3)."""

    profile: PersonalityProfile = PersonalityProfile.MATURE
    formality: float = Field(default=0.65, ge=0.0, le=1.0)
    humour_frequency: float = Field(default=0.45, ge=0.0, le=1.0)
    response_length: float = Field(default=0.40, ge=0.0, le=1.0)
    assertiveness: float = Field(default=0.60, ge=0.0, le=1.0)
    conversational_warmth: float = Field(default=0.65, ge=0.0, le=1.0)
    technical_detail: float = Field(default=0.75, ge=0.0, le=1.0)
    proactive_frequency: float = Field(default=0.85, ge=0.0, le=1.0)


class VoiceSessionState(BaseModel):
    session_id: UUID = Field(default_factory=uuid4)
    mode: ConversationMode = ConversationMode.COMPANION_TALK_FIRST
    primary_provider: VoiceProvider = VoiceProvider.PIPER_LOCAL
    fallback_provider: VoiceProvider = VoiceProvider.PIPER_LOCAL
    speaking_rate: float = Field(default=1.0, ge=0.5, le=2.0)
    volume_pct: int = Field(default=75, ge=0, le=100)
    is_listening: bool = True
    is_speaking: bool = False
    mic_device_id: str | None = None
    speaker_device_id: str | None = None
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class SpeechInterruptEvent(BaseModel):
    event_id: UUID = Field(default_factory=uuid4)
    source: InterruptSource
    preserve_background_tasks: bool = True
    switch_to_quiet_mode: bool = False
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
