from __future__ import annotations

import math
from pathlib import Path
import struct
import tempfile
import unittest

from jarvis_contracts import InterruptSource, WakeWordTrigger

from backend.bus import EventBus, StreamChannel, register_bus_services
from backend.kernel import HealthStatus, JarvisKernel, LayerDependencyValidator
from backend.storage import (
    CredentialVault,
    DatabaseManager,
    LocalVectorStore,
    register_storage_services,
)
from backend.voice import (
    AudioFrame,
    EnergyVAD,
    MultiWakeWordDetector,
    VoiceRuntimeConfig,
    WakeWordScore,
    register_wake_word_service,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_MASTER_KEY = "jarvis_phase4_drop41_master_key_32bytes!"


class _FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _make_silence_frame(duration_ms: int = 120, sample_rate: int = 16_000, hint: str | None = None) -> AudioFrame:
    num_samples = int(sample_rate * (duration_ms / 1000.0))
    return AudioFrame(
        pcm16_bytes=b"\x00\x00" * num_samples,
        sample_rate_hz=sample_rate,
        transcript_hint=hint,
    )


def _make_tone_frame(
    duration_ms: int = 120,
    freq_hz: float = 240.0,
    amplitude: int = 9000,
    sample_rate: int = 16_000,
    hint: str | None = None,
) -> AudioFrame:
    num_samples = int(sample_rate * (duration_ms / 1000.0))
    samples = [
        int(amplitude * math.sin(2.0 * math.pi * freq_hz * i / sample_rate))
        for i in range(num_samples)
    ]
    return AudioFrame(
        pcm16_bytes=struct.pack(f"<{num_samples}h", *samples),
        sample_rate_hz=sample_rate,
        transcript_hint=hint,
    )


class TestDrop41MultiWakeWordAndVAD(unittest.IsolatedAsyncioTestCase):
    async def _boot_voice_stack(
        self, base_dir: Path, *, clock: _FakeClock | None = None
    ) -> tuple[JarvisKernel, EventBus, MultiWakeWordDetector]:
        kernel = JarvisKernel(repo_root=REPO_ROOT)
        storage = register_storage_services(
            kernel,
            DatabaseManager(f"sqlite:///{base_dir / 'jarvis_core.db'}"),
            CredentialVault(base_dir / "vault.db", TEST_MASTER_KEY),
            LocalVectorStore(base_dir / "vectors.db"),
        )
        bus = register_bus_services(
            kernel, EventBus(local_store_path=base_dir / "streams.db")
        )
        detector = register_wake_word_service(kernel, storage, bus)
        if clock is not None:
            detector._clock = clock

        boot = await kernel.boot()
        self.assertTrue(boot.succeeded, boot.error)
        snap = await kernel.health_snapshot()
        self.assertEqual(snap.overall_status, HealthStatus.HEALTHY)
        return kernel, bus, detector

    def test_layer5_voice_passes_7_layer_ast_and_zero_franchise_guard(self) -> None:
        report = LayerDependencyValidator(REPO_ROOT).validate()
        self.assertTrue(report.passed, f"Architecture violations: {report.violations}")

        forbidden = ("iron man", "stark", "avengers", "ultron", "arc reactor", "repulsor", "spotify")
        for py_file in (REPO_ROOT / "backend" / "voice").rglob("*.py"):
            text = py_file.read_text(encoding="utf-8").lower()
            for term in forbidden:
                self.assertNotIn(term, text, f"Forbidden term '{term}' in {py_file.name}")

    def test_voice_config_defaults_to_british_piper_model(self) -> None:
        cfg = VoiceRuntimeConfig()
        self.assertEqual(cfg.piper_voice_model, "en_GB-alan-medium")
        self.assertIn(WakeWordTrigger.HEY_JARVIS, cfg.wake_word_config.enabled_triggers)
        self.assertIn(WakeWordTrigger.J, cfg.wake_word_config.enabled_triggers)
        self.assertIn(WakeWordTrigger.DADDYS_HOME, cfg.wake_word_config.enabled_triggers)

    def test_energy_vad_distinguishes_speech_from_silence_and_tracks_pause(self) -> None:
        vad = EnergyVAD(aggressiveness=2)
        speech_res = vad.process_frame(_make_tone_frame(duration_ms=100))
        self.assertTrue(speech_res.is_speech)
        self.assertEqual(speech_res.trailing_silence_ms, 0.0)
        self.assertEqual(speech_res.consecutive_speech_ms, 100.0)

        sil1 = vad.process_frame(_make_silence_frame(duration_ms=120))
        self.assertFalse(sil1.is_speech)
        self.assertEqual(sil1.trailing_silence_ms, 120.0)

        sil2 = vad.process_frame(_make_silence_frame(duration_ms=120))
        self.assertEqual(sil2.trailing_silence_ms, 240.0)

    async def test_multi_wake_word_triggers_and_laptop_navigation_on_hold(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clock = _FakeClock()
            kernel, bus, detector = await self._boot_voice_stack(Path(tmp), clock=clock)
            try:
                cases = [
                    ("Hey JARVIS, run diagnostics", WakeWordTrigger.HEY_JARVIS),
                    ("JARVIS check weather", WakeWordTrigger.JARVIS),
                    ("Hey J what is the time", WakeWordTrigger.HEY_J),
                    ("Daddy's home", WakeWordTrigger.DADDYS_HOME),
                ]
                for phrase, expected in cases:
                    clock.advance(2.0)
                    hit = await detector.process_frame(_make_tone_frame(hint=phrase))
                    self.assertIsNotNone(hit, f"Expected trigger for '{phrase}'")
                    assert hit is not None
                    self.assertEqual(hit.trigger, expected)

                clock.advance(2.0)
                held = await detector.process_frame(_make_tone_frame(hint="Use my laptop"))
                self.assertIsNone(held)

                events = await bus.read_stream(StreamChannel.VOICE_EVENTS)
                self.assertEqual(len([e for e in events if e.event_type == "wake_word.detected"]), 4)
            finally:
                await kernel.shutdown()

    async def test_dual_tier_false_trigger_guard_for_single_syllable_j(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clock = _FakeClock()
            kernel, _, detector = await self._boot_voice_stack(Path(tmp), clock=clock)
            try:
                for word in ("okay let's continue", "today looks bright", "open the next page", "continue the project"):
                    hit = await detector.process_frame(_make_tone_frame(hint=word))
                    self.assertIsNone(hit, f"False positive on '{word}'")

                low_j = await detector.process_frame(
                    _make_silence_frame(duration_ms=250),
                    injected_scores=[WakeWordScore(trigger=WakeWordTrigger.J, score=0.75, engine="oww")],
                )
                self.assertIsNone(low_j)

                first = await detector.process_frame(
                    _make_tone_frame(duration_ms=100, hint="J"),
                    injected_scores=[WakeWordScore(trigger=WakeWordTrigger.J, score=0.91, engine="oww")],
                )
                self.assertIsNone(first)
                still_speaking = await detector.process_frame(_make_tone_frame(duration_ms=100))
                self.assertIsNone(still_speaking)
                after_cancel = await detector.process_frame(_make_silence_frame(duration_ms=250))
                self.assertIsNone(after_cancel)

                pending = await detector.process_frame(
                    _make_tone_frame(duration_ms=100, hint="J"),
                    injected_scores=[WakeWordScore(trigger=WakeWordTrigger.J, score=0.91, engine="oww")],
                )
                self.assertIsNone(pending)
                pause1 = await detector.process_frame(_make_silence_frame(duration_ms=120))
                self.assertIsNone(pause1)
                confirmed = await detector.process_frame(_make_silence_frame(duration_ms=120))
                self.assertIsNotNone(confirmed)
                assert confirmed is not None
                self.assertEqual(confirmed.trigger, WakeWordTrigger.J)
                self.assertFalse(confirmed.in_active_window)
                self.assertGreaterEqual(confirmed.trailing_pause_ms, 220.0)

                clock.advance(2.0)
                fast_j = await detector.process_frame(
                    _make_tone_frame(duration_ms=100, hint="J"),
                    injected_scores=[WakeWordScore(trigger=WakeWordTrigger.J, score=0.68, engine="oww")],
                )
                self.assertIsNotNone(fast_j)
                assert fast_j is not None
                self.assertEqual(fast_j.trigger, WakeWordTrigger.J)
                self.assertTrue(fast_j.in_active_window)
            finally:
                await kernel.shutdown()

    async def test_voice_barge_in_interrupts_speech_while_preserving_background_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clock = _FakeClock()
            kernel, bus, detector = await self._boot_voice_stack(Path(tmp), clock=clock)
            try:
                detector.set_assistant_speaking(True)
                hit = await detector.process_frame(_make_tone_frame(hint="JARVIS"))
                self.assertIsNotNone(hit)
                assert hit is not None
                self.assertTrue(hit.triggered_barge_in)
                self.assertFalse(detector.is_assistant_speaking)

                events = await bus.read_stream(StreamChannel.VOICE_EVENTS)
                interrupts = [e for e in events if e.event_type == "speech.interrupt"]
                self.assertEqual(len(interrupts), 1)
                self.assertEqual(interrupts[0].payload["source"], InterruptSource.VOICE_BARGE_IN.value)
                self.assertTrue(interrupts[0].payload["preserve_background_tasks"])
            finally:
                await kernel.shutdown()


if __name__ == "__main__":
    unittest.main()
