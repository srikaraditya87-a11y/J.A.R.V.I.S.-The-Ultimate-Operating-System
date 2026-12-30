from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
import time

from pydantic import BaseModel, Field

from jarvis_contracts import (
    ConversationMode,
    InterruptSource,
    SpeechInterruptEvent,
)

from backend.bus import BusEvent, EventBus, StreamChannel
from backend.orchestrator import PersonalityEngine

from .tts import AudioOutputChunk, SpeechSynthesisResult, VoiceTTSRouter, split_speech_segments
from .wake_word import MultiWakeWordDetector

AudioSinkCallback = Callable[[AudioOutputChunk], Awaitable[None]]


class InterruptionRecord(BaseModel):
    event: SpeechInterruptEvent
    was_speaking: bool
    spoken_prefix: str = ""
    interrupted_remainder: str = ""
    switched_to_quiet_mode: bool = False
    background_tasks_preserved: bool = True
    handled_latency_ms: float = 0.0
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class VoiceInterruptionController:
    """Coordinates instant F9, voice barge-in, and 'Stand down' speech cutoffs (Section 5.3)."""

    def __init__(
        self,
        tts: VoiceTTSRouter,
        bus: EventBus,
        *,
        wake_detector: MultiWakeWordDetector | None = None,
        personality: PersonalityEngine | None = None,
    ) -> None:
        self._tts = tts
        self._bus = bus
        self._wake_detector = wake_detector
        self._personality = personality

        self._active_abort: asyncio.Event | None = None
        self._active_playback_task: asyncio.Task[SpeechSynthesisResult] | None = None
        self._active_segments: list[str] = []
        self._spoken_segments: list[str] = []
        self._history: list[InterruptionRecord] = []
        self._started = False

    @property
    def is_speaking(self) -> bool:
        return self._active_playback_task is not None and not self._active_playback_task.done()

    def list_interruptions(self) -> list[InterruptionRecord]:
        return list(self._history)

    async def start(self) -> None:
        self._started = True

    async def stop(self) -> None:
        if self.is_speaking:
            await self.interrupt(InterruptSource.UI_BUTTON)
        self._started = False

    async def speak_streaming(
        self,
        text: str,
        *,
        audio_sink: AudioSinkCallback | None = None,
    ) -> SpeechSynthesisResult:
        """Streams synthesized speech to audio_sink with immediate mid-stream abort support."""
        if self.is_speaking:
            await self.interrupt(InterruptSource.UI_BUTTON)

        abort_event = asyncio.Event()
        self._active_abort = abort_event
        self._active_segments = split_speech_segments(text)
        self._spoken_segments = []

        if self._wake_detector is not None:
            self._wake_detector.set_assistant_speaking(True)

        async def _run_playback() -> SpeechSynthesisResult:
            t0 = time.perf_counter()
            chunks_emitted = 0
            provider_used = self._tts.session_state.primary_provider
            voice_used = self._tts.get_voice_id(provider_used)

            try:
                async for chunk in self._tts.stream_speech(text, abort_event=abort_event):
                    if abort_event.is_set():
                        break
                    provider_used = chunk.provider
                    voice_used = chunk.voice_id
                    if audio_sink is not None:
                        await audio_sink(chunk)
                    if abort_event.is_set():
                        break
                    chunks_emitted += 1
                    self._spoken_segments.append(chunk.text_segment)
            except asyncio.CancelledError:
                abort_event.set()
            except Exception as exc:
                return SpeechSynthesisResult(
                    completed=False,
                    interrupted=False,
                    provider_used=provider_used,
                    fallback_used=(provider_used != self._tts.session_state.primary_provider),
                    voice_id=voice_used,
                    chunks_emitted=chunks_emitted,
                    spoken_text=" ".join(self._spoken_segments),
                    remaining_text=" ".join(self._active_segments[len(self._spoken_segments) :]),
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    error=str(exc),
                )
            finally:
                if self._wake_detector is not None:
                    self._wake_detector.set_assistant_speaking(False)

            interrupted = abort_event.is_set() or (
                len(self._spoken_segments) < len(self._active_segments)
            )
            return SpeechSynthesisResult(
                completed=not interrupted,
                interrupted=interrupted,
                provider_used=provider_used,
                fallback_used=(provider_used != self._tts.session_state.primary_provider),
                voice_id=voice_used,
                chunks_emitted=chunks_emitted,
                spoken_text=" ".join(self._spoken_segments),
                remaining_text=" ".join(self._active_segments[len(self._spoken_segments) :]),
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        task = asyncio.create_task(_run_playback())
        self._active_playback_task = task
        try:
            return await task
        finally:
            if self._active_playback_task is task:
                self._active_playback_task = None
            if self._active_abort is abort_event:
                self._active_abort = None

    async def interrupt(
        self,
        source: InterruptSource,
        *,
        switch_to_quiet_mode: bool | None = None,
    ) -> InterruptionRecord:
        """Immediately halts active speech without cancelling unrelated background agent jobs."""
        t0 = time.perf_counter()
        was_speaking = self.is_speaking

        if self._active_abort is not None:
            self._active_abort.set()

        playback_task = self._active_playback_task
        if playback_task is not None and not playback_task.done():
            playback_task.cancel()
            try:
                await playback_task
            except BaseException:
                pass

        if self._wake_detector is not None:
            self._wake_detector.set_assistant_speaking(False)

        should_quiet = (
            switch_to_quiet_mode
            if switch_to_quiet_mode is not None
            else (source == InterruptSource.STAND_DOWN_MACRO)
        )
        if should_quiet and self._personality is not None:
            await self._personality.set_conversation_mode(ConversationMode.QUIET)

        spoken_prefix = " ".join(self._spoken_segments)
        remainder = " ".join(self._active_segments[len(self._spoken_segments) :])

        event = SpeechInterruptEvent(
            source=source,
            preserve_background_tasks=True,
            switch_to_quiet_mode=should_quiet,
        )
        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.VOICE_EVENTS,
                    event_type="speech.interrupt",
                    producer="voice.interrupt_controller",
                    payload={
                        **event.model_dump(mode="json"),
                        "was_speaking": was_speaking,
                        "spoken_prefix": spoken_prefix,
                    },
                )
            )

        record = InterruptionRecord(
            event=event,
            was_speaking=was_speaking,
            spoken_prefix=spoken_prefix,
            interrupted_remainder=remainder,
            switched_to_quiet_mode=should_quiet,
            background_tasks_preserved=True,
            handled_latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
        self._history.append(record)
        return record

    async def trigger_f9(self) -> InterruptionRecord:
        """Handles native Windows global F9 immediate speech kill-switch."""
        return await self.interrupt(InterruptSource.GLOBAL_F9, switch_to_quiet_mode=False)

    async def trigger_stand_down(self) -> InterruptionRecord:
        """Handles 'Stand down' macro: immediate silent cutoff + Quiet Mode."""
        return await self.interrupt(InterruptSource.STAND_DOWN_MACRO, switch_to_quiet_mode=True)

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "VoiceInterruptionController is stopped."
        return (
            True,
            f"VoiceInterruptionController active (speaking={self.is_speaking}, interrupts={len(self._history)}).",
        )
