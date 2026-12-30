from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from jarvis_contracts import VisualEnvironment, VoiceProvider

from backend.interface import (
    CenterpieceView,
    DeckClientCommand,
    DeckCommandType,
    DeckMode,
    JarvisAppConfig,
    JarvisApplication,
    SNAP_GRID_PX,
    snap_to_grid_px,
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


class TestDrop73LayoutPersistenceAndAccessibility(unittest.IsolatedAsyncioTestCase):
    def _build_app(self, base: Path) -> JarvisApplication:
        cfg = JarvisAppConfig(
            host="127.0.0.1",
            port=8000,
            repo_root=REPO_ROOT,
            data_dir=base / "data",
            master_key="jarvis_drop73_master_key_32bytes_ok!",
            ipc_secret="jarvis_drop73_ipc_secret_32bytes_ok!",
            approval_signing_secret="jarvis_drop73_jwt_secret_32bytes_ok!",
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
        for directory in (REPO_ROOT / "backend" / "interface", REPO_ROOT / "frontend", REPO_ROOT / "docs"):
            for path in directory.rglob("*"):
                if path.is_file() and path.suffix in {".py", ".ts", ".tsx", ".css", ".md"}:
                    text = path.read_text(encoding="utf-8").lower()
                    for term in forbidden:
                        self.assertNotIn(
                            term,
                            text,
                            f"Forbidden term '{term}' in {path.relative_to(REPO_ROOT)}",
                        )

    def test_frontend_layout_drawer_keyboard_nav_and_high_contrast_css(self) -> None:
        fe_src = REPO_ROOT / "frontend" / "src"
        kb_path = fe_src / "lib" / "keyboardNav.ts"
        drawer_path = fe_src / "components" / "LayoutManagerDrawer.tsx"
        css_path = fe_src / "app" / "globals.css"
        chrome_path = fe_src / "components" / "CommandDeckChrome.tsx"

        for p in (kb_path, drawer_path, css_path, chrome_path):
            self.assertTrue(p.is_file(), f"Missing Drop 7.3 file: {p}")

        kb_txt = kb_path.read_text(encoding="utf-8")
        for sym in ("useDeckKeyboardNav", "KEYBOARD_SHORTCUT_LEGEND", "F9", "Alt + L", "Alt + G"):
            self.assertIn(sym, kb_txt)

        drawer_txt = drawer_path.read_text(encoding="utf-8")
        for sym in ("LayoutManagerDrawer", "ArrowLeft", "8px Snap", "Manual Lock", "Reset Defaults"):
            self.assertIn(sym, drawer_txt)

        css_txt = css_path.read_text(encoding="utf-8")
        self.assertIn(":focus-visible", css_txt)
        self.assertIn('data-high-contrast="true"', css_txt)

        chrome_txt = chrome_path.read_text(encoding="utf-8")
        self.assertIn("LayoutManagerDrawer", chrome_txt)
        self.assertIn("useDeckKeyboardNav", chrome_txt)
        self.assertIn("data-high-contrast", chrome_txt)

    def test_snap_to_grid_helper_rounds_to_8px_multiples_and_clamps(self) -> None:
        self.assertEqual(SNAP_GRID_PX, 8)
        self.assertEqual(snap_to_grid_px(13), 16)
        self.assertEqual(snap_to_grid_px(11), 8)
        self.assertEqual(snap_to_grid_px(-20, minimum=0), 0)
        self.assertEqual(snap_to_grid_px(2000, maximum=1440), 1440)

    async def test_multi_layout_crud_8px_snap_lock_guard_and_cold_restart_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            app = self._build_app(base)
            await app.boot()
            try:
                health = await app.kernel.health_snapshot()
                self.assertEqual(health.overall_status, HealthStatus.HEALTHY)

                # 1. Move 'agent_matrix' to non-aligned (915, 107) -> snaps to 8px multiples (912, 104)
                moved = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.UPDATE_PANEL_LAYOUT,
                        payload={"panel_id": "agent_matrix", "x": 915, "y": 107},
                    )
                )
                self.assertTrue(moved.succeeded, moved.error)
                matrix_panel = next(
                    p for p in moved.data["panels"] if p["panel_id"] == "agent_matrix"
                )
                self.assertEqual(matrix_panel["x"] % 8, 0)
                self.assertEqual(matrix_panel["y"] % 8, 0)
                self.assertEqual((matrix_panel["x"], matrix_panel["y"]), (912, 104))

                # 2. Save Layout A (Command Deck + 3D Globe + High Contrast + Locked)
                await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SET_DECK_MODE,
                        payload={"deck_mode": DeckMode.COMMAND_DECK.value},
                    )
                )
                await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SET_CENTERPIECE,
                        payload={"centerpiece": CenterpieceView.EARTH_GLOBE.value},
                    )
                )
                await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SET_THEME,
                        payload={"accent_hex": "#00E699", "high_contrast": True, "reduced_motion": True},
                    )
                )
                await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.TOGGLE_LAYOUT_LOCK,
                        payload={"locked": True},
                    )
                )
                save_a = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SAVE_LAYOUT,
                        payload={"name": "Mission Globe"},
                    )
                )
                self.assertTrue(save_a.succeeded, save_a.error)
                layout_a_id = save_a.data["layout"]["layout_id"]
                self.assertEqual(save_a.data["layout"]["version"], 1)

                # Automatic panel move MUST be blocked when manual_layout_locked=True
                auto_move = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.UPDATE_PANEL_LAYOUT,
                        payload={"panel_id": "agent_matrix", "x": 100, "automatic_adaptation": True},
                    )
                )
                self.assertFalse(auto_move.succeeded)
                self.assertEqual(auto_move.error, "manual_layout_locked")

                # 3. Release lock, switch to Night Focus + Cyan, save Layout B
                await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.TOGGLE_LAYOUT_LOCK,
                        payload={"locked": False},
                    )
                )
                await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SET_DECK_MODE,
                        payload={"deck_mode": DeckMode.FOCUS_NEURAL.value},
                    )
                )
                await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SWITCH_ENVIRONMENT,
                        payload={"environment": VisualEnvironment.NIGHT.value},
                    )
                )
                await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SET_THEME,
                        payload={"accent_hex": "#00D4FF", "high_contrast": False},
                    )
                )
                save_b = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.SAVE_LAYOUT,
                        payload={"name": "Night Neural"},
                    )
                )
                self.assertTrue(save_b.succeeded)
                layout_b_id = save_b.data["layout"]["layout_id"]

                # List layouts returns both A & B
                listed = await app.gateway.handle_command(
                    DeckClientCommand(command_type=DeckCommandType.LIST_LAYOUTS)
                )
                self.assertTrue(listed.succeeded)
                self.assertEqual(len(listed.data["layouts"]), 2)

                # 4. Activate Layout A -> restores Globe, Emerald, High Contrast, Lock, and snapped panels
                loaded = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.LOAD_LAYOUT,
                        payload={"layout_id": layout_a_id},
                    )
                )
                self.assertTrue(loaded.succeeded, loaded.error)
                self.assertEqual(app.gateway.visual_state.centerpiece, CenterpieceView.EARTH_GLOBE)
                self.assertEqual(app.gateway.visual_state.accent_hex, "#00E699")
                self.assertTrue(app.gateway.visual_state.high_contrast)
                self.assertTrue(app.gateway.visual_state.manual_layout_locked)

                # Delete Layout B -> only Layout A remains
                deleted = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.DELETE_LAYOUT,
                        payload={"layout_id": layout_b_id},
                    )
                )
                self.assertTrue(deleted.succeeded)
                listed_after = await app.gateway.handle_command(
                    DeckClientCommand(command_type=DeckCommandType.LIST_LAYOUTS)
                )
                self.assertEqual(len(listed_after.data["layouts"]), 1)
            finally:
                await app.shutdown()

            # 5. Cold restart: Layout A's snapped panel (912, 104), lock, high contrast & theme survive
            app2 = self._build_app(base)
            await app2.boot()
            try:
                frame = await app2.telemetry_snapshot()
                self.assertEqual(frame.visual_state.accent_hex, "#00E699")
                self.assertTrue(frame.visual_state.manual_layout_locked)
                self.assertTrue(frame.visual_state.high_contrast)
                self.assertTrue(frame.visual_state.snap_to_grid)
                restored_matrix = next(
                    p for p in frame.visual_state.panels if p["panel_id"] == "agent_matrix"
                )
                self.assertEqual((restored_matrix["x"], restored_matrix["y"]), (912, 104))
            finally:
                await app2.shutdown()


if __name__ == "__main__":
    unittest.main()
