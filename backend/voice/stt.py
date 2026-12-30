from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
from datetime import UTC, datetime
import io
import time
import wave

from pydantic import BaseModel, ConfigDict, Field

from .models import AudioFrame
from .vad import EnergyVAD, VADFrameResult


class STTProviderError(RuntimeError):
    """Raised when a speech recognition backend fails or is unavailable."""


class TranscriptChunk(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    is_final: bool = True
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    language: str = "en"
    engine: str
    latency_ms: float = 0.0
    transcribed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def _pcm16_to_wav_bytes(pcm16_bytes: bytes, sample_rate_hz: int, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate_hz)
        wf.writeframes(pcm16_bytes)
    return buf.getvalue()


class BaseSTTProvider(ABC):
    """Adapter contract for local and future streaming STT engines."""

    engine_name: str

    @abstractmethod
    async def is_available(self) -> bool:
        """Returns True when the local STT model/runtime is ready."""

    @abstractmethod
    async def transcribe(
        self,
        pcm16_bytes: bytes,
        *,
        sample_rate_hz: int = 16_000,
        language: str = "en",
        transcript_hints: list[str] | None = None,
    ) -> TranscriptChunk:
        """Transcribes buffered 16-bit PCM audio into a structured transcript."""


class FasterWhisperSTTProvider(BaseSTTProvider):
    """Local offline faster-whisper adapter (lazy-loaded on first use)."""

    engine_name = "faster_whisper"

    def __init__(
        self,
        model_size: str = "base.en",
        *,
        device: str = "auto",
        compute_type: str = "int8",
    ) -> None:
        self._model_size = model_size
        self._device = device
        self._compute_type = compute_type
        self._model: object | None = None

    def _ensure_model(self) -> object:
        if self._model is not None:
            return self._model
        try:
            from faster_whisper import WhisperModel  # type: ignore[import-not-found]
        except ImportError as exc:
            raise STTProviderError(
                "faster-whisper is not installed. Install faster-whisper on your Windows/WSL2 host."
            ) from exc
        self._model = WhisperModel(
            self._model_size, device=self._device, compute_type=self._compute_type
        )
        return self._model

    async def is_available(self) -> bool:
        try:
            import faster_whisper  # type: ignore[import-not-found]  # noqa: F401

            return True
        except ImportError:
            return False

    async def transcribe(
        self,
        pcm16_bytes: bytes,
        *,
        sample_rate_hz: int = 16_000,
        language: str = "en",
        transcript_hints: list[str] | None = None,
    ) -> TranscriptChunk:
        if not pcm16_bytes:
            return TranscriptChunk(
                text="", is_final=True, confidence=0.0, language=language, engine=self.engine_name
            )
        t0 = time.perf_counter()

        def _run() -> tuple[str, float]:
            model = self._ensure_model()
            wav_io = io.BytesIO(_pcm16_to_wav_bytes(pcm16_bytes, sample_rate_hz))
            segments, _info = model.transcribe(  # type: ignore[attr-defined]
                wav_io, language=language, beam_size=3, vad_filter=False
            )
            parts: list[str] = []
            probs: list[float] = []
            for seg in segments:
                txt = str(getattr(seg, "text", "")).strip()
                if txt:
                    parts.append(txt)
                    avg_logprob = float(getattr(seg, "avg_logprob", -0.2))
                    probs.append(max(0.0, min(1.0, 1.0 + avg_logprob)))
            joined = " ".join(parts).strip()
            conf = round(sum(probs) / len(probs), 4) if probs else 0.0
            return joined, conf

        text, confidence = await asyncio.to_thread(_run)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return TranscriptChunk(
            text=text,
            is_final=True,
            confidence=confidence,
            language=language,
            engine=self.engine_name,
            latency_ms=latency_ms,
        )


class StreamingSTTService:
    """Buffers incoming PCM16 audio frames and endpoints utterances on natural pauses."""

    def __init__(
        self,
        provider: BaseSTTProvider,
        *,
        vad: EnergyVAD | None = None,
        endpoint_silence_ms: float = 600.0,
        min_speech_ms: float = 120.0,
        max_utterance_ms: float = 30_000.0,
        language: str = "en",
    ) -> None:
        self._provider = provider
        self._vad = vad or EnergyVAD(aggressiveness=2)
        self._endpoint_silence_ms = endpoint_silence_ms
        self._min_speech_ms = min_speech_ms
        self._max_utterance_ms = max_utterance_ms
        self._language = language

        self._buffer = bytearray()
        self._hints: list[str] = []
        self._speech_detected_ms: float = 0.0
        self._total_buffered_ms: float = 0.0
        self._sample_rate_hz: int = 16_000
        self._started: bool = False

    @property
    def is_capturing_speech(self) -> bool:
        return self._speech_detected_ms > 0.0

    async def start(self) -> None:
        self._started = True

    async def stop(self) -> None:
        self.reset_buffer()
        self._started = False

    def reset_buffer(self) -> None:
        self._buffer.clear()
        self._hints.clear()
        self._speech_detected_ms = 0.0
        self._total_buffered_ms = 0.0
        self._vad.reset()

    async def ingest_frame(self, frame: AudioFrame) -> TranscriptChunk | None:
        """Ingests one PCM frame; returns a final TranscriptChunk when speech endpoints."""
        self._sample_rate_hz = frame.sample_rate_hz
        vad_res: VADFrameResult = self._vad.process_frame(frame)

        if vad_res.is_speech:
            self._buffer.extend(frame.pcm16_bytes)
            if frame.transcript_hint:
                self._hints.append(frame.transcript_hint.strip())
            self._speech_detected_ms += frame.duration_ms
            self._total_buffered_ms += frame.duration_ms
        elif self._speech_detected_ms > 0.0:
            self._buffer.extend(frame.pcm16_bytes)
            self._total_buffered_ms += frame.duration_ms

        should_finalize = (
            self._speech_detected_ms >= self._min_speech_ms
            and (
                vad_res.trailing_silence_ms >= self._endpoint_silence_ms
                or self._total_buffered_ms >= self._max_utterance_ms
            )
        )
        if should_finalize:
            return await self.flush_utterance()
        return None

    async def flush_utterance(self) -> TranscriptChunk | None:
        """Forces transcription of any buffered speech immediately."""
        if not self._buffer or self._speech_detected_ms < self._min_speech_ms:
            self.reset_buffer()
            return None

        pcm = bytes(self._buffer)
        hints = list(self._hints)
        sample_rate = self._sample_rate_hz
        self.reset_buffer()

        return await self._provider.transcribe(
            pcm,
            sample_rate_hz=sample_rate,
            language=self._language,
            transcript_hints=hints,
        )

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "StreamingSTTService is stopped."
        avail = await self._provider.is_available()
        status = "ready" if avail else "adapter_not_installed"
        return True, f"StreamingSTTService active (engine={self._provider.engine_name}, status={status})."
