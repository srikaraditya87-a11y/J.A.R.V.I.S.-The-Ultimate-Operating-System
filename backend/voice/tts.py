from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
from collections.abc import AsyncIterator
import json
import re
import shutil
import time
from urllib import error as urllib_error
from urllib import request as urllib_request

from pydantic import BaseModel, ConfigDict

from jarvis_contracts import ConversationMode, VoiceProvider, VoiceSessionState

from backend.bus import BusEvent, EventBus, StreamChannel
from backend.security import LockdownController
from backend.storage import SettingsRepository

VOICE_SESSION_SETTINGS_KEY = "voice.session_state"
VOICE_PROVIDER_PREFS_KEY = "voice.provider_preferences"

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


class TTSProviderError(RuntimeError):
    """Raised when a TTS provider fails or is unavailable."""


class AudioOutputChunk(BaseModel):
    model_config = ConfigDict(frozen=True)

    chunk_index: int
    audio_bytes: bytes
    mime_type: str = "audio/pcm"
    provider: VoiceProvider
    engine_name: str = ""
    voice_id: str
    text_segment: str
    is_final: bool = False


class SpeechSynthesisResult(BaseModel):
    completed: bool
    interrupted: bool = False
    provider_used: VoiceProvider
    engine_used: str = ""
    fallback_used: bool = False
    voice_id: str
    chunks_emitted: int = 0
    spoken_text: str = ""
    remaining_text: str = ""
    latency_ms: float = 0.0
    error: str | None = None


def split_speech_segments(text: str) -> list[str]:
    """Splits text into natural low-latency sentence segments for streaming synthesis."""
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return []
    parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(cleaned) if p.strip()]
    return parts or [cleaned]


class BaseTTSProvider(ABC):
    """Adapter contract keeping voice synthesis independent of PersonalityEngine."""

    provider_type: VoiceProvider
    is_cloud: bool
    engine_name: str = ""

    @property
    def resolved_engine_name(self) -> str:
        return self.engine_name.strip().lower() or self.provider_type.value

    @abstractmethod
    async def is_available(self) -> bool:
        """Returns True when this TTS provider can synthesize audio."""

    @abstractmethod
    async def synthesize_segment(
        self,
        text: str,
        *,
        voice_id: str,
        speaking_rate: float = 1.0,
    ) -> tuple[bytes, str]:
        """Synthesizes one speech segment and returns `(audio_bytes, mime_type)`."""


class FishAudioTTSProvider(BaseTTSProvider):
    """Cloud TTS adapter for Fish Audio s3-pro (credentials strictly from .env/Vault)."""

    provider_type = VoiceProvider.ELEVENLABS
    engine_name = "fish_audio"
    is_cloud = True

    def __init__(
        self,
        api_key: str,
        *,
        default_voice_id: str = "",
        model: str = "s3-pro",
        base_url: str = "https://api.fish.audio",
        timeout_seconds: float = 20.0,
    ) -> None:
        self._api_key = api_key.strip()
        self._default_voice_id = default_voice_id.strip()
        self._model = model.strip() or "s3-pro"
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds

    def _auth_headers(self) -> dict[str, str]:
        if not self._api_key:
            return {}
        return {
            "Authorization": f"Bearer {self._api_key}",
            "model": self._model,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        }

    async def is_available(self) -> bool:
        return bool(self._api_key and self._default_voice_id)

    async def synthesize_segment(
        self,
        text: str,
        *,
        voice_id: str,
        speaking_rate: float = 1.0,
    ) -> tuple[bytes, str]:
        if not self._api_key:
            raise TTSProviderError("FISHAUDIO_API_KEY is not configured.")
        target_voice = (voice_id or self._default_voice_id).strip()
        if not target_voice:
            raise TTSProviderError("FISHAUDIO_VOICE_ID is required for Fish Audio synthesis.")

        url = f"{self._base_url}/v1/tts"
        payload = {
            "text": text,
            "reference_id": target_voice,
            "format": "mp3",
            "prosody": {"speed": round(max(0.5, min(2.0, speaking_rate)), 2)},
        }

        def _post() -> bytes:
            req = urllib_request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers=self._auth_headers(),
                method="POST",
            )
            try:
                with urllib_request.urlopen(req, timeout=self._timeout) as resp:
                    return resp.read()
            except urllib_error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:240]
                raise TTSProviderError(f"Fish Audio HTTP {exc.code}: {detail}") from exc
            except Exception as exc:
                raise TTSProviderError(f"Fish Audio transport error: {exc}") from exc

        audio = await asyncio.to_thread(_post)
        return audio, "audio/mpeg"


class ElevenLabsTTSProvider(BaseTTSProvider):
    """Cloud streaming adapter for ElevenLabs (credentials strictly from .env/Vault)."""

    provider_type = VoiceProvider.ELEVENLABS
    engine_name = "elevenlabs"
    is_cloud = True

    def __init__(
        self,
        api_key: str,
        *,
        default_voice_id: str = "",
        model_id: str = "eleven_turbo_v2_5",
        base_url: str = "https://api.elevenlabs.io/v1",
        timeout_seconds: float = 20.0,
    ) -> None:
        self._api_key = api_key.strip()
        self._default_voice_id = default_voice_id.strip()
        self._model_id = model_id
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds

    def _auth_headers(self) -> dict[str, str]:
        if not self._api_key:
            return {}
        return {
            "xi-api-key": self._api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        }

    async def is_available(self) -> bool:
        return bool(self._api_key)

    async def synthesize_segment(
        self,
        text: str,
        *,
        voice_id: str,
        speaking_rate: float = 1.0,
    ) -> tuple[bytes, str]:
        if not self._api_key:
            raise TTSProviderError("ELEVENLABS_API_KEY is not configured.")
        target_voice = (voice_id or self._default_voice_id).strip()
        if not target_voice:
            raise TTSProviderError(
                "ELEVENLABS_VOICE_ID is required. Configure a supported voice in Settings or .env."
            )

        url = f"{self._base_url}/text-to-speech/{target_voice}/stream"
        payload = {
            "text": text,
            "model_id": self._model_id,
            "voice_settings": {
                "stability": 0.55,
                "similarity_boost": 0.75,
                "speed": max(0.7, min(1.2, speaking_rate)),
            },
        }

        def _post() -> bytes:
            req = urllib_request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers=self._auth_headers(),
                method="POST",
            )
            try:
                with urllib_request.urlopen(req, timeout=self._timeout) as resp:
                    return resp.read()
            except urllib_error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:240]
                raise TTSProviderError(f"ElevenLabs HTTP {exc.code}: {detail}") from exc
            except Exception as exc:
                raise TTSProviderError(f"ElevenLabs transport error: {exc}") from exc

        audio = await asyncio.to_thread(_post)
        return audio, "audio/mpeg"


class PiperLocalTTSProvider(BaseTTSProvider):
    """Offline local Piper TTS fallback defaulting to crisp British male en_GB-alan-medium."""

    provider_type = VoiceProvider.PIPER_LOCAL
    engine_name = "piper_local"
    is_cloud = False

    def __init__(
        self,
        voice_model: str = "en_GB-alan-medium",
        *,
        piper_binary: str = "piper",
    ) -> None:
        self._voice_model = voice_model
        self._piper_binary = piper_binary

    async def is_available(self) -> bool:
        return shutil.which(self._piper_binary) is not None

    async def synthesize_segment(
        self,
        text: str,
        *,
        voice_id: str,
        speaking_rate: float = 1.0,
    ) -> tuple[bytes, str]:
        binary = shutil.which(self._piper_binary)
        if binary is None:
            raise TTSProviderError(
                f"Local Piper binary '{self._piper_binary}' not found in PATH."
            )
        model = (voice_id or self._voice_model).strip()
        length_scale = round(1.0 / max(0.5, min(2.0, speaking_rate)), 3)

        proc = await asyncio.create_subprocess_exec(
            binary,
            "--model",
            model,
            "--length_scale",
            str(length_scale),
            "--output-raw",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate(input=(text + "\n").encode("utf-8"))
        if proc.returncode != 0:
            err = stderr.decode("utf-8", errors="replace")[:240]
            raise TTSProviderError(f"Piper exited with code {proc.returncode}: {err}")
        return stdout, "audio/pcm"


class VoiceTTSRouter:
    """Manages 3-tier provider switching (Fish Audio -> ElevenLabs -> Piper), lockdown & streaming TTS."""

    def __init__(
        self,
        settings: SettingsRepository,
        bus: EventBus,
        *,
        config: VoiceRuntimeConfig | None = None,
        lockdown: LockdownController | None = None,
    ) -> None:
        self._settings = settings
        self._bus = bus
        self._config = config or VoiceRuntimeConfig()
        self._lockdown = lockdown
        self._providers: dict[str, BaseTTSProvider] = {}
        self._preferred_engine: str = self._config.effective_primary_engine
        self._session_state = VoiceSessionState(
            mode=ConversationMode.COMPANION_TALK_FIRST,
            primary_provider=self._config.primary_provider,
            fallback_provider=self._config.fallback_provider,
        )
        self._voice_ids: dict[str, str] = {
            "fish_audio": self._config.fishaudio_voice_id,
            VoiceProvider.ELEVENLABS.value: self._config.elevenlabs_voice_id,
            VoiceProvider.PIPER_LOCAL.value: self._config.piper_voice_model,
        }
        self._started = False

    @property
    def session_state(self) -> VoiceSessionState:
        return self._session_state

    @property
    def preferred_engine(self) -> str:
        return self._preferred_engine

    def register_provider(self, provider: BaseTTSProvider, *, engine_key: str | None = None) -> None:
        key = (engine_key or provider.resolved_engine_name).strip().lower()
        self._providers[key] = provider

    def get_voice_id(self, provider: VoiceProvider | str) -> str:
        key = provider.value if isinstance(provider, VoiceProvider) else str(provider).strip().lower()
        return self._voice_ids.get(key, "")

    async def start(self) -> None:
        saved_state = await self._settings.get_setting(VOICE_SESSION_SETTINGS_KEY)
        if saved_state is not None:
            self._session_state = VoiceSessionState.model_validate(saved_state)

        saved_voices = await self._settings.get_setting(VOICE_PROVIDER_PREFS_KEY)
        if isinstance(saved_voices, dict):
            for key, val in saved_voices.items():
                if key == "preferred_engine":
                    self._preferred_engine = str(val).strip().lower()
                else:
                    self._voice_ids[str(key).strip().lower()] = str(val)
        self._started = True

    async def stop(self) -> None:
        self._started = False

    async def update_audio_settings(
        self,
        *,
        primary_provider: VoiceProvider | None = None,
        preferred_engine: str | None = None,
        speaking_rate: float | None = None,
        volume_pct: int | None = None,
        mic_device_id: str | None = None,
        speaker_device_id: str | None = None,
        elevenlabs_voice_id: str | None = None,
        fishaudio_voice_id: str | None = None,
        piper_voice_model: str | None = None,
    ) -> VoiceSessionState:
        updates: dict[str, object] = {}
        if primary_provider is not None:
            updates["primary_provider"] = primary_provider
            if preferred_engine is None:
                self._preferred_engine = primary_provider.value
        if preferred_engine is not None:
            self._preferred_engine = preferred_engine.strip().lower()
        if speaking_rate is not None:
            updates["speaking_rate"] = speaking_rate
        if volume_pct is not None:
            updates["volume_pct"] = volume_pct
        if mic_device_id is not None:
            updates["mic_device_id"] = mic_device_id
        if speaker_device_id is not None:
            updates["speaker_device_id"] = speaker_device_id

        if updates:
            merged = self._session_state.model_dump()
            merged.update(updates)
            self._session_state = VoiceSessionState.model_validate(merged)
            await self._settings.set_setting(
                VOICE_SESSION_SETTINGS_KEY, self._session_state.model_dump(mode="json")
            )

        if elevenlabs_voice_id is not None:
            self._voice_ids[VoiceProvider.ELEVENLABS.value] = elevenlabs_voice_id.strip()
        if fishaudio_voice_id is not None:
            self._voice_ids["fish_audio"] = fishaudio_voice_id.strip()
        if piper_voice_model is not None:
            self._voice_ids[VoiceProvider.PIPER_LOCAL.value] = piper_voice_model.strip()

        if any(
            x is not None
            for x in (
                elevenlabs_voice_id,
                fishaudio_voice_id,
                piper_voice_model,
                preferred_engine,
                primary_provider,
            )
        ):
            await self._settings.set_setting(
                VOICE_PROVIDER_PREFS_KEY,
                {**self._voice_ids, "preferred_engine": self._preferred_engine},
            )

        return self._session_state

    def _is_cloud_blocked(self) -> bool:
        return bool(
            self._lockdown is not None
            and self._lockdown.is_active
            and self._lockdown.state.outbound_integrations_frozen
        )

    def _candidate_order(self) -> list[tuple[str, bool]]:
        """Returns ordered `(engine_key, is_fallback)` respecting Emergency Lockdown."""
        preferred = self._preferred_engine
        fallback = self._session_state.fallback_provider.value

        if preferred == "fish_audio":
            raw_sequence = ["fish_audio", VoiceProvider.ELEVENLABS.value, fallback]
        elif preferred == VoiceProvider.ELEVENLABS.value:
            raw_sequence = [VoiceProvider.ELEVENLABS.value, "fish_audio", fallback]
        else:
            raw_sequence = [preferred, fallback]

        order: list[tuple[str, bool]] = []
        for idx, engine_key in enumerate(raw_sequence):
            if any(existing == engine_key for existing, _ in order):
                continue
            adapter = self._providers.get(engine_key)
            if adapter is None:
                continue
            if adapter.is_cloud and self._is_cloud_blocked():
                continue
            order.append((engine_key, idx > 0 or engine_key != preferred))
        return order

    async def stream_speech(
        self,
        text: str,
        *,
        abort_event: asyncio.Event | None = None,
    ) -> AsyncIterator[AudioOutputChunk]:
        """Yields interruptible audio chunks with automatic cloud -> local Piper fallback."""
        segments = split_speech_segments(text)
        if not segments:
            return

        candidates = self._candidate_order()
        if not candidates:
            raise TTSProviderError("No eligible TTS provider available.")

        rate = self._session_state.speaking_rate
        emitted_idx = 0

        for seg_idx, segment in enumerate(segments):
            if abort_event is not None and abort_event.is_set():
                return

            last_error: Exception | None = None
            chunk_ready: AudioOutputChunk | None = None

            for engine_key, _is_fb in candidates:
                if abort_event is not None and abort_event.is_set():
                    return
                provider = self._providers[engine_key]
                voice_id = self._voice_ids.get(engine_key, "")
                try:
                    audio_bytes, mime = await provider.synthesize_segment(
                        segment, voice_id=voice_id, speaking_rate=rate
                    )
                    chunk_ready = AudioOutputChunk(
                        chunk_index=emitted_idx,
                        audio_bytes=audio_bytes,
                        mime_type=mime,
                        provider=provider.provider_type,
                        engine_name=engine_key,
                        voice_id=voice_id,
                        text_segment=segment,
                        is_final=(seg_idx == len(segments) - 1),
                    )
                    break
                except Exception as exc:
                    last_error = exc
                    continue

            if chunk_ready is None:
                raise TTSProviderError(
                    f"All TTS providers failed on segment {seg_idx}: {last_error}"
                )

            if abort_event is not None and abort_event.is_set():
                return

            emitted_idx += 1
            yield chunk_ready

    async def synthesize_all(
        self,
        text: str,
        *,
        abort_event: asyncio.Event | None = None,
    ) -> tuple[SpeechSynthesisResult, list[AudioOutputChunk]]:
        t0 = time.perf_counter()
        segments = split_speech_segments(text)
        chunks: list[AudioOutputChunk] = []
        spoken_segments: list[str] = []
        provider_used = self._session_state.primary_provider
        engine_used = self._preferred_engine
        voice_used = self._voice_ids.get(engine_used, "")

        try:
            async for chunk in self.stream_speech(text, abort_event=abort_event):
                chunks.append(chunk)
                spoken_segments.append(chunk.text_segment)
                provider_used = chunk.provider
                engine_used = chunk.engine_name or chunk.provider.value
                voice_used = chunk.voice_id
                if abort_event is not None and abort_event.is_set():
                    break
        except Exception as exc:
            return (
                SpeechSynthesisResult(
                    completed=False,
                    interrupted=False,
                    provider_used=provider_used,
                    engine_used=engine_used,
                    fallback_used=(engine_used != self._preferred_engine),
                    voice_id=voice_used,
                    chunks_emitted=len(chunks),
                    spoken_text=" ".join(spoken_segments),
                    remaining_text=" ".join(segments[len(spoken_segments) :]),
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    error=str(exc),
                ),
                chunks,
            )

        interrupted = bool(abort_event is not None and abort_event.is_set()) or (
            len(spoken_segments) < len(segments)
        )
        res = SpeechSynthesisResult(
            completed=not interrupted,
            interrupted=interrupted,
            provider_used=provider_used,
            engine_used=engine_used,
            fallback_used=(engine_used != self._preferred_engine),
            voice_id=voice_used,
            chunks_emitted=len(chunks),
            spoken_text=" ".join(spoken_segments),
            remaining_text=" ".join(segments[len(spoken_segments) :]),
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.VOICE_EVENTS,
                    event_type="tts.completed" if res.completed else "tts.interrupted",
                    producer="voice.tts",
                    payload={
                        "provider": res.provider_used.value,
                        "engine_used": res.engine_used,
                        "fallback_used": res.fallback_used,
                        "chunks_emitted": res.chunks_emitted,
                        "interrupted": res.interrupted,
                        "latency_ms": res.latency_ms,
                    },
                )
            )
        return res, chunks

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "VoiceTTSRouter is stopped."
        names = sorted(self._providers.keys())
        return (
            True,
            f"VoiceTTSRouter active (preferred={self._preferred_engine}, "
            f"providers={names}, cloud_blocked={self._is_cloud_blocked()}).",
        )
