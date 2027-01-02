from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from jarvis_contracts import VoiceProvider

from backend.integrations import (
    LiveConnectorsConfig,
    StubHTTPTransport,
    compute_next_interval_seconds,
)
from backend.interface import JarvisAppConfig, JarvisApplication
from backend.kernel import HealthStatus, LayerDependencyValidator
from backend.orchestrator.social_awareness import SocialSituation, SpeakerRole
from backend.voice import BaseSTTProvider, TranscriptChunk, VoiceRuntimeConfig

REPO_ROOT = Path(__file__).resolve().parents[2]

SAMPLE_OPEN_METEO = json.dumps(
    {
        "current": {
            "temperature_2m": 28.0,
            "apparent_temperature": 28.6,
            "relative_humidity_2m": 50,
            "wind_speed_10m": 9.5,
            "weather_code": 1,
        }
    }
)
SAMPLE_OPEN_METEO_AQI = json.dumps({"current": {"us_aqi": 64, "pm2_5": 18.0, "pm10": 40.0}})
SAMPLE_BINANCE_BTC = json.dumps(
    {"symbol": "BTCUSDT", "lastPrice": "99100.00", "priceChangePercent": "1.20"}
)
SAMPLE_BINANCE_ETH = json.dumps(
    {"symbol": "ETHUSDT", "lastPrice": "3450.00", "priceChangePercent": "0.55"}
)
SAMPLE_RSS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Verified Feed</title>
  <item><title>Global research grid reaches new throughput milestone</title></item>
</channel></rss>"""
SAMPLE_JOLPICA_F1 = json.dumps(
    {"MRData": {"RaceTable": {"Races": [{"raceName": "Season Opener GP", "date": "2027-03-07"}]}}}
)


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


class TestDrop82SchedulerAndSocialWiring(unittest.IsolatedAsyncioTestCase):
    def _make_transport(self) -> StubHTTPTransport:
        return StubHTTPTransport(
            {
                "https://api.open-meteo.com/v1/forecast": SAMPLE_OPEN_METEO,
                "https://air-quality-api.open-meteo.com/v1/air-quality": SAMPLE_OPEN_METEO_AQI,
                "https://api.binance.com/api/v3/ticker/24hr?symbol=BTCUSDT": SAMPLE_BINANCE_BTC,
                "https://api.binance.com/api/v3/ticker/24hr?symbol=ETHUSDT": SAMPLE_BINANCE_ETH,
                "https://feeds.bbci.co.uk/news/world/rss.xml": SAMPLE_RSS_XML,
                "https://api.jolpi.ca/ergast/f1/current/next.json": SAMPLE_JOLPICA_F1,
            }
        )

    def _build_app(self, base: Path, transport: StubHTTPTransport) -> JarvisApplication:
        cfg = JarvisAppConfig(
            host="127.0.0.1",
            port=8000,
            repo_root=REPO_ROOT,
            data_dir=base / "data",
            master_key="jarvis_drop82_master_key_32bytes_ok!",
            ipc_secret="jarvis_drop82_ipc_secret_32bytes_ok!",
            approval_signing_secret="jarvis_drop82_jwt_secret_32bytes_ok!",
            dry_run_computer=True,
            voice_config=VoiceRuntimeConfig(
                primary_provider=VoiceProvider.PIPER_LOCAL,
                fallback_provider=VoiceProvider.PIPER_LOCAL,
                piper_voice_model="en_GB-alan-medium",
            ),
            connectors_config=LiveConnectorsConfig(
                city_name="Hyderabad",
                auto_schedule_enabled=True,
            ),
        )
        return JarvisApplication.build(
            cfg,
            allowed_roots=[base / "Documents"],
            stt_provider=_StubSTT(),
            http_transport=transport,
            register_default_tts_providers=False,
        )

    def test_jitter_and_idle_backoff_math(self) -> None:
        active_low = compute_next_interval_seconds(
            60.0, has_active_clients=True, jitter_fraction=0.10, rng=lambda a, _b: a
        )
        active_high = compute_next_interval_seconds(
            60.0, has_active_clients=True, jitter_fraction=0.10, rng=lambda _a, b: b
        )
        self.assertAlmostEqual(active_low, 54.0, places=2)
        self.assertAlmostEqual(active_high, 66.0, places=2)

        idle_mid = compute_next_interval_seconds(
            60.0,
            has_active_clients=False,
            jitter_fraction=0.10,
            idle_backoff_multiplier=3.0,
            rng=lambda _a, _b: 0.0,
        )
        self.assertAlmostEqual(idle_mid, 180.0, places=2)

    def test_all_7_layers_ast_and_oration_yaml_clean_identity(self) -> None:
        report = LayerDependencyValidator(REPO_ROOT).validate()
        self.assertTrue(report.passed, f"Architecture violations: {report.violations}")

        yaml_path = REPO_ROOT / "config" / "oration_profile.yaml"
        self.assertTrue(yaml_path.is_file(), "config/oration_profile.yaml missing")
        text = yaml_path.read_text(encoding="utf-8").lower()
        for forbidden in ("iron man", "stark", "avengers", "ultron", "spotify"):
            self.assertNotIn(forbidden, text)

        orb_txt = (REPO_ROOT / "frontend" / "src" / "components" / "OrbitalTelemetryCards.tsx").read_text(
            encoding="utf-8"
        )
        self.assertIn("Refresh Feeds", orb_txt)
        world_txt = (REPO_ROOT / "frontend" / "src" / "components" / "workspaces" / "WorldWorkspaces.tsx").read_text(
            encoding="utf-8"
        )
        self.assertIn("Refresh Feeds", world_txt)

    async def test_scheduler_lockdown_pause_resume_and_default_social_wiring(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            transport = self._make_transport()
            app = self._build_app(Path(tmp), transport)
            await app.boot()
            try:
                health = await app.kernel.health_snapshot()
                self.assertEqual(health.overall_status, HealthStatus.HEALTHY)
                self.assertTrue(app.live_feeds.is_scheduler_running)

                # Default social bridge is wired & loaded config/oration_profile.yaml
                self.assertIsNotNone(app.social_bridge)
                self.assertEqual(app.social_bridge.engine.composer.style.name, "composed_british_default")
                self.assertIs(app.circumstance_engine.social_engine, app.social_bridge.engine)

                # Guest turn reflects immediately inside telemetry frame situational state
                app.social_bridge.engine.process_turn(
                    speaker_id="guest_1",
                    speaker_role=SpeakerRole.GUEST,
                    text="Checking the live telemetry globe.",
                    addressed_to_assistant=False,
                )
                frame = await app.telemetry_snapshot()
                self.assertTrue(frame.situational.guest_present)
                self.assertEqual(frame.situational.posture.value, "collaborating_in_room")

                # Due polls fire when woken
                app.live_feeds.wake_scheduler()
                polled = await app.live_feeds.run_due_polls_once()
                self.assertEqual(len(polled), 4)
                hits_before = len(transport.requested_urls)

                # Lockdown pauses scheduled polls (0 outbound calls) and wipes RAM social turns
                await app.security.lockdown.activate(actor="local_owner", reason="Drop 8.2 drill")
                app.social_bridge.on_lockdown_changed(True)
                self.assertEqual(len(app.social_bridge.engine.memory.recent_turns()), 0)
                app.live_feeds.wake_scheduler()
                paused_poll = await app.live_feeds.run_due_polls_once()
                self.assertEqual(paused_poll, {})
                self.assertEqual(len(transport.requested_urls), hits_before)

                # Confirm anti-stall profile remains active cleanly
                ack = app.social_bridge.engine.composer.compose_fast_ack(
                    SocialSituation.GUEST_SENSITIVE_PROBE
                )
                self.assertTrue(bool(ack))
            finally:
                await app.shutdown()
            self.assertFalse(app.live_feeds.is_scheduler_running)


if __name__ == "__main__":
    unittest.main()
