from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
import os
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from jarvis_contracts import VoiceProvider, WakeWordConfig, WakeWordTrigger


class AudioDeviceKind(StrEnum):
    INPUT = "input"
    OUTPUT = "output"


class AudioDeviceInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    device_id: str
    name: str
    kind: AudioDeviceKind
    sample_rate_hz: int = Field(default=16_000, ge=8_000, le=96_000)
    channels: int = Field(default=1, ge=1, le=8)
    is_default: bool = False


class AudioFrame(BaseModel):
    """16-bit signed little-endian mono PCM audio chunk."""

    model_config = ConfigDict(frozen=True)

    pcm16_bytes: bytes
    sample_rate_hz: int = Field(default=16_000, ge=8_000, le=48_000)
    channels: int = Field(default=1, ge=1, le=2)
    transcript_hint: str | None = None
    captured_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def sample_count(self) -> int:
        bytes_per_sample = 2 * self.channels
        return len(self.pcm16_bytes) // bytes_per_sample

    @property
    def duration_ms(self) -> float:
        if self.sample_rate_hz <= 0:
            return 0.0
        return round((self.sample_count / self.sample_rate_hz) * 1000.0, 2)


class WakeWordScore(BaseModel):
    model_config = ConfigDict(frozen=True)

    trigger: WakeWordTrigger
    score: float = Field(..., ge=0.0, le=1.0)
    engine: str
    transcript_hint: str | None = None


class WakeWordDetection(BaseModel):
    """Confirmed wake-word hit published onto StreamChannel.VOICE_EVENTS."""

    model_config = ConfigDict(frozen=True)

    detection_id: UUID = Field(default_factory=uuid4)
    trigger: WakeWordTrigger
    confidence: float = Field(..., ge=0.0, le=1.0)
    threshold_applied: float = Field(..., ge=0.0, le=1.0)
    in_active_window: bool = False
    trailing_pause_ms: float = 0.0
    triggered_barge_in: bool = False
    engine: str
    detected_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def _parse_dotenv(dotenv_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not dotenv_path.is_file():
        return values
    for raw in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        val = v.strip()
        if " #" in val and not (val.startswith('"') or val.startswith("'")):
            val = val.split(" #", 1)[0].strip()
        values[k.strip()] = val.strip('"').strip("'")
    return values


class VoiceRuntimeConfig(BaseModel):
    """Local-first Voice Runtime configuration loaded from .env."""

    model_config = ConfigDict(frozen=True)

    primary_provider: VoiceProvider = VoiceProvider.PIPER_LOCAL
    fallback_provider: VoiceProvider = VoiceProvider.PIPER_LOCAL
    preferred_tts_engine: str = ""
    piper_voice_model: str = "en_GB-alan-medium"
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""
    fishaudio_api_key: str = ""
    fishaudio_voice_id: str = ""
    fishaudio_model: str = "s3-pro"
    whisper_model_size: str = "base.en"
    sample_rate_hz: int = Field(default=16_000, ge=8_000, le=48_000)
    active_conversation_window_sec: float = Field(default=15.0, ge=1.0, le=120.0)
    debounce_ms: int = Field(default=900, ge=100, le=5000)
    wake_word_config: WakeWordConfig = Field(default_factory=WakeWordConfig)

    @property
    def effective_primary_engine(self) -> str:
        raw = self.preferred_tts_engine.strip().lower()
        return raw if raw else self.primary_provider.value

    @classmethod
    def from_env(cls, dotenv_path: Path | None = None) -> VoiceRuntimeConfig:
        file_vars = _parse_dotenv(dotenv_path) if dotenv_path is not None else {}

        def get(key: str, default: str) -> str:
            return os.environ.get(key, file_vars.get(key, default)) or default

        raw_provider = get("VOICE_PRIMARY_PROVIDER", "piper").strip().lower()
        if raw_provider in {"fish_audio", "fishaudio", "fish"}:
            preferred_engine = "fish_audio"
            primary = VoiceProvider.ELEVENLABS
        elif raw_provider == "elevenlabs":
            preferred_engine = "elevenlabs"
            primary = VoiceProvider.ELEVENLABS
        else:
            preferred_engine = "piper_local"
            primary = VoiceProvider.PIPER_LOCAL

        raw_triggers = get("WAKE_WORDS", "hey_jarvis,jarvis,hey_j,j,daddys_home")
        triggers: list[WakeWordTrigger] = []
        for token in raw_triggers.split(","):
            cleaned = token.strip().lower()
            if not cleaned:
                continue
            try:
                triggers.append(WakeWordTrigger(cleaned))
            except ValueError:
                continue

        ww_cfg = WakeWordConfig(
            enabled_triggers=triggers or WakeWordConfig().enabled_triggers
        )
        return cls(
            primary_provider=primary,
            fallback_provider=VoiceProvider.PIPER_LOCAL,
            preferred_tts_engine=preferred_engine,
            piper_voice_model=get("PIPER_VOICE_MODEL", "en_GB-alan-medium"),
            elevenlabs_api_key=get("ELEVENLABS_API_KEY", ""),
            elevenlabs_voice_id=get("ELEVENLABS_VOICE_ID", ""),
            fishaudio_api_key=get("FISHAUDIO_API_KEY", ""),
            fishaudio_voice_id=get("FISHAUDIO_VOICE_ID", ""),
            fishaudio_model=get("FISHAUDIO_MODEL", "s3-pro"),
            whisper_model_size=get("WHISPER_MODEL_SIZE", "base.en"),
            active_conversation_window_sec=float(get("VOICE_ACTIVE_WINDOW_SEC", "15.0")),
            wake_word_config=ww_cfg,
        )
