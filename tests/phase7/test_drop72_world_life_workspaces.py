from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from jarvis_contracts import (
    ApprovalCategory,
    ConversationMode,
    DataFreshness,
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


class TestDrop72WorldAndLifeWorkspaces(unittest.IsolatedAsyncioTestCase):
    def _build_app(self, base: Path) -> JarvisApplication:
        cfg = JarvisAppConfig(
            host="127.0.0.1",
            port=8000,
            repo_root=REPO_ROOT,
            data_dir=base / "data",
            master_key="jarvis_drop72_master_key_32bytes_ok!",
            ipc_secret="jarvis_drop72_ipc_secret_32bytes_ok!",
            approval_signing_secret="jarvis_drop72_jwt_secret_32bytes_ok!",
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

    def test_frontend_world_and_life_workspace_components_and_overlay_routing(self) -> None:
        ws_dir = REPO_ROOT / "frontend" / "src" / "components" / "workspaces"
        world_path = ws_dir / "WorldWorkspaces.tsx"
        life_path = ws_dir / "LifeWorkspaces.tsx"
        overlay_path = ws_dir / "WorkspaceStageOverlay.tsx"

        for p in (world_path, life_path, overlay_path):
            self.assertTrue(p.is_file(), f"Missing Drop 7.2 UI file: {p}")

        world_txt = world_path.read_text(encoding="utf-8")
        for sym in ("NewsWorkspace", "MarketsWorkspace", "SportsLiveWorkspace", "WebMediaWorkspace"):
            self.assertIn(sym, world_txt)

        life_txt = life_path.read_text(encoding="utf-8")
        for sym in ("CommsCalendarWorkspace", "SettingsWorkspace"):
            self.assertIn(sym, life_txt)

        overlay_txt = overlay_path.read_text(encoding="utf-8")
        for sym in (
            "NewsWorkspace",
            "MarketsWorkspace",
            "SportsLiveWorkspace",
            "WebMediaWorkspace",
            "CommsCalendarWorkspace",
            "SettingsWorkspace",
        ):
            self.assertIn(sym, overlay_txt)

    async def test_world_workspaces_markets_inr_expenses_trade_block_sports_news_and_media(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = self._build_app(Path(tmp))
            await app.boot()
            try:
                health = await app.kernel.health_snapshot()
                self.assertEqual(health.overall_status, HealthStatus.HEALTHY)

                exp = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "markets",
                            "action": "log_expense",
                            "payload": {
                                "amount": "625.50",
                                "currency": "INR",
                                "category": "study",
                                "description": "Organic chemistry reference book",
                                "payment_method": "UPI",
                            },
                        },
                    )
                )
                self.assertTrue(exp.succeeded, exp.error)

                mkt_snap = await app.gateway.workspaces.get_snapshot(
                    "markets", feed_widgets=app.gateway._feed_widgets
                )
                self.assertEqual(mkt_snap.data["freshness"], DataFreshness.UNAVAILABLE.value)
                self.assertEqual(mkt_snap.data["totals_by_currency"]["INR"], "625.50")
                self.assertTrue(mkt_snap.data["autonomous_trading_prohibited"])

                trade = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "markets",
                            "action": "attempt_trade",
                            "payload": {"instruction": "Buy 50 shares right now"},
                        },
                    )
                )
                self.assertFalse(trade.succeeded)
                self.assertEqual(trade.error, "autonomous_financial_transactions_prohibited")

                news_snap = await app.gateway.workspaces.get_snapshot(
                    "news", feed_widgets=app.gateway._feed_widgets
                )
                self.assertEqual(news_snap.data["freshness"], DataFreshness.UNAVAILABLE.value)

                sp_res = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "sports_live",
                            "action": "track_sport",
                            "payload": {"sport": "cricket"},
                        },
                    )
                )
                self.assertTrue(sp_res.succeeded)
                self.assertEqual(
                    sp_res.data["data"]["status"], DataFreshness.UNAVAILABLE.value
                )

                bm = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "web_media",
                            "action": "bookmark_video",
                            "payload": {
                                "title": "Electrostatics Revision",
                                "url": "https://example.org/electrostatics",
                            },
                        },
                    )
                )
                self.assertTrue(bm.succeeded)
                wm_snap = await app.gateway.workspaces.get_snapshot("web_media")
                self.assertFalse(wm_snap.data["music_controls_enabled"])
                self.assertEqual(len(wm_snap.data["bookmarks"]), 1)

                music = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "web_media",
                            "action": "video_query",
                            "payload": {"query": "play music playlist", "media_type": "music"},
                        },
                    )
                )
                self.assertFalse(music.succeeded)
                self.assertEqual(music.error, "music_controls_disabled")
            finally:
                await app.shutdown()

    async def test_life_workspaces_calendar_airlock_comms_and_settings_cold_restart(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            app = self._build_app(base)
            await app.boot()
            try:
                ev = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "comms_calendar",
                            "action": "add_event",
                            "payload": {
                                "title": "Physics Doubt Session",
                                "starts_at": "2026-12-31T16:00:00+05:30",
                            },
                        },
                    )
                )
                self.assertTrue(ev.succeeded)

                rem = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "comms_calendar",
                            "action": "add_reminder",
                            "payload": {"message": "Revise ICSE Chemistry chapter 6"},
                        },
                    )
                )
                self.assertTrue(rem.succeeded)

                cal_snap = await app.gateway.workspaces.get_snapshot("comms_calendar")
                self.assertEqual(len(cal_snap.data["events"]), 1)
                self.assertEqual(len(cal_snap.data["reminders"]), 1)
                self.assertEqual(len(cal_snap.data["routines"]), 3)

                send = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "comms_calendar",
                            "action": "send_message",
                            "payload": {
                                "recipient": "team@example.org",
                                "subject": "Status",
                                "body": "Joining the sync in 2 minutes.",
                            },
                        },
                    )
                )
                self.assertTrue(send.succeeded)
                self.assertTrue(send.data["requires_approval"])
                frame = await app.telemetry_snapshot()
                self.assertEqual(frame.pending_approvals_count, 1)
                self.assertEqual(
                    frame.pending_approvals[0]["category"], ApprovalCategory.SEND_MESSAGE.value
                )

                await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "settings",
                            "action": "update_theme",
                            "payload": {"accent_hex": "#FFB300"},
                        },
                    )
                )
                await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "settings",
                            "action": "update_accessibility",
                            "payload": {"reduced_motion": True, "high_contrast": True},
                        },
                    )
                )
                await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "settings",
                            "action": "update_conversation_mode",
                            "payload": {"mode": ConversationMode.PROACTIVE.value},
                        },
                    )
                )
                await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "settings",
                            "action": "update_ambient",
                            "payload": {"enabled": True, "window_seconds": 30},
                        },
                    )
                )
                v_res = await app.gateway.handle_command(
                    DeckClientCommand(
                        command_type=DeckCommandType.WORKSPACE_ACTION,
                        payload={
                            "slug": "settings",
                            "action": "update_voice_settings",
                            "payload": {"speaking_rate": 1.15, "volume_pct": 65},
                        },
                    )
                )
                self.assertTrue(v_res.succeeded, v_res.error)
                self.assertEqual(app.gateway.visual_state.accent_hex, "#FFB300")
                self.assertTrue(app.gateway.visual_state.reduced_motion)
                self.assertEqual(app.ambient_buffer.window_seconds, 30)
            finally:
                await app.shutdown()

            app2 = self._build_app(base)
            await app2.boot()
            try:
                set_snap = await app2.gateway.workspaces.get_snapshot("settings")
                self.assertEqual(set_snap.data["theme"]["accent_hex"], "#FFB300")
                self.assertTrue(set_snap.data["accessibility"]["reduced_motion"])
                self.assertTrue(set_snap.data["accessibility"]["high_contrast"])
                self.assertEqual(set_snap.data["voice"]["speaking_rate"], 1.15)
                self.assertEqual(set_snap.data["voice"]["volume_pct"], 65)
                self.assertEqual(set_snap.data["ambient_window_seconds"], 30)
                self.assertTrue(app2.gateway.visual_state.reduced_motion)
            finally:
                await app2.shutdown()


if __name__ == "__main__":
    unittest.main()
