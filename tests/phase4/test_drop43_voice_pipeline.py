from __future__ import annotations

import math
from pathlib import Path
import struct
import tempfile
import unittest

from jarvis_contracts import (
    AgentDomain,
    ConversationMode,
    VoiceProvider,
    WakeWordTrigger,
)

from backend.agents import register_agent_runtime_service, register_all_25_agents
from backend.bus import EventBus, StreamChannel, register_bus_services
from backend.commands import VoiceMacroMatcher
from backend.kernel import HealthStatus, JarvisKernel, LayerDependencyValidator
from backend.orchestrator import PersonalityServices, register_personality_services
from backend.security import SecurityRuntime, register_security_services
from backend.storage import (
    CredentialVault,
    DatabaseManager,
    LocalVectorStore,
    StorageContainer,
    register_storage_services,
)
from backend.voice import (
    AudioFrame,
    BaseSTTProvider,
    BaseTTSProvider,
    TranscriptChunk,
    VoicePipelineCoordinator,
    VoiceRuntimeConfig,
    register_speech_services,
    register_voice_pipeline_service,
    register_wake_word_service,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_MASTER_KEY = "jarvis_phase4_drop43_master_key_32bytes!"


def _tone_frame(duration_ms: int = 120, hint: str | None = None) -> AudioFrame:
    sr = 16_000
    n = int(sr * (duration_ms / 1000.0))
    samples = [int(8500 * math.sin(2.0 * math.pi * 240.0 * i / sr)) for i in range(n)]
    return AudioFrame(pcm16_bytes=struct.pack(f"<{n}h", *samples), sample_rate_hz=sr, transcript_hint=hint)


def _silence_frame(duration_ms: int = 650) -> AudioFrame:
    sr = 16_000
    n = int(sr * (duration_ms / 1000.0))
    return AudioFrame(pcm16_bytes=b"\x00\x00" * n, sample_rate_hz=sr)


class _FastStubSTT(BaseSTTProvider):
    engine_name = "stub_whisper_fast"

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
            confidence=0.96,
            language=language,
            engine=self.engine_name,
            latency_ms=4.0,
        )


class _FastStubTTS(BaseTTSProvider):
    provider_type = VoiceProvider.PIPER_LOCAL
    is_cloud = False

    def __init__(self) -> None:
        self.spoken_segments: list[str] = []

    async def is_available(self) -> bool:
        return True

    async def synthesize_segment(
        self, text: str, *, voice_id: str, speaking_rate: float = 1.0
    ) -> tuple[bytes, str]:
        self.spoken_segments.append(text)
        return text.encode("utf-8"), "audio/pcm"


class TestDrop43VoicePipelineEndToEnd(unittest.IsolatedAsyncioTestCase):
    async def _boot_full_voice_stack(
        self, base_dir: Path
    ) -> tuple[
        JarvisKernel,
        StorageContainer,
        EventBus,
        SecurityRuntime,
        PersonalityServices,
        VoicePipelineCoordinator,
        _FastStubTTS,
    ]:
        cfg = VoiceRuntimeConfig(
            primary_provider=VoiceProvider.PIPER_LOCAL,
            fallback_provider=VoiceProvider.PIPER_LOCAL,
            piper_voice_model="en_GB-alan-medium",
        )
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
        sec = register_security_services(
            kernel, storage, bus, approval_signing_secret="phase4-drop43-secret"
        )
        personality_svcs = register_personality_services(kernel, storage, bus)
        agents = register_agent_runtime_service(kernel, storage, bus, sec)
        wake = register_wake_word_service(kernel, storage, bus, config=cfg)
        speech = register_speech_services(
            kernel,
            storage,
            bus,
            sec,
            config=cfg,
            wake_detector=wake,
            personality=personality_svcs.personality,
            stt_provider=_FastStubSTT(),
            register_default_tts_providers=False,
        )
        stub_tts = _FastStubTTS()
        speech.tts.register_provider(stub_tts)

        pipeline = register_voice_pipeline_service(
            kernel,
            wake_detector=wake,
            speech=speech,
            agent_runtime=agents,
            security=sec,
            bus=bus,
            personality=personality_svcs.personality,
        )

        boot = await kernel.boot()
        self.assertTrue(boot.succeeded, boot.error)
        snap = await kernel.health_snapshot()
        self.assertEqual(snap.overall_status, HealthStatus.HEALTHY)
        await register_all_25_agents(agents)
        return kernel, storage, bus, sec, personality_svcs, pipeline, stub_tts

    def test_layer4_commands_and_layer5_voice_pass_ast_and_zero_franchise_guard(self) -> None:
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
        for directory in (REPO_ROOT / "backend" / "commands", REPO_ROOT / "backend" / "voice"):
            for path in directory.rglob("*"):
                if path.is_file() and path.suffix in {".py", ".yaml", ".yml"}:
                    text = path.read_text(encoding="utf-8").lower()
                    for term in forbidden:
                        self.assertNotIn(
                            term,
                            text,
                            f"Forbidden term '{term}' in {path.relative_to(REPO_ROOT)}",
                        )

    def test_voice_macro_matcher_loads_all_30_macros_and_extracts_parameter_slots(self) -> None:
        matcher = VoiceMacroMatcher.from_yaml()
        self.assertEqual(len(matcher.list_macros()), 30)

        m_colour = matcher.match("Throw some cyan in there!")
        self.assertIsNotNone(m_colour)
        assert m_colour is not None
        self.assertEqual(m_colour.entry.definition.command_id, "macro.change_colour")
        self.assertEqual(m_colour.slots["colour"], "cyan")
        self.assertIn("cyan", m_colour.render_response())

        m_route = matcher.match("Plot a course to Bengaluru")
        self.assertIsNotNone(m_route)
        assert m_route is not None
        self.assertEqual(m_route.entry.definition.command_id, "macro.plot_course")
        self.assertEqual(m_route.slots["destination"], "Bengaluru")

        m_xref = matcher.match("Cross-reference Faraday with Maxwell")
        self.assertIsNotNone(m_xref)
        assert m_xref is not None
        self.assertEqual(m_xref.slots["source_a"], "Faraday")
        self.assertEqual(m_xref.slots["source_b"], "Maxwell")

    async def test_single_breath_wake_to_agent03_diagnostics_and_daddys_home_macro(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, bus, _, _, pipeline, stub_tts = await self._boot_full_voice_stack(Path(tmp))
            try:
                outcome = await pipeline.process_audio_frame(
                    _tone_frame(hint="Hey JARVIS, run a full diagnostics check")
                )
                self.assertIsNotNone(outcome)
                assert outcome is not None
                self.assertEqual(outcome.wake_trigger, WakeWordTrigger.HEY_JARVIS)
                self.assertEqual(outcome.matched_macro_id, "macro.full_diagnostics")
                self.assertEqual(outcome.delegated_agent, AgentDomain.DIAGNOSTICS)
                self.assertGreaterEqual(
                    outcome.data["agent_data"]["cpu"]["logical_cores"], 1
                )
                self.assertIsNotNone(outcome.speech_result)
                assert outcome.speech_result is not None
                self.assertTrue(outcome.speech_result.completed)

                arrival = await pipeline.process_audio_frame(_tone_frame(hint="Daddy's home"))
                self.assertIsNotNone(arrival)
                assert arrival is not None
                self.assertEqual(arrival.matched_macro_id, "macro.daddys_home")
                self.assertTrue(arrival.data["fullscreen"])
                self.assertFalse(arrival.data["music_enabled"])

                events = await bus.read_stream(StreamChannel.VOICE_EVENTS)
                home_events = [e for e in events if e.event_type == "deck.home_arrival"]
                self.assertEqual(len(home_events), 1)
                self.assertFalse(home_events[0].payload["music_enabled"])
                self.assertGreaterEqual(len(stub_tts.spoken_segments), 2)
            finally:
                await kernel.shutdown()

    async def test_approval_gated_macro_never_bypasses_security_and_stand_down_is_silent(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, storage, _, _, p_svcs, pipeline, stub_tts = await self._boot_full_voice_stack(
                Path(tmp)
            )
            try:
                clean_slate = await pipeline.handle_utterance("Initiate Clean Slate")
                self.assertEqual(clean_slate.matched_macro_id, "macro.clean_slate")
                self.assertTrue(clean_slate.requires_approval)
                self.assertIsNotNone(clean_slate.approval_id)
                pending = await storage.approvals.list_pending()
                self.assertEqual(len(pending), 1)
                self.assertEqual(pending[0].approval_id, clean_slate.approval_id)

                before_spoken = len(stub_tts.spoken_segments)
                sd = await pipeline.handle_utterance("Stand down")
                self.assertTrue(sd.silent_action)
                self.assertEqual(sd.response_text, "")
                self.assertEqual(len(stub_tts.spoken_segments), before_spoken)
                self.assertEqual(p_svcs.personality.conversation_mode, ConversationMode.QUIET)

                switched = await pipeline.handle_utterance("Switch to companion mode")
                self.assertEqual(
                    switched.mode_after_turn, ConversationMode.COMPANION_TALK_FIRST
                )
            finally:
                await kernel.shutdown()

    async def test_two_step_wake_and_stt_followup_plus_300ms_ack_benchmark(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, _, _, _, pipeline, _ = await self._boot_full_voice_stack(Path(tmp))
            try:
                self.assertIsNone(await pipeline.process_audio_frame(_tone_frame(hint="Hey JARVIS")))
                self.assertIsNone(
                    await pipeline.process_audio_frame(_tone_frame(hint="Throw some cyan in there"))
                )
                outcome = await pipeline.process_audio_frame(_silence_frame(650))
                self.assertIsNotNone(outcome)
                assert outcome is not None
                self.assertEqual(outcome.matched_macro_id, "macro.change_colour")
                self.assertEqual(outcome.data["agent_data"]["theme"]["accent_hex"], "#00D4FF")

                ack_samples: list[float] = []
                for _ in range(10):
                    res = await pipeline.handle_utterance("You up?", speak_response=False)
                    ack_samples.append(res.ack_latency_ms)

                avg_ack = sum(ack_samples) / len(ack_samples)
                max_ack = max(ack_samples)
                self.assertLess(
                    max_ack,
                    300.0,
                    f"Local command acknowledgement exceeded 300ms target (avg={avg_ack:.2f}ms, max={max_ack:.2f}ms)",
                )
            finally:
                await kernel.shutdown()


if __name__ == "__main__":
    unittest.main()
