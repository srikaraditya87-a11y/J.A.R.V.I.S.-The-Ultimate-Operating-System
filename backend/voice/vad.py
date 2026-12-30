from __future__ import annotations

from dataclasses import dataclass
import math
import struct

from .models import AudioFrame

try:
    import webrtcvad  # type: ignore[import-not-found]
except ImportError:
    webrtcvad = None


@dataclass(frozen=True)
class VADFrameResult:
    is_speech: bool
    rms_energy: float
    zero_crossing_rate: float
    frame_duration_ms: float
    trailing_silence_ms: float
    consecutive_speech_ms: float
    engine: str


_AGGRESSIVENESS_RMS_THRESHOLDS: dict[int, float] = {
    0: 0.008,
    1: 0.015,
    2: 0.025,
    3: 0.045,
}


def compute_pcm16_features(pcm16_bytes: bytes) -> tuple[float, float]:
    """Computes normalised RMS energy [0, 1] and zero-crossing rate [0, 1] on 16-bit PCM."""
    count = len(pcm16_bytes) // 2
    if count == 0:
        return 0.0, 0.0

    samples = struct.unpack(f"<{count}h", pcm16_bytes[: count * 2])
    sum_sq = sum(s * s for s in samples)
    rms = math.sqrt(sum_sq / count) / 32768.0

    crossings = 0
    for idx in range(1, count):
        if (samples[idx - 1] >= 0) != (samples[idx] >= 0):
            crossings += 1
    zcr = crossings / max(1, count - 1)
    return round(min(1.0, rms), 6), round(zcr, 6)


class EnergyVAD:
    """Zero-dependency local PCM16 Voice Activity Detector with trailing-pause tracking."""

    def __init__(
        self,
        *,
        aggressiveness: int = 2,
        max_zcr_for_voiced_speech: float = 0.45,
        prefer_webrtcvad: bool = False,
    ) -> None:
        self._aggressiveness = max(0, min(3, aggressiveness))
        self._rms_threshold = _AGGRESSIVENESS_RMS_THRESHOLDS[self._aggressiveness]
        self._max_zcr = max_zcr_for_voiced_speech
        self._trailing_silence_ms: float = 0.0
        self._consecutive_speech_ms: float = 0.0
        self._webrtc = (
            webrtcvad.Vad(self._aggressiveness)
            if (prefer_webrtcvad and webrtcvad is not None)
            else None
        )

    @property
    def trailing_silence_ms(self) -> float:
        return self._trailing_silence_ms

    @property
    def consecutive_speech_ms(self) -> float:
        return self._consecutive_speech_ms

    def reset(self) -> None:
        self._trailing_silence_ms = 0.0
        self._consecutive_speech_ms = 0.0

    def process_frame(self, frame: AudioFrame) -> VADFrameResult:
        rms, zcr = compute_pcm16_features(frame.pcm16_bytes)
        dur_ms = frame.duration_ms
        engine = "energy_pcm16"

        if self._webrtc is not None and frame.sample_rate_hz in {8000, 16000, 32000, 48000}:
            if dur_ms in {10.0, 20.0, 30.0}:
                try:
                    is_speech = bool(self._webrtc.is_speech(frame.pcm16_bytes, frame.sample_rate_hz))
                    engine = "webrtcvad"
                except Exception:
                    is_speech = rms >= self._rms_threshold and zcr <= self._max_zcr
            else:
                is_speech = rms >= self._rms_threshold and zcr <= self._max_zcr
        else:
            is_speech = rms >= self._rms_threshold and zcr <= self._max_zcr

        if is_speech:
            self._consecutive_speech_ms = round(self._consecutive_speech_ms + dur_ms, 2)
            self._trailing_silence_ms = 0.0
        else:
            self._trailing_silence_ms = round(self._trailing_silence_ms + dur_ms, 2)
            self._consecutive_speech_ms = 0.0

        return VADFrameResult(
            is_speech=is_speech,
            rms_energy=rms,
            zero_crossing_rate=zcr,
            frame_duration_ms=dur_ms,
            trailing_silence_ms=self._trailing_silence_ms,
            consecutive_speech_ms=self._consecutive_speech_ms,
            engine=engine,
        )
