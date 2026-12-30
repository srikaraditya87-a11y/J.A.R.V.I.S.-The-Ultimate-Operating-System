from __future__ import annotations

import math
from pathlib import Path
import struct
import tempfile
import unittest

from jarvis_contracts import ApprovalCategory, VoiceProvider

from backend.interface import (
    CircumstancePosture,
    DeckClientCommand,
    DeckCommandType,
    JarvisAppConfig,
    JarvisApplication,
)
from backend.kernel import HealthStatus, LayerDependencyValidator
from backend.orchestrator import (
    DesktopContextSignal,
    SituationalPosture,
    SituationalSnapshot,
    UpcomingMeetingSignal,
)
from backend.voice import (
    AmbientAudioRingBuffer,
    AudioFrame,
    BaseSTTProvider,
    BaseTTSProvider,
    TranscriptChunk,
    VoiceRuntimeConfig,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _tone_frame(duration_ms: int = 200, hint: str | None = None) -> AudioFrame:
    sr = 16_000
    n = int(sr * (duration_ms / 1000.0))
    samples = [int(8500 * math.sin(2.0 * math.pi * 240.0 * i / sr)) for i in range(n)]
    return AudioFrame(
        pcm16_bytes=struct.pack(f"<{n}h", *samples),
        sample_rate_hz=sr,
        transcript_hint=hint,
    )


class _HintEchoSTT(BaseSTTProvider):
    engine_name = "stub_whisper_ambient"

    async def is_available(self) -> bool:
        return True

    async def transcribe(
        self,
        pcm16_bytes: bytes,
        *,
        sample_rate_hz: int = 16_000,
        language: str = "en",
        transcript_hints: list[str] | None = None,
    ) -> TranscriptChunk:
        return TranscriptChunk(
            text=" ".join(transcript_hints or []).strip(),
            is_final=True,
            confidence=0.95,
            language=language,
            engine=self.engine_name,
            latency_ms=6.0,
        )


class _RecordingTTS(BaseTTSProvider):
    provider_type = VoiceProvider.PIPER_LOCAL
    is_cloud = False

    def __init__(self) -> None:
        self.spoken: list[str] = []

    async def is_available(self) -> bool:
        return True

    async def synthesize_segment(
        self, text: str, *, voice_id: str, speaking_rate: float = 1.0
    ) -> tuple[bytes, str]:
        self.spoken.append(text)
        return text.encode("utf-8"), "audio/pcm"


class TestDrop65SituationalAwarenessAndProactiveEngine(unittest.IsolatedAsyncioTestCase):
    def _build_test_app(self, base: Path) -> tuple[JarvisApplication, _RecordingTTS]:
        cfg = JarvisAppConfig(
            host="127.0.0.1",
            port=8000,
            repo_root=REPO_ROOT,
            data_dir=base / "data",
            master_key="jarvis_drop65_master_key_32bytes_ok!",
            ipc_secret="jarvis_drop65_ipc_secret_32bytes_ok!",
            approval_signing_secret="jarvis_drop65_jwt_secret_32bytes_ok!",
            dry_run_computer=True,
            voice_config=VoiceRuntimeConfig(
                primary_provider=VoiceProvider.PIPER_LOCAL,
                fallback_provider=VoiceProvider.PIPER_LOCAL,
                piper_voice_model="en_GB-alan-medium",
            ),
        )
        tts = _RecordingTTS()
        app = JarvisApplication.build(
            cfg,
            allowed_roots=[base / "Documents"],
            stt_provider=_HintEchoSTT(),
            register_default_tts_providers=False,
        )
        app.speech.tts.register_provider(tts)
        return app, tts

    def test_all_7_layers_pass_ast_validator_and_zero_franchise_music_guard(self) -> None:
        report = LayerDependencyValidator(REPO_ROOT).validate()
        self.assertTrue(report.passed, f"Architecture violations: {report.violations}")

        forbidden = (
            "iron man",
            "iron_man",
            "stark",
            "avengers",
            "ultron",
            "arc reactor",
            "repulsor",
            "mark 85",
            "spotify",
        )
        for path in (
            REPO_ROOT / "backend" / "orchestrator" / "circumstance.py",
            REPO_ROOT / "backend" / "voice" / "ambient_buffer.py",
            REPO_ROOT / "backend" / "voice" / "pipeline.py",
            REPO_ROOT / "backend" / "interface" / "gateway.py",
            REPO_ROOT / "backend" / "interface" / "server.py",
        ):
            text = path.read_text(encoding="utf-8").lower()
            for term in forbidden:
                self.assertNotIn(term, text, f"Forbidden term '{term}' in {path.name}")

    def test_ambient_ring_buffer_is_ram_only_evicts_oldest_and_purges_cleanly(self) -> None:
        buf = AmbientAudioRingBuffer(window_seconds=15, enabled=True)
        self.assertTrue(buf.ram_only)
        self.assertEqual(buf.disk_writes, 0)

        for idx in range(20):
            buf.push_frame(_tone_frame(duration_ms=1000, hint=f"chunk_{idx}"))

        self.assertLessEqual(buf.buffered_duration_seconds, 15.0)
        snaps = buf.snapshot_frames()
        hints = [f.transcript_hint for f in snaps]
        self.assertNotIn("chunk_0", hints)
        self.assertIn("chunk_19", hints)
        self.assertEqual(buf.disk_writes, 0)

        buf.configure(enabled=False)
        self.assertEqual(buf.frame_count, 0)
        self.assertEqual(buf.buffered_duration_seconds, 0.0)
        self.assertFalse(buf.push_frame(_tone_frame(duration_ms=500, hint="ignored")))

    async def test_urgent_meeting_room_scenario_immediate_understanding_on_jarvis_wake(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app, tts = self._build_test_app(Path(tmp))
            await app.boot()
            try:
                health = await app.kernel.health_snapshot()
                self.assertEqual(health.overall_status, HealthStatus.HEALTHY)

                app.voice_pipeline.update_live_context(
                    desktop=DesktopContextSignal(foreground_app="code", window_title="JARVIS Repo"),
                    upcoming_meetings=[
                        UpcomingMeetingSignal(
                            title="Architecture Review",
                            starts_in_minutes=2.0,
                            is_urgent=True,
                        )
                    ],
                )

                pre1 = await app.voice_pipeline.process_audio_frame(
                    _tone_frame(
                        300,
                        hint="Hey, we have an urgent meeting right now, you have to prepare the project brief and send the status update.",
                    )
                )
                self.assertIsNone(pre1)
                self.assertEqual(app.ambient_buffer.frame_count, 1)

                outcome = await app.voice_pipeline.process_audio_frame(
                    _tone_frame(200, hint="Jarvis, okay")
                )
                self.assertIsNotNone(outcome)
                assert outcome is not None
                self.assertEqual(outcome.circumstance_posture, SituationalPosture.URGENT_CRISIS.value)
                self.assertIn("urgent meeting", (outcome.ambient_context or "").lower())
                self.assertTrue(outcome.requires_approval)
                self.assertIsNotNone(outcome.approval_id)
                self.assertGreaterEqual(len(outcome.staged_actions), 2)
                self.assertGreaterEqual(len(tts.spoken), 1)
                self.assertEqual(app.ambient_buffer.frame_count, 0)

                frame = await app.telemetry_snapshot()
                self.assertEqual(frame.situational.posture, CircumstancePosture.URGENT_CRISIS)
                self.assertGreaterEqual(frame.situational.stimulus_energy, 0.85)
                self.assertEqual(frame.pending_approvals_count, 1)
                self.assertEqual(
                    frame.pending_approvals[0]["category"], ApprovalCategory.SEND_MESSAGE.value
                )
            finally:
                await app.shutdown()

    async def test_in_meeting_suppresses_voice_to_hud_only_and_lockdown_purges_ram_buffer(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app, tts = self._build_test_app(Path(tmp))
            await app.boot()
            try:
                snap = SituationalSnapshot(
                    desktop=DesktopContextSignal(
                        foreground_app="Zoom",
                        window_title="Weekly Sync",
                        active_call_detected=True,
                    ),
                    unread_urgent_count=1,
                )
                assessment, _, speech_res = await app.voice_pipeline.evaluate_proactive_circumstance(
                    snap, explicit_wake=False, speak_response=True
                )
                self.assertEqual(assessment.posture, SituationalPosture.IN_MEETING)
                self.assertTrue(assessment.auto_quiet_hud_only)
                self.assertEqual(assessment.interjection.delivery_channel, "hud_only")
                self.assertIsNone(speech_res)
                self.assertEqual(len(tts.spoken), 0)

                app.ambient_buffer.push_frame(_tone_frame(250, hint="private room note"))
                self.assertEqual(app.ambient_buffer.frame_count, 1)
                tog = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.TOGGLE_AMBIENT_BUFFER,
                        payload={"enabled": False},
                    )
                )
                self.assertTrue(tog.succeeded)
                self.assertFalse(app.ambient_buffer.enabled)
                self.assertEqual(app.ambient_buffer.frame_count, 0)

                await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.TOGGLE_AMBIENT_BUFFER,
                        payload={"enabled": True, "window_seconds": 45},
                    )
                )
                app.ambient_buffer.push_frame(_tone_frame(250, hint="sensitive speech"))
                self.assertEqual(app.ambient_buffer.frame_count, 1)

                await app.security.lockdown.activate(
                    actor="local_owner", reason="Situational privacy drill"
                )
                await app.voice_pipeline.process_audio_frame(_tone_frame(200, hint="more audio"))
                self.assertEqual(app.ambient_buffer.frame_count, 0)
            finally:
                await app.shutdown()


if __name__ == "__main__":
    unittest.main()
