from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import re
import time
from typing import Protocol

from jarvis_contracts import (
    InterruptSource,
    SpeechInterruptEvent,
    WakeWordConfig,
    WakeWordTrigger,
)

from backend.bus import BusEvent, EventBus, StreamChannel
from backend.storage import SettingsRepository

from .models import AudioFrame, WakeWordDetection, WakeWordScore
from .vad import EnergyVAD, VADFrameResult

WAKE_WORD_SETTINGS_KEY = "voice.wake_word_config"

# Ordered longest-phrase first so "hey jarvis" matches before "jarvis" and "hey j" before "j".
_TRIGGER_PATTERNS: tuple[tuple[WakeWordTrigger, re.Pattern[str]], ...] = (
    (WakeWordTrigger.DADDYS_HOME, re.compile(r"\bdaddy'?s\s+home\b", re.IGNORECASE)),
    (WakeWordTrigger.USE_MY_LAPTOP, re.compile(r"\buse\s+my\s+laptop\b", re.IGNORECASE)),
    (WakeWordTrigger.HEY_JARVIS, re.compile(r"\bhey[\s,]+jarvis\b", re.IGNORECASE)),
    (WakeWordTrigger.JARVIS, re.compile(r"\bjarvis\b", re.IGNORECASE)),
    (WakeWordTrigger.HEY_J, re.compile(r"\bhey[\s,]+j\b", re.IGNORECASE)),
    # Standalone 'J' only — never matches inside 'okay', 'today', 'page', 'project', etc.
    (WakeWordTrigger.J, re.compile(r"(?:^|[\s,;:])j(?:$|[\s,.;:!?])", re.IGNORECASE)),
)

# Common words containing the 'jay' sound that must never false-trigger standalone 'J'.
_FALSE_J_CONTEXT_RE = re.compile(
    r"\b(okay|today|page|project|major|object|just|jay|enjoy|adjust|subject|reject)\b",
    re.IGNORECASE,
)


class WakeWordScorer(Protocol):
    """Pluggable acoustic or hybrid scorer yielding wake-word confidence scores."""

    engine_name: str

    def score_frame(self, frame: AudioFrame) -> list[WakeWordScore]: ...


class HybridKeywordWakeScorer:
    """Offline deterministic scorer supporting transcript hints and acoustic confidence injection."""

    engine_name = "hybrid_keyword_offline"

    def score_frame(self, frame: AudioFrame) -> list[WakeWordScore]:
        hint = (frame.transcript_hint or "").strip()
        if not hint:
            return []

        scores: list[WakeWordScore] = []
        for trigger, pattern in _TRIGGER_PATTERNS:
            if pattern.search(hint):
                if trigger == WakeWordTrigger.J and _FALSE_J_CONTEXT_RE.search(hint):
                    scrubbed = _FALSE_J_CONTEXT_RE.sub("", hint)
                    if not pattern.search(scrubbed):
                        continue
                confidence = 0.94 if trigger != WakeWordTrigger.J else 0.91
                scores.append(
                    WakeWordScore(
                        trigger=trigger,
                        score=confidence,
                        engine=self.engine_name,
                        transcript_hint=hint,
                    )
                )
                break  # Longest specific phrase wins
        return scores


class OpenWakeWordAdapter:
    """Adapter wrapping openWakeWord models when installed on local Windows/WSL2."""

    engine_name = "openwakeword"

    def __init__(self, model_paths: list[str] | None = None) -> None:
        self._model_paths = model_paths or []
        self._model: object | None = None
        self._available = False
        try:
            from openwakeword.model import Model  # type: ignore[import-not-found]

            self._model = Model(wakeword_models=self._model_paths) if self._model_paths else Model()
            self._available = True
        except Exception:
            self._model = None
            self._available = False

    @property
    def is_available(self) -> bool:
        return self._available

    def score_frame(self, frame: AudioFrame) -> list[WakeWordScore]:
        if not self._available or self._model is None:
            return []
        try:
            import numpy as np  # type: ignore[import-not-found]

            audio = np.frombuffer(frame.pcm16_bytes, dtype=np.int16)
            preds: dict[str, float] = self._model.predict(audio)  # type: ignore[attr-defined]
        except Exception:
            return []

        out: list[WakeWordScore] = []
        for raw_label, raw_score in preds.items():
            norm = raw_label.lower().replace("-", "_").replace(" ", "_")
            for trig in WakeWordTrigger:
                if trig.value in norm:
                    out.append(
                        WakeWordScore(
                            trigger=trig,
                            score=max(0.0, min(1.0, float(raw_score))),
                            engine=self.engine_name,
                        )
                    )
                    break
        return out


@dataclass
class _PendingShortTrigger:
    score: WakeWordScore
    threshold_applied: float
    detected_monotonic: float


class MultiWakeWordDetector:
    """Always-on multi-wake-word engine with dual-tier 'J' false-trigger guard & voice barge-in."""

    def __init__(
        self,
        settings: SettingsRepository,
        bus: EventBus,
        *,
        config: WakeWordConfig | None = None,
        scorer: WakeWordScorer | None = None,
        vad: EnergyVAD | None = None,
        active_window_sec: float = 15.0,
        debounce_ms: int = 900,
        laptop_navigation_enabled: bool = False,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings
        self._bus = bus
        self._config = config or WakeWordConfig()
        self._scorer: WakeWordScorer = scorer or HybridKeywordWakeScorer()
        self._vad = vad or EnergyVAD(aggressiveness=self._config.vad_aggressiveness)
        self._active_window_sec = active_window_sec
        self._debounce_sec = debounce_ms / 1000.0
        self._laptop_navigation_enabled = laptop_navigation_enabled
        self._clock = clock

        self._last_interaction_monotonic: float | None = None
        self._last_trigger_monotonic: dict[WakeWordTrigger, float] = {}
        self._pending_short: _PendingShortTrigger | None = None
        self._is_assistant_speaking: bool = False
        self._started: bool = False

    @property
    def config(self) -> WakeWordConfig:
        return self._config

    @property
    def is_in_active_window(self) -> bool:
        if self._last_interaction_monotonic is None:
            return False
        return (self._clock() - self._last_interaction_monotonic) <= self._active_window_sec

    @property
    def is_assistant_speaking(self) -> bool:
        return self._is_assistant_speaking

    def set_assistant_speaking(self, speaking: bool) -> None:
        self._is_assistant_speaking = speaking

    def mark_conversation_active(self) -> None:
        self._last_interaction_monotonic = self._clock()

    def clear_active_window(self) -> None:
        self._last_interaction_monotonic = None

    async def start(self) -> None:
        saved = await self._settings.get_setting(WAKE_WORD_SETTINGS_KEY)
        if saved is not None:
            self._config = WakeWordConfig.model_validate(saved)
        self._started = True

    async def stop(self) -> None:
        self._pending_short = None
        self._vad.reset()
        self._started = False

    async def update_config(self, config: WakeWordConfig) -> WakeWordConfig:
        self._config = config
        self._vad = EnergyVAD(aggressiveness=config.vad_aggressiveness)
        await self._settings.set_setting(
            WAKE_WORD_SETTINGS_KEY, config.model_dump(mode="json")
        )
        return self._config

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "MultiWakeWordDetector is stopped."
        triggers = [t.value for t in self._config.enabled_triggers]
        return (
            True,
            f"MultiWakeWordDetector active (engine={self._scorer.engine_name}, triggers={triggers}).",
        )

    @staticmethod
    def _is_valid_short_j_transcript(hint: str | None) -> bool:
        """Guards against words like 'okay', 'today', 'page', 'project' triggering 'J'."""
        if hint is None:
            return True
        cleaned = hint.strip()
        if not cleaned:
            return True
        if _FALSE_J_CONTEXT_RE.search(cleaned):
            stripped = _FALSE_J_CONTEXT_RE.sub("", cleaned).strip()
            if not re.search(r"(?:^|[\s,;:])j(?:$|[\s,.;:!?])", stripped, re.IGNORECASE):
                return False
        return bool(re.search(r"(?:^|[\s,;:])j(?:$|[\s,.;:!?])", cleaned, re.IGNORECASE))

    async def process_frame(
        self,
        frame: AudioFrame,
        *,
        injected_scores: list[WakeWordScore] | None = None,
    ) -> WakeWordDetection | None:
        """Processes one PCM frame through VAD, wake-word scoring, 'J' guard, and barge-in."""
        vad_res: VADFrameResult = self._vad.process_frame(frame)
        now = self._clock()

        # 1. Resolve any pending idle 'J' candidate waiting for trailing silence verification
        if self._pending_short is not None:
            if vad_res.is_speech:
                self._pending_short = None
            elif vad_res.trailing_silence_ms >= self._config.short_trigger_trailing_pause_ms:
                pending = self._pending_short
                self._pending_short = None
                return await self._confirm_detection(
                    score=pending.score,
                    threshold_applied=pending.threshold_applied,
                    in_active_window=False,
                    trailing_pause_ms=vad_res.trailing_silence_ms,
                )

        # 2. Score current frame
        scores = (
            list(injected_scores)
            if injected_scores is not None
            else self._scorer.score_frame(frame)
        )
        if not scores:
            return None

        scores.sort(key=lambda s: s.score, reverse=True)
        in_active = self.is_in_active_window

        for candidate in scores:
            if (
                candidate.trigger == WakeWordTrigger.USE_MY_LAPTOP
                and not self._laptop_navigation_enabled
            ):
                continue

            if candidate.trigger not in self._config.enabled_triggers:
                continue

            last_hit = self._last_trigger_monotonic.get(candidate.trigger)
            if last_hit is not None and (now - last_hit) < self._debounce_sec:
                continue

            if candidate.trigger == WakeWordTrigger.J:
                if not self._is_valid_short_j_transcript(
                    candidate.transcript_hint or frame.transcript_hint
                ):
                    continue

                if in_active:
                    thresh = self._config.short_trigger_active_threshold
                    if candidate.score >= thresh:
                        return await self._confirm_detection(
                            score=candidate,
                            threshold_applied=thresh,
                            in_active_window=True,
                            trailing_pause_ms=vad_res.trailing_silence_ms,
                        )
                else:
                    thresh = self._config.short_trigger_idle_threshold
                    if candidate.score >= thresh:
                        if vad_res.trailing_silence_ms >= self._config.short_trigger_trailing_pause_ms:
                            return await self._confirm_detection(
                                score=candidate,
                                threshold_applied=thresh,
                                in_active_window=False,
                                trailing_pause_ms=vad_res.trailing_silence_ms,
                            )
                        self._pending_short = _PendingShortTrigger(
                            score=candidate,
                            threshold_applied=thresh,
                            detected_monotonic=now,
                        )
                continue

            thresh = self._config.default_threshold
            if candidate.score >= thresh:
                return await self._confirm_detection(
                    score=candidate,
                    threshold_applied=thresh,
                    in_active_window=in_active,
                    trailing_pause_ms=vad_res.trailing_silence_ms,
                )

        return None

    async def _confirm_detection(
        self,
        *,
        score: WakeWordScore,
        threshold_applied: float,
        in_active_window: bool,
        trailing_pause_ms: float,
    ) -> WakeWordDetection:
        now = self._clock()
        self._last_trigger_monotonic[score.trigger] = now
        self._last_interaction_monotonic = now

        barge_in = self._is_assistant_speaking
        if barge_in:
            self._is_assistant_speaking = False
            interrupt = SpeechInterruptEvent(
                source=InterruptSource.VOICE_BARGE_IN,
                preserve_background_tasks=True,
                switch_to_quiet_mode=False,
            )
            if self._bus.is_running:
                await self._bus.publish(
                    BusEvent(
                        stream=StreamChannel.VOICE_EVENTS,
                        event_type="speech.interrupt",
                        producer="voice.wake_word",
                        payload=interrupt.model_dump(mode="json"),
                    )
                )

        detection = WakeWordDetection(
            trigger=score.trigger,
            confidence=score.score,
            threshold_applied=threshold_applied,
            in_active_window=in_active_window,
            trailing_pause_ms=trailing_pause_ms,
            triggered_barge_in=barge_in,
            engine=score.engine,
        )

        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.VOICE_EVENTS,
                    event_type="wake_word.detected",
                    producer="voice.wake_word",
                    payload=detection.model_dump(mode="json"),
                )
            )
        return detection
