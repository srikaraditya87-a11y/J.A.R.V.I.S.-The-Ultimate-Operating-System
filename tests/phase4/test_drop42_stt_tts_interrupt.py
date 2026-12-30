from __future__ import annotations

import asyncio
import math
from pathlib import Path
import struct
import tempfile
import unittest

from jarvis_contracts import (
    ConversationMode,
    InterruptSource,
    VoiceProvider,
)

from backend.bus import EventBus, StreamChannel, register_bus_services
from backend.kernel import HealthStatus, JarvisKernel, LayerDependencyValidator
from backend.orchestrator import PersonalityServices, register_personality_services
from backend.security import SecurityRuntime, register_security_services
from backend.storage import (
    CredentialVault,
    DatabaseManager,
    LocalVectorStore,
    register_storage_services,
)
from backend.voice import (
    AudioFrame,
    AudioOutputChunk,
    BaseSTTProvider,
    BaseTTSProvider,
    ElevenLabsTTSProvider,
    TTSProviderError,
    TranscriptChunk,
    VoiceRuntimeConfig,
    VoiceSpeechServices,
    register_speech_services,
    register_wake_word_service,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_MASTER_KEY = "jarvis_phase4_drop42_master_key_32bytes!"


def _tone_frame(duration_ms: int = 120, hint: str | None = None) -> AudioFrame:
    sr = 16_000
    n = int(sr * (duration_ms / 1000.0))
    samples = [int(8500 * math.sin(2.0 * math.pi * 240.0 * i / sr)) for i in range(n)]
    return AudioFrame(pcm16_bytes=struct.pack(f"<{n}h", *samples), sample_rate_hz=sr, transcript_hint=hint)


def _silence_frame(duration_ms: int = 200) -> AudioFrame:
    sr = 16_000
    n = int(sr * (duration_ms / 1000.0))
    return AudioFrame(pcm16_bytes=b"\x00\x00" * n, sample_rate_hz=sr)


class _StubSTTProvider(BaseSTTProvider):
    engine_name = "stub_faster_whisper"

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
        joined = " ".join(transcript_hints or []).strip()
        return TranscriptChunk(
            text=joined,
            is_final=True,
            confidence=0.95,
            language=language,
            engine=self.engine_name,
            latency_ms=12.5,
        )


class _StubTTSProvider(BaseTTSProvider):
    def __init__(
        self,
        provider_type: VoiceProvider,
        *,
        is_cloud: bool,
        fail: bool = False,
        delay_sec: float = 0.0,
    ) -> None:
        self.provider_type = provider_type
        self.is_cloud = is_cloud
        self.fail = fail
        self.delay_sec = delay_sec
        self.calls: list[tuple[str, str, float]] = []

    async def is_available(self) -> bool:
        return not self.fail

    async def synthesize_segment(
        self,
        text: str,
        *,
        voice_id: str,
        speaking_rate: float = 1.0,
    ) -> tuple[bytes, str]:
        self.calls.append((text, voice_id, speaking_rate))
        if self.delay_sec > 0:
            await asyncio.sleep(self.delay_sec)
        if self.fail:
            raise TTSProviderError(f"Simulated outage on {self.provider_type.value}")
        return f"AUDIO[{self.provider_type.value}:{voice_id}]:{text}".encode("utf-8"), "audio/pcm"


class TestDrop42StreamingSTTTTSAndInterrupt(unittest.IsolatedAsyncioTestCase):
    async def _boot_stack(
        self,
        base_dir: Path,
        *,
        elevenlabs_fail: bool = False,
        tts_delay_sec: float = 0.0,
    ) -> tuple[
        JarvisKernel,
        EventBus,
        SecurityRuntime,
        PersonalityServices,
        VoiceSpeechServices,
        _StubTTSProvider,
        _StubTTSProvider,
    ]:
        cfg = VoiceRuntimeConfig(
            primary_provider=VoiceProvider.ELEVENLABS,
            fallback_provider=VoiceProvider.PIPER_LOCAL,
            elevenlabs_api_key="test_elevenlabs_key_placeholder",
            elevenlabs_voice_id="british_voice_01",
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
            kernel, storage, bus, approval_signing_secret="phase4-drop42-secret"
        )
        personality_svcs = register_personality_services(kernel, storage, bus)
        wake = register_wake_word_service(kernel, storage, bus, config=cfg)

        speech = register_speech_services(
            kernel,
            storage,
            bus,
            sec,
            config=cfg,
            wake_detector=wake,
            personality=personality_svcs.personality,
            stt_provider=_StubSTTProvider(),
            register_default_tts_providers=False,
        )
        stub_el = _StubTTSProvider(
            VoiceProvider.ELEVENLABS, is_cloud=True, fail=elevenlabs_fail, delay_sec=tts_delay_sec
        )
        stub_piper = _StubTTSProvider(
            VoiceProvider.PIPER_LOCAL, is_cloud=False, fail=False, delay_sec=tts_delay_sec
        )
        speech.tts.register_provider(stub_el)
        speech.tts.register_provider(stub_piper)

        boot = await kernel.boot()
        self.assertTrue(boot.succeeded, boot.error)
        snap = await kernel.health_snapshot()
        self.assertEqual(snap.overall_status, HealthStatus.HEALTHY)
        return kernel, bus, sec, personality_svcs, speech, stub_el, stub_piper

    def test_layer5_speech_passes_7_layer_ast_and_zero_franchise_guard(self) -> None:
        report = LayerDependencyValidator(REPO_ROOT).validate()
        self.assertTrue(report.passed, f"Architecture violations: {report.violations}")

        forbidden = ("iron man", "stark", "avengers", "ultron", "arc reactor", "repulsor", "spotify")
        for py_file in (REPO_ROOT / "backend" / "voice").rglob("*.py"):
            text = py_file.read_text(encoding="utf-8").lower()
            for term in forbidden:
                self.assertNotIn(term, text, f"Forbidden term '{term}' in {py_file.name}")

    def test_elevenlabs_adapter_sets_xi_api_key_header_without_hardcoding(self) -> None:
        el = ElevenLabsTTSProvider(api_key="test_el_key_123", default_voice_id="voice_abc")
        self.assertEqual(el._auth_headers()["xi-api-key"], "test_el_key_123")

    async def test_streaming_stt_endpoints_utterance_on_natural_pause(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, _, _, speech, _, _ = await self._boot_stack(Path(tmp))
            try:
                self.assertIsNone(await speech.stt.ingest_frame(_tone_frame(120, hint="Run full")))
                self.assertIsNone(await speech.stt.ingest_frame(_tone_frame(120, hint="diagnostics now")))
                self.assertTrue(speech.stt.is_capturing_speech)

                self.assertIsNone(await speech.stt.ingest_frame(_silence_frame(200)))
                self.assertIsNone(await speech.stt.ingest_frame(_silence_frame(200)))

                final_chunk = await speech.stt.ingest_frame(_silence_frame(250))
                self.assertIsNotNone(final_chunk)
                assert final_chunk is not None
                self.assertTrue(final_chunk.is_final)
                self.assertEqual(final_chunk.text, "Run full diagnostics now")
                self.assertFalse(speech.stt.is_capturing_speech)
            finally:
                await kernel.shutdown()

    async def test_tts_elevenlabs_primary_piper_fallback_and_lockdown_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, _, _, speech, stub_el, stub_piper = await self._boot_stack(
                Path(tmp), elevenlabs_fail=True
            )
            try:
                res, chunks = await speech.tts.synthesize_all(
                    "All core services are nominal. Diagnostics are ready."
                )
                self.assertTrue(res.completed)
                self.assertTrue(res.fallback_used)
                self.assertEqual(res.provider_used, VoiceProvider.PIPER_LOCAL)
                self.assertEqual(res.voice_id, "en_GB-alan-medium")
                self.assertEqual(len(chunks), 2)
                self.assertEqual(len(stub_el.calls), 2)
                self.assertEqual(len(stub_piper.calls), 2)
            finally:
                await kernel.shutdown()

        with tempfile.TemporaryDirectory() as tmp2:
            kernel2, _, sec2, _, speech2, stub_el2, stub_piper2 = await self._boot_stack(
                Path(tmp2), elevenlabs_fail=False
            )
            try:
                await sec2.lockdown.activate(actor="local_owner", reason="Voice lockdown drill")
                res2, _ = await speech2.tts.synthesize_all("Security lockdown active.")
                self.assertTrue(res2.completed)
                self.assertEqual(res2.provider_used, VoiceProvider.PIPER_LOCAL)
                self.assertEqual(len(stub_el2.calls), 0)
                self.assertEqual(len(stub_piper2.calls), 1)
            finally:
                await kernel2.shutdown()

    async def test_voice_settings_persistence_across_cold_restart(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            k1, _, _, _, sp1, _, _ = await self._boot_stack(base)
            await sp1.tts.update_audio_settings(
                primary_provider=VoiceProvider.PIPER_LOCAL,
                speaking_rate=1.25,
                volume_pct=60,
                mic_device_id="win_mic_array_01",
                speaker_device_id="win_speakers_01",
                piper_voice_model="en_GB-northern_english_male-medium",
            )
            await k1.shutdown()

            k2, _, _, _, sp2, _, _ = await self._boot_stack(base)
            try:
                st = sp2.tts.session_state
                self.assertEqual(st.primary_provider, VoiceProvider.PIPER_LOCAL)
                self.assertEqual(st.speaking_rate, 1.25)
                self.assertEqual(st.volume_pct, 60)
                self.assertEqual(st.mic_device_id, "win_mic_array_01")
                self.assertEqual(
                    sp2.tts.get_voice_id(VoiceProvider.PIPER_LOCAL),
                    "en_GB-northern_english_male-medium",
                )
            finally:
                await k2.shutdown()

    async def test_f9_and_stand_down_interrupt_cut_tts_instantly_and_preserve_background_jobs(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, bus, _, p_svcs, speech, _, _ = await self._boot_stack(
                Path(tmp), tts_delay_sec=0.05
            )
            try:
                bg_finished = {"done": False}

                async def _background_research() -> None:
                    await asyncio.sleep(0.18)
                    bg_finished["done"] = True

                bg_task = asyncio.create_task(_background_research())

                delivered_chunks: list[AudioOutputChunk] = []

                async def _sink(chunk: AudioOutputChunk) -> None:
                    delivered_chunks.append(chunk)
                    await asyncio.sleep(0.06)

                long_speech = (
                    "First sentence delivered cleanly. "
                    "Second sentence starts streaming now. "
                    "Third sentence should never play after F9. "
                    "Fourth sentence also cut off."
                )

                playback_future = asyncio.create_task(
                    speech.interruption.speak_streaming(long_speech, audio_sink=_sink)
                )
                await asyncio.sleep(0.13)
                f9_rec = await speech.interruption.trigger_f9()
                playback_res = await playback_future

                self.assertTrue(f9_rec.was_speaking)
                self.assertEqual(f9_rec.event.source, InterruptSource.GLOBAL_F9)
                self.assertTrue(f9_rec.background_tasks_preserved)
                self.assertFalse(f9_rec.switched_to_quiet_mode)
                self.assertTrue(playback_res.interrupted)
                self.assertLess(playback_res.chunks_emitted, 4)
                self.assertIn("First sentence", f9_rec.spoken_prefix)
                self.assertTrue(f9_rec.interrupted_remainder)

                await bg_task
                self.assertTrue(bg_finished["done"])

                self.assertEqual(
                    p_svcs.personality.conversation_mode, ConversationMode.COMPANION_TALK_FIRST
                )
                stand_down_rec = await speech.interruption.trigger_stand_down()
                self.assertTrue(stand_down_rec.switched_to_quiet_mode)
                self.assertEqual(p_svcs.personality.conversation_mode, ConversationMode.QUIET)

                voice_events = await bus.read_stream(StreamChannel.VOICE_EVENTS)
                interrupt_events = [e for e in voice_events if e.event_type == "speech.interrupt"]
                self.assertGreaterEqual(len(interrupt_events), 2)
            finally:
                await kernel.shutdown()


if __name__ == "__main__":
    unittest.main()
