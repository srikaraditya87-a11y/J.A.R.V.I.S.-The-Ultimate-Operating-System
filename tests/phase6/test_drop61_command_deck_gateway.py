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
)

from backend.agents import register_agent_runtime_service, register_all_25_agents
from backend.bus import BusEvent, EventBus, StreamChannel, register_bus_services
from backend.interface import (
    AgentMatrixStatus,
    CenterpieceView,
    CircumstancePosture,
    CommandDeckGateway,
    DeckClientCommand,
    DeckCommandType,
    DeckMode,
    HUD_WORKSPACES_17,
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


class TestDrop61ResetCommandDeckGateway(unittest.IsolatedAsyncioTestCase):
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
        for directory in (REPO_ROOT / "backend" / "interface", REPO_ROOT / "frontend", REPO_ROOT / "desktop"):
            for path in directory.rglob("*"):
                if path.is_file() and path.suffix in {".py", ".ts", ".tsx", ".json", ".css", ".rs"}:
                    text = path.read_text(encoding="utf-8").lower()
                    for term in forbidden:
                        self.assertNotIn(
                            term,
                            text,
                            f"Forbidden term '{term}' in {path.relative_to(REPO_ROOT)}",
                        )

    def test_frontend_hud_chrome_and_tauri_auto_surface_structure(self) -> None:
        self.assertEqual(len(HUD_WORKSPACES_17), 17)
        fe = REPO_ROOT / "frontend"
        required = [
            fe / "package.json",
            fe / "next.config.ts",
            fe / "tsconfig.json",
            fe / "tailwind.config.ts",
            fe / "postcss.config.mjs",
            fe / "src" / "lib" / "deckTypes.ts",
            fe / "src" / "lib" / "wsClient.ts",
            fe / "src" / "components" / "TopStatusCapsule.tsx",
            fe / "src" / "components" / "DualModeRail.tsx",
            fe / "src" / "components" / "BottomStatusStrip.tsx",
            fe / "src" / "components" / "CommandDeckChrome.tsx",
            fe / "src" / "app" / "globals.css",
            fe / "src" / "app" / "layout.tsx",
            fe / "src" / "app" / "page.tsx",
        ]
        for path in required:
            self.assertTrue(path.is_file(), f"Missing frontend file: {path}")

        pkg = json.loads((fe / "package.json").read_text(encoding="utf-8"))
        self.assertIn("three", pkg["dependencies"])
        self.assertIn("@react-three/fiber", pkg["dependencies"])

        win_rs = (REPO_ROOT / "desktop" / "src-tauri" / "src" / "window_ctrl.rs").read_text(encoding="utf-8")
        self.assertIn("surface_on_wake_or_hover", win_rs)
        lib_rs = (REPO_ROOT / "desktop" / "src-tauri" / "src" / "lib.rs").read_text(encoding="utf-8")
        self.assertIn("surface_command_deck", lib_rs)

    async def test_telemetry_25_agent_matrix_honest_feeds_and_wake_auto_surface(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, bus, _, gateway = await self._boot_full_7_layer_stack(Path(tmp))
            try:
                frame = await gateway.build_telemetry_frame()
                self.assertEqual(frame.kernel_status, "healthy")
                self.assertEqual(frame.registered_agents_count, 25)
                self.assertEqual(len(frame.agents_matrix), 25)
                self.assertEqual(frame.agents_matrix[0].status, AgentMatrixStatus.IDLE)
                self.assertFalse(frame.music_controls_enabled)
                self.assertEqual(frame.laptop_navigation_status, "ON_HOLD")
                self.assertTrue(frame.situational.ambient_buffer_enabled)
                self.assertEqual(frame.situational.ambient_window_seconds, 45)
                self.assertTrue(
                    all(w.freshness == DataFreshness.UNAVAILABLE for w in frame.feed_widgets)
                )

                # Voice wake event automatically triggers an auto_surface + stimulus packet
                async with gateway.hub.connect_client() as client_q:
                    await bus.publish(
                        BusEvent(
                            stream=StreamChannel.VOICE_EVENTS,
                            event_type="wake_word.detected",
                            producer="voice.wake_word",
                            payload={"trigger": "jarvis"},
                        )
                    )
                    m1 = await asyncio.wait_for(client_q.get(), timeout=1.0)
                    m2 = await asyncio.wait_for(client_q.get(), timeout=1.0)
                    types = {m1.message_type, m2.message_type}
                    self.assertEqual(types, {"bus_event", "auto_surface"})
                    surface_msg = m1 if m1.message_type == "auto_surface" else m2
                    self.assertGreaterEqual(surface_msg.payload["stimulus_energy"], 0.9)
            finally:
                await kernel.shutdown()

    async def test_hover_reveal_situational_controls_approvals_and_cold_restart(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            kernel, storage, _, sec, gateway = await self._boot_full_7_layer_stack(base)
            try:
                # Hover reveal raises stimulus energy
                hov = await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.HOVER_REVEAL,
                        payload={"hovered": True},
                    )
                )
                self.assertTrue(hov.succeeded)
                self.assertTrue(gateway.visual_state.hovered)
                self.assertGreaterEqual(gateway.situational_state.stimulus_energy, 0.45)

                # Switch mode, centerpiece, workspace slug, ambient buffer & circumstance
                await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SET_DECK_MODE,
                        payload={"deck_mode": DeckMode.COMMAND_DECK.value},
                    )
                )
                await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SWITCH_WORKSPACE,
                        payload={"workspace_slug": "globe_3d"},
                    )
                )
                self.assertEqual(gateway.visual_state.centerpiece, CenterpieceView.EARTH_GLOBE)

                amb = await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.TOGGLE_AMBIENT_BUFFER,
                        payload={"enabled": True, "window_seconds": 60},
                    )
                )
                self.assertTrue(amb.succeeded)
                self.assertEqual(gateway.situational_state.ambient_window_seconds, 60)

                circ = await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SET_CIRCUMSTANCE,
                        payload={
                            "posture": CircumstancePosture.MEETING_IMMINENT.value,
                            "proactive_brief": "Urgent meeting in 3m — background indexing paused.",
                        },
                    )
                )
                self.assertTrue(circ.succeeded)
                self.assertEqual(
                    gateway.situational_state.posture, CircumstancePosture.MEETING_IMMINENT
                )

                # Theme + Manual layout lock + save
                await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SET_THEME,
                        payload={"accent_hex": "#00E699", "reduced_motion": True},
                    )
                )
                await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.TOGGLE_LAYOUT_LOCK,
                        payload={"locked": True},
                    )
                )
                await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SAVE_LAYOUT,
                        payload={"name": "Pinned Neural Deck"},
                    )
                )

                # Automatic environment change blocked by manual lock
                blocked = await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SWITCH_ENVIRONMENT,
                        payload={
                            "environment": VisualEnvironment.NIGHT.value,
                            "automatic_adaptation": True,
                        },
                    )
                )
                self.assertFalse(blocked.succeeded)
                self.assertEqual(blocked.error, "manual_layout_locked")

                # Security Airlock approval requires local_owner
                apv = await sec.approvals.request_approval(
                    category=ApprovalCategory.DELETE_FILE,
                    requesting_agent=AgentDomain.SYSTEM_CONTROL,
                    command_id="file.delete",
                    summary="Delete obsolete temp file",
                    exact_action_preview={"path": "temp.log"},
                    idempotency_key="airlock-test-001",
                )
                guest = await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.DECIDE_APPROVAL,
                        actor="guest",
                        payload={"approval_id": str(apv.approval_id), "approve": True},
                    )
                )
                self.assertFalse(guest.succeeded)

                owner = await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.DECIDE_APPROVAL,
                        actor="local_owner",
                        payload={"approval_id": str(apv.approval_id), "approve": True},
                    )
                )
                self.assertTrue(owner.succeeded)
                self.assertTrue(owner.data["token_issued"])
                row = await storage.approvals.get(apv.approval_id)
                assert row is not None
                self.assertEqual(row.status, ApprovalStatus.APPROVED)

                # Command bar utterance executes Diagnostics macro end-to-end
                utt = await gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SUBMIT_UTTERANCE,
                        payload={"text": "Run a full diagnostics check", "speak_response": False},
                    )
                )
                self.assertTrue(utt.succeeded)
                self.assertEqual(utt.data["matched_macro_id"], "macro.full_diagnostics")
            finally:
                await kernel.shutdown()

            # Cold restart: persisted mode, centerpiece, accent, lock, and 60s ambient buffer recover
            kernel2, _, _, _, gateway2 = await self._boot_full_7_layer_stack(base)
            try:
                self.assertEqual(gateway2.visual_state.deck_mode, DeckMode.COMMAND_DECK)
                self.assertEqual(gateway2.visual_state.centerpiece, CenterpieceView.EARTH_GLOBE)
                self.assertEqual(gateway2.visual_state.accent_hex, "#00E699")
                self.assertTrue(gateway2.visual_state.manual_layout_locked)
                self.assertEqual(gateway2.situational_state.ambient_window_seconds, 60)
            finally:
                await kernel2.shutdown()


if __name__ == "__main__":
    unittest.main()
