from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from jarvis_contracts import ApprovalCategory, VoiceProvider

from backend.interface import (
    DeckClientCommand,
    DeckCommandType,
    HUD_WORKSPACES_17,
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


class TestDrop71KernelAndMindWorkspaces(unittest.IsolatedAsyncioTestCase):
    def _build_app(self, base: Path) -> JarvisApplication:
        cfg = JarvisAppConfig(
            host="127.0.0.1",
            port=8000,
            repo_root=REPO_ROOT,
            data_dir=base / "data",
            master_key="jarvis_drop71_master_key_32bytes_ok!",
            ipc_secret="jarvis_drop71_ipc_secret_32bytes_ok!",
            approval_signing_secret="jarvis_drop71_jwt_secret_32bytes_ok!",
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
        return app

    def test_all_7_layers_pass_ast_and_zero_franchise_music_guard(self) -> None:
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
                if path.is_file() and path.suffix in {".py", ".ts", ".tsx"}:
                    text = path.read_text(encoding="utf-8").lower()
                    for term in forbidden:
                        self.assertNotIn(
                            term,
                            text,
                            f"Forbidden term '{term}' in {path.relative_to(REPO_ROOT)}",
                        )

    def test_frontend_kernel_and_mind_workspace_components_exist(self) -> None:
        ws_dir = REPO_ROOT / "frontend" / "src" / "components" / "workspaces"
        required = [
            ws_dir / "KernelWorkspaces.tsx",
            ws_dir / "MindWorkspaces.tsx",
            ws_dir / "WorkspaceStageOverlay.tsx",
        ]
        for path in required:
            self.assertTrue(path.is_file(), f"Missing workspace UI file: {path}")

        kernel_txt = (ws_dir / "KernelWorkspaces.tsx").read_text(encoding="utf-8")
        for sym in (
            "LiveAgentMatrixWorkspace",
            "CustomCommandsWorkspace",
            "EngineeringWorkshopWorkspace",
            "CodingStudioWorkspace",
            "SecurityAirlockWorkspace",
        ):
            self.assertIn(sym, kernel_txt)

        mind_txt = (ws_dir / "MindWorkspaces.tsx").read_text(encoding="utf-8")
        for sym in (
            "CognitiveChatWorkspace",
            "ResearchWorkspace",
            "MemoryVaultWorkspace",
            "ReportsWorkspace",
        ):
            self.assertIn(sym, mind_txt)

    async def test_all_17_workspace_snapshots_and_interactive_kernel_mind_actions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = self._build_app(Path(tmp))
            await app.boot()
            try:
                health = await app.kernel.health_snapshot()
                self.assertEqual(health.overall_status, HealthStatus.HEALTHY)

                for item in HUD_WORKSPACES_17:
                    res = await app.gateway.handle_command(
                        DeckClientCommand(
                            command_type=DeckCommandType.FETCH_WORKSPACE,
                            payload={"slug": item["slug"]},
                        )
                    )
                    self.assertTrue(res.succeeded, f"Failed snapshot for {item['slug']}: {res.error}")

                matrix_snap = await app.gateway.workspaces.get_snapshot("live_agent_matrix")
                self.assertEqual(matrix_snap.data["agent_count"], 25)
                self.assertEqual(matrix_snap.data["subagent_count"], 115)

                macros_snap = await app.gateway.workspaces.get_snapshot("custom_commands")
                self.assertEqual(macros_snap.data["macro_count"], 30)

                idea_res = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "memory_vault",
                            "action": "capture_idea",
                            "payload": {
                                "title": "Cardiothoracic Valve Simulator",
                                "body": "3D hemodynamic flow visualiser",
                                "domain_tags": ["medicine", "3d"],
                            },
                        },
                    )
                )
                self.assertTrue(idea_res.succeeded, idea_res.error)
                mem_snap = await app.gateway.workspaces.get_snapshot("memory_vault")
                self.assertEqual(len(mem_snap.data["ideas"]), 1)

                ast_res = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "coding_studio",
                            "action": "ast_review",
                            "payload": {
                                "source_code": (
                                    "api_key = 'sk_live_secret_1234567890'\n"
                                    "try:\n    eval('1+1')\nexcept:\n    pass\n"
                                )
                            },
                        },
                    )
                )
                self.assertTrue(ast_res.succeeded)
                rules = {f["rule"] for f in ast_res.data["data"]["findings"]}
                self.assertEqual(rules, {"hardcoded_secret", "unsafe_dynamic_exec", "bare_except"})

                eng_res = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "engineering_workshop",
                            "action": "physics_faraday",
                            "payload": {"turns": 100, "delta_flux_wb": 0.02, "delta_t_s": 0.1},
                        },
                    )
                )
                self.assertTrue(eng_res.succeeded)
                self.assertAlmostEqual(eng_res.data["data"]["induced_emf_v"], -20.0, places=4)

                res_q = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "research",
                            "action": "queue_overnight",
                            "payload": {"topic": "Minimally invasive valve repair advances"},
                        },
                    )
                )
                self.assertTrue(res_q.succeeded)
                res_snap = await app.gateway.workspaces.get_snapshot("research")
                self.assertEqual(len(res_snap.data["overnight_jobs"]), 1)

                mac_res = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "custom_commands",
                            "action": "run_macro",
                            "payload": {"trigger_text": "Initiate Clean Slate"},
                        },
                    )
                )
                self.assertTrue(mac_res.succeeded)
                self.assertTrue(mac_res.data["data"]["requires_approval"])

                guest_lock = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        actor="guest",
                        payload={
                            "slug": "security_airlock",
                            "action": "activate_lockdown",
                            "payload": {"reason": "unauthorized"},
                        },
                    )
                )
                self.assertFalse(guest_lock.succeeded)

                owner_lock = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        actor="local_owner",
                        payload={
                            "slug": "security_airlock",
                            "action": "activate_lockdown",
                            "payload": {"reason": "workspace drill"},
                        },
                    )
                )
                self.assertTrue(owner_lock.succeeded)
                self.assertTrue(app.security.lockdown.is_active)
                sec_snap = await app.gateway.workspaces.get_snapshot("security_airlock")
                self.assertTrue(sec_snap.data["lockdown_active"])
                self.assertEqual(
                    sec_snap.data["pending_approvals"][0]["category"],
                    ApprovalCategory.PRIVILEGED_OP.value,
                )
            finally:
                await app.shutdown()


if __name__ == "__main__":
    unittest.main()
