from __future__ import annotations

from collections import deque
from datetime import UTC, datetime
import time

from pydantic import BaseModel, ConfigDict, Field

from jarvis_contracts import KernelLayer

from backend.kernel import JarvisKernel, ServiceDescriptor

from .models import AudioFrame
from .stt import BaseSTTProvider


class AmbientContextResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    transcript: str = ""
    duration_seconds: float = 0.0
    frame_count: int = 0
    was_enabled: bool = True
    ram_only: bool = True
    latency_ms: float = 0.0
    captured_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AmbientAudioRingBuffer:
    """Volatile RAM-only rolling pre-wake audio ring buffer (default 45s, zero disk writes)."""

    ram_only: bool = True

    def __init__(
        self,
        *,
        window_seconds: int = 45,
        enabled: bool = True,
        max_frames: int = 1500,
    ) -> None:
        self._window_seconds = max(15, min(60, int(window_seconds)))
        self._enabled = enabled
        self._max_frames = max_frames
        self._frames: deque[AudioFrame] = deque()
        self._total_duration_ms: float = 0.0
        self._last_purge_reason: str | None = None
        self._purge_count: int = 0
        self._disk_writes: int = 0
        self._started: bool = False

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def window_seconds(self) -> int:
        return self._window_seconds

    @property
    def buffered_duration_seconds(self) -> float:
        return round(self._total_duration_ms / 1000.0, 3)

    @property
    def frame_count(self) -> int:
        return len(self._frames)

    @property
    def disk_writes(self) -> int:
        return self._disk_writes

    @property
    def purge_count(self) -> int:
        return self._purge_count

    async def start(self) -> None:
        self._started = True

    async def stop(self) -> None:
        self.purge("shutdown")
        self._started = False

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "AmbientAudioRingBuffer is stopped."
        return (
            True,
            f"AmbientAudioRingBuffer active (ram_only=True, enabled={self._enabled}, "
            f"window={self._window_seconds}s, buffered={self.buffered_duration_seconds}s).",
        )

    def configure(self, *, enabled: bool | None = None, window_seconds: int | None = None) -> None:
        if window_seconds is not None:
            self._window_seconds = max(15, min(60, int(window_seconds)))
            self._evict_overflow()
        if enabled is not None:
            self._enabled = enabled
            if not self._enabled:
                self.purge("disabled_by_user")

    def push_frame(self, frame: AudioFrame) -> bool:
        """Appends one AudioFrame to RAM ring buffer and evicts oldest frames beyond window."""
        if not self._enabled:
            return False
        self._frames.append(frame)
        self._total_duration_ms += frame.duration_ms
        self._evict_overflow()
        return True

    def _evict_overflow(self) -> None:
        max_ms = self._window_seconds * 1000.0
        while self._frames and (
            self._total_duration_ms > max_ms or len(self._frames) > self._max_frames
        ):
            dropped = self._frames.popleft()
            self._total_duration_ms = max(0.0, self._total_duration_ms - dropped.duration_ms)

    def purge(self, reason: str = "manual") -> int:
        """Immediately clears all volatile PCM bytes and hints from RAM."""
        cleared = len(self._frames)
        self._frames.clear()
        self._total_duration_ms = 0.0
        self._last_purge_reason = reason
        self._purge_count += 1
        return cleared

    def snapshot_frames(self, *, max_seconds: float | None = None) -> list[AudioFrame]:
        if not self._enabled or not self._frames:
            return []
        if max_seconds is None:
            return list(self._frames)
        target_ms = max_seconds * 1000.0
        acc_ms = 0.0
        selected: list[AudioFrame] = []
        for frame in reversed(self._frames):
            selected.append(frame)
            acc_ms += frame.duration_ms
            if acc_ms >= target_ms:
                break
        selected.reverse()
        return selected

    async def transcribe_recent(
        self,
        stt_provider: BaseSTTProvider | None,
        *,
        max_seconds: float | None = None,
        language: str = "en",
    ) -> AmbientContextResult:
        """Locally transcribes the trailing RAM-only ring buffer without touching disk."""
        t0 = time.perf_counter()
        if not self._enabled:
            return AmbientContextResult(was_enabled=False, ram_only=True)

        frames = self.snapshot_frames(max_seconds=max_seconds)
        if not frames:
            return AmbientContextResult(was_enabled=True, ram_only=True)

        pcm = b"".join(f.pcm16_bytes for f in frames)
        hints = [f.transcript_hint.strip() for f in frames if f.transcript_hint and f.transcript_hint.strip()]
        dur_sec = round(sum(f.duration_ms for f in frames) / 1000.0, 2)
        sample_rate = frames[-1].sample_rate_hz

        transcript = ""
        if stt_provider is not None:
            try:
                chunk = await stt_provider.transcribe(
                    pcm,
                    sample_rate_hz=sample_rate,
                    language=language,
                    transcript_hints=hints,
                )
                transcript = chunk.text.strip()
            except Exception:
                transcript = " ".join(hints).strip()
        else:
            transcript = " ".join(hints).strip()

        return AmbientContextResult(
            transcript=transcript,
            duration_seconds=dur_sec,
            frame_count=len(frames),
            was_enabled=True,
            ram_only=True,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )


def register_ambient_buffer_service(
    kernel: JarvisKernel,
    *,
    window_seconds: int = 45,
    enabled: bool = True,
) -> AmbientAudioRingBuffer:
    """Wires volatile RAM-only AmbientAudioRingBuffer into JarvisKernel at Layer 5."""
    buf = AmbientAudioRingBuffer(window_seconds=window_seconds, enabled=enabled)
    kernel.register_service(
        ServiceDescriptor(
            name="voice_ambient_ring_buffer",
            layer=KernelLayer.INTEGRATIONS,
            dependencies=(),
            required=False,
            description="Volatile 45s RAM-only pre-wake situational audio ring buffer (zero disk writes).",
            startup=buf.start,
            shutdown=buf.stop,
            health_check=buf.health_check,
        )
    )
    return buf
