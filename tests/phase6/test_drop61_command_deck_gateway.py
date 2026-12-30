from __future__ import annotations

import asyncio
import json
from pathlib import Path
import tempfile
import unittest

from jarvis_contracts import (
    AgentDomain,
    ApprovalCategory,
    ApprovalStatus,
    DataFreshness,
    VisualEnvironment,
    VoiceProvider,
    WorkspaceId,
)

from backend.agents import register_agent_runtime_service, register_all_25_agents
from backend.bus import BusEvent, EventBus, StreamChannel, register_bus_services
from backend.interface import (
    CommandDeckGateway,
    DeckClientCommand,
    DeckCommandType,
    register_interface_gateway_service,
)
from backend.kernel import HealthStatus, JarvisKernel, LayerDependencyValidator
from backend.orchestrator import register_personality_services
from backend.security import SecurityRuntime, register_security_services
from backend.storage import (
    CredentialVault,
    DatabaseManager,
    LocalVectorStore,
    StorageContainer,
    register_storage_services,
)
from backend.voice import (
    BaseSTTProvider,
    BaseTTSProvider,
    TranscriptChunk,
    VoiceRuntimeConfig,
    register_speech_services,
    register_voice_pipeline_service,
    register_wake_word_service,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_MASTER_KEY = "jarvis_phase6_drop61_master_key_32bytes!"


class _StubSTT(BaseSTTProvider):
    engine_name = "stub_stt"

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
        return TranscriptChunk(text="", is_final=True, engine=self.engine_name)


class _StubTTS(BaseTTSProvider):
    provider_type = VoiceProvider.PIPER_LOCAL
    is_cloud = False

    async def is_available(self) -> bool:
        return True

    async def synthesize_segment(
        self, text: str, *, voice_id: str, speaking_rate: float = 1.0
    ) -> tuple[bytes, str]:
        return text.encode("utf-8"), "audio/pcm"


class TestDrop61CommandDeckGatewayAndShell(unittest.IsolatedAsyncioTestCase):
    async def _boot_full_7_layer_stack(
        self, base_dir: Path
    ) -> tuple[JarvisKernel, StorageContainer, EventBus, SecurityRuntime, CommandDeckGateway]:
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
            kernel, storage, bus, approval_signing_secret="phase6-drop61-secret"
        )
        p_svcs = register_personality_services(kernel, storage, bus)
        agents = register_agent_runtime_service(kernel, storage, bus, sec)
        wake = register_wake_word_service(kernel, storage, bus, config=cfg)
        speech = register_speech_services(
            kernel,
            storage,
            bus,
            sec,
            config=cfg,
            wake_detector=wake,
            personality=p_svcs.personality,
            stt_provider=_StubSTT(),
            register_default_tts_providers=False,
        )
        speech.tts.register_provider(_StubTTS())
        pipeline = register_voice_pipeline_service(
            kernel,
            wake_detector=wake,
            speech=speech,
            agent_runtime=agents,
            security=sec,
            bus=bus,
            personality=p_svcs.personality,
        )
        gateway = register_interface_gateway_service(
            kernel,
            storage,
            bus,
            sec,
            agents=agents,
            personality=p_svcs.personality,
            interruption=speech.interruption,
            voice_pipeline=pipeline,
        )

        boot = await kernel.boot()
        self.assertTrue(boot.succeeded, boot.error)
        snap = await kernel.health_snapshot()
        self.assertEqual(snap.overall_status, HealthStatus.HEALTHY)
        await register_all_25_agents(agents)
        return kernel, storage, bus, sec, gateway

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
        for directory in (REPO_ROOT / "backend" / "interface", REPO_ROOT / "frontend"):
            for path in directory.rglob("*"):
                if path.is_file() and path.suffix in {".py", ".ts", ".tsx", ".json", ".css"}:
                    text = path.read_text(encoding="utf-8").lower()
                    for term in forbidden:
                        self.assertNotIn(
                            term,
                            text,
                            f"Forbidden term '{term}' in {path.relative_to(REPO_ROOT)}",
                        )

    def test_frontend_pure_black_nextjs_r3f_shell_structure(self) -> None:
        fe = REPO_ROOT / "frontend"
        required = [
            fe / "package.json",
            fe / "next.config.ts",
            fe / "tsconfig.json",
            fe / "src" / "lib" / "deckTypes.ts",
            fe / "src" / "lib" / "wsClient.ts",
            fe / "src" / "components" / "NeuralOrbCanvas.tsx",
            fe / "src" / "components" / "CommandDeckShell.tsx",
            fe / "src" / "app" / "globals.css",
            fe / "src" / "app" / "layout.tsx",
            fe / "src" / "app" / "page.tsx",
        ]
        for path in required:
            self.assertTrue(path.is_file(), f"Missing frontend file: {path}")

        pkg = json.loads((fe / "package.json").read_text(encoding="utf-8"))
        self.assertIn("three", pkg["dependencies"])
        self.assertIn("@react-three/fiber", pkg["dependencies"])
        self.assertIn("next", pkg["dependencies"])

        ws_ts = (fe / "src" / "lib" / "wsClient.ts").read_text(encoding="utf-8")
        self.assertIn("ws://127.0.0.1:8000/ws/v1/deck", ws_ts)

        orb_tsx = (fe / "src" / "components" / "NeuralOrbCanvas.tsx").read_text(encoding="utf-8")
        self.assertIn("#000000", orb_tsx)
        self.assertIn("reducedMotion", orb_tsx)

    async def test_telemetry_frame_honest_feeds_and_realtime_bus_fanout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, bus, _, gateway = await self._boot_full_7_layer_stack(Path(tmp))
            try:
                frame = await gateway.build_telemetry_frame()
                self.assertEqual(frame.kernel_status, "healthy")
                self.assertEqual(frame.registered_agents_count, 25)
                self.assertFalse(frame.music_controls_enabled)
                self.assertEqual(frame.laptop_navigation_status, "ON_HOLD")
                self.assertGreaterEqual(frame.host_vitals["logical_cores"], 1)
                self.assertTrue(
                    all(w.freshness == DataFreshness.UNAVAILABLE for w in frame.feed_widgets)
                )

                # Connected client receives real-time EventBus events over DeckTelemetryHub
                async with gateway.hub.connect_client() as client_q:
                    self.assertEqual(gateway.hub.client_count, 1)
                    await bus.publish(
                        BusEvent(
                            stream=StreamChannel.VOICE_EVENTS,
                            event_type="wake_word.detected",
                            producer="test",
                            payload={"trigger": "hey_jarvis"},
                        )
                    )
                    pushed = await asyncio.wait_for(client_q.get(), timeout=1.0)
                    self.assertEqual(pushed.message_type, "bus_event")
                    self.assertEqual(pushed.channel, StreamChannel.VOICE_EVENTS.value)
                    self.assertEqual(pushed.payload["event_type"], "wake_word.detected")
            finally:
                await kernel.shutdown()

    async def test_deck_commands_layout_lock_approvals_and_utterance_execution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            kernel, storage, _, sec, gateway = await self._boot_full_7_layer_stack(base)
            try:
                # 1. Switch workspace, set theme, lock layout, and save snapshot
                res_ws = await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SWITCH_WORKSPACE,
                        payload={"workspace": WorkspaceId.HOME.value},
                    )
                )
                self.assertTrue(res_ws.succeeded)

                res_theme = await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SET_THEME,
                        payload={"accent_hex": "#00E699", "reduced_motion": True},
                    )
                )
                self.assertTrue(res_theme.succeeded)
                self.assertEqual(gateway.visual_state.accent_hex, "#00E699")

                await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.TOGGLE_LAYOUT_LOCK,
                        payload={"locked": True},
                    )
                )
                res_save = await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SAVE_LAYOUT,
                        payload={"name": "Locked Pure-Black Deck"},
                    )
                )
                self.assertTrue(res_save.succeeded)

                # Automatic environment switch MUST respect manual_layout_locked
                auto_blocked = await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SWITCH_ENVIRONMENT,
                        payload={
                            "environment": VisualEnvironment.NIGHT.value,
                            "automatic_adaptation": True,
                        },
                    )
                )
                self.assertFalse(auto_blocked.succeeded)
                self.assertEqual(auto_blocked.error, "manual_layout_locked")

                # 2. Submit command via Deck command bar -> executes real Diagnostics macro
                utt = await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SUBMIT_UTTERANCE,
                        payload={"text": "Run a full diagnostics check", "speak_response": False},
                    )
                )
                self.assertTrue(utt.succeeded)
                self.assertEqual(utt.data["matched_macro_id"], "macro.full_diagnostics")

                # 3. Approval decision through Deck rejects non-owner, accepts local_owner
                apv = await sec.approvals.request_approval(
                    category=ApprovalCategory.DELETE_FILE,
                    requesting_agent=AgentDomain.SYSTEM_CONTROL,
                    command_id="file.delete",
                    summary="Delete scratch log",
                    exact_action_preview={"path": "scratch.log"},
                    idempotency_key="deck-apv-001",
                )
                non_owner = await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.DECIDE_APPROVAL,
                        actor="remote_guest",
                        payload={"approval_id": str(apv.approval_id), "approve": True},
                    )
                )
                self.assertFalse(non_owner.succeeded)

                owner_ok = await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.DECIDE_APPROVAL,
                        actor="local_owner",
                        payload={"approval_id": str(apv.approval_id), "approve": True},
                    )
                )
                self.assertTrue(owner_ok.succeeded)
                self.assertTrue(owner_ok.data["token_issued"])
                updated = await storage.approvals.get(apv.approval_id)
                assert updated is not None
                self.assertEqual(updated.status, ApprovalStatus.APPROVED)
            finally:
                await kernel.shutdown()

            # Cold restart: persisted accent_hex and manual_layout_locked restore cleanly
            kernel2, _, _, _, gateway2 = await self._boot_full_7_layer_stack(base)
            try:
                self.assertEqual(gateway2.visual_state.accent_hex, "#00E699")
                self.assertTrue(gateway2.visual_state.manual_layout_locked)
                self.assertTrue(gateway2.visual_state.reduced_motion)
            finally:
                await kernel2.shutdown()


if __name__ == "__main__":
    unittest.main()
