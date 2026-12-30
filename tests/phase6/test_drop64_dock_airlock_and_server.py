from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from jarvis_contracts import (
    AgentDomain,
    ApprovalCategory,
    ApprovalStatus,
    VoiceProvider,
)

from backend.interface import (
    DeckClientCommand,
    DeckCommandType,
    JarvisAppConfig,
    JarvisApplication,
)
from backend.kernel import HealthStatus, LayerDependencyValidator
from backend.voice import BaseSTTProvider, BaseTTSProvider, TranscriptChunk, VoiceRuntimeConfig

REPO_ROOT = Path(__file__).resolve().parents[2]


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


class TestDrop64DockAirlockAndUnifiedServer(unittest.IsolatedAsyncioTestCase):
    def test_all_7_layers_including_main_pass_ast_and_zero_franchise_music_guard(self) -> None:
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
        targets = [
            REPO_ROOT / "backend" / "main.py",
            *(REPO_ROOT / "backend" / "interface").rglob("*.py"),
            *(REPO_ROOT / "frontend").rglob("*.ts"),
            *(REPO_ROOT / "frontend").rglob("*.tsx"),
        ]
        for path in targets:
            if path.is_file():
                text = path.read_text(encoding="utf-8").lower()
                for term in forbidden:
                    self.assertNotIn(
                        term,
                        text,
                        f"Forbidden term '{term}' in {path.relative_to(REPO_ROOT)}",
                    )

    def test_dock_airlock_and_agent_matrix_frontend_components_exist(self) -> None:
        fe_comp = REPO_ROOT / "frontend" / "src" / "components"
        matrix_path = fe_comp / "AgentMatrixPanel.tsx"
        airlock_path = fe_comp / "SecurityAirlockCard.tsx"
        dock_path = fe_comp / "CommandDeckDock.tsx"
        chrome_path = fe_comp / "CommandDeckChrome.tsx"
        main_py = REPO_ROOT / "backend" / "main.py"

        for p in (matrix_path, airlock_path, dock_path, chrome_path, main_py):
            self.assertTrue(p.is_file(), f"Missing Drop 6.4 file: {p}")

        airlock_txt = airlock_path.read_text(encoding="utf-8")
        for sym in (
            "SECURITY AIRLOCK",
            "Click & Hold to Approve",
            "HOLD_DURATION_MS",
            "onPointerDown",
            "Deny",
        ):
            self.assertIn(sym, airlock_txt)

        dock_txt = dock_path.read_text(encoding="utf-8")
        for sym in (
            "FOCUS DECK",
            "TASK ORCHESTRATOR",
            "QUICK TOOLS",
            "WORLD CLOCK",
            "SecurityAirlockCard",
            "SIX_CONTINENT_HUBS",
        ):
            self.assertIn(sym, dock_txt)

        matrix_txt = matrix_path.read_text(encoding="utf-8")
        self.assertIn("AGENT MATRIX", matrix_txt)
        self.assertIn("AgentMiniWave", matrix_txt)
        self.assertIn("RECENT ACTIVITY", matrix_txt)

        main_txt = main_py.read_text(encoding="utf-8")
        self.assertIn("127.0.0.1", main_txt)
        self.assertIn("create_fastapi_app", main_txt)

    async def test_unified_7_layer_jarvis_application_boot_telemetry_and_airlock_flow(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = JarvisAppConfig(
                host="127.0.0.1",
                port=8000,
                repo_root=REPO_ROOT,
                data_dir=base / "data",
                master_key="jarvis_drop64_master_key_32bytes_ok!",
                ipc_secret="jarvis_drop64_ipc_secret_32bytes_ok!",
                approval_signing_secret="jarvis_drop64_jwt_secret_32bytes_ok!",
                dry_run_computer=True,
                voice_config=VoiceRuntimeConfig(
                    primary_provider=VoiceProvider.PIPER_LOCAL,
                    fallback_provider=VoiceProvider.PIPER_LOCAL,
                    piper_voice_model="en_GB-alan-medium",
                ),
            )
            app = JarvisApplication.build(
                cfg,
                allowed_roots=[base / "Documents"],
                stt_provider=_StubSTT(),
                register_default_tts_providers=False,
            )
            app.speech.tts.register_provider(_StubTTS())
            await app.boot()
            try:
                health = await app.kernel.health_snapshot()
                self.assertEqual(health.overall_status, HealthStatus.HEALTHY)
                self.assertEqual(len(app.agents.list_registered_agents()), 25)

                utt = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SUBMIT_UTTERANCE,
                        payload={"text": "Run a full diagnostics check", "speak_response": False},
                    )
                )
                self.assertTrue(utt.succeeded)
                frame = await app.telemetry_snapshot()
                self.assertEqual(len(frame.orchestrator_steps), 4)
                self.assertEqual(frame.orchestrator_steps[0].status, "completed")
                self.assertIsNotNone(frame.orchestrator_steps[0].duration_ms)

                apv = await app.security.approvals.request_approval(
                    category=ApprovalCategory.DELETE_FILE,
                    requesting_agent=AgentDomain.SYSTEM_CONTROL,
                    command_id="file.delete",
                    summary="Delete temporary scratch directory",
                    exact_action_preview={"path": str(base / "Documents" / "scratch.tmp")},
                    idempotency_key="airlock-drop64-001",
                )
                frame_with_apv = await app.telemetry_snapshot()
                self.assertEqual(frame_with_apv.pending_approvals_count, 1)
                self.assertEqual(
                    frame_with_apv.pending_approvals[0]["approval_id"], str(apv.approval_id)
                )

                decided = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.DECIDE_APPROVAL,
                        actor="local_owner",
                        payload={"approval_id": str(apv.approval_id), "approve": True},
                    )
                )
                self.assertTrue(decided.succeeded)
                self.assertTrue(decided.data["token_issued"])
                row = await app.storage.approvals.get(apv.approval_id)
                assert row is not None
                self.assertEqual(row.status, ApprovalStatus.APPROVED)

                frame_after = await app.telemetry_snapshot()
                self.assertEqual(frame_after.pending_approvals_count, 0)
            finally:
                await app.shutdown()


if __name__ == "__main__":
    unittest.main()
