from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from jarvis_contracts import (
    ConversationMode,
    ConversationalToneState,
    ModelRoutingProfile,
    NotificationPriority,
    PersonalityProfile,
)

from backend.bus import EventBus, StreamChannel, register_bus_services
from backend.kernel import HealthStatus, JarvisKernel, LayerDependencyValidator
from backend.orchestrator import (
    BaseModelProvider,
    ConversationCoreServices,
    ModelRequest,
    ModelSpec,
    PersonalityServices,
    PhraseLibrary,
    ProviderCompletion,
    ProviderLocality,
    RouterConfig,
    register_conversation_services,
    register_model_router_service,
    register_personality_services,
)
from backend.security import register_security_services
from backend.storage import (
    CredentialVault,
    DatabaseManager,
    LocalVectorStore,
    register_storage_services,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_MASTER_KEY = "jarvis_phase2_personality_master_key_32!"


class _ClockStub:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _CapturingLocalProvider(BaseModelProvider):
    provider_name = "ollama"
    locality = ProviderLocality.LOCAL

    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def is_available(self) -> bool:
        return True

    async def generate(self, spec: ModelSpec, request: ModelRequest) -> ProviderCompletion:
        self.requests.append(request)
        return ProviderCompletion(
            content="Very good, sir. Proceeding immediately.",
            prompt_tokens=80,
            completion_tokens=10,
            raw_model_name=spec.model_name,
        )


class TestDrop23PersonalityPhrasesAndTonePulse(unittest.IsolatedAsyncioTestCase):
    async def _boot_full_phase2_stack(
        self, base_dir: Path, *, clock: _ClockStub | None = None
    ) -> tuple[
        JarvisKernel,
        EventBus,
        PersonalityServices,
        ConversationCoreServices,
        _CapturingLocalProvider,
    ]:
        cfg = RouterConfig()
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
            kernel, storage, bus, approval_signing_secret="phase2-drop23-secret"
        )
        router = register_model_router_service(
            kernel, storage, bus, sec, config=cfg, register_default_adapters=False
        )
        provider = _CapturingLocalProvider()
        router.register_provider(provider)
        for spec in cfg.build_default_catalog():
            router.register_model(spec)

        phrase_lib = PhraseLibrary(clock=clock or _ClockStub())
        personality_svcs = register_personality_services(
            kernel, storage, bus, phrases=phrase_lib
        )
        conv_svcs = register_conversation_services(
            kernel, storage, bus, sec, router, personality_services=personality_svcs
        )

        boot = await kernel.boot()
        self.assertTrue(boot.succeeded, boot.error)
        snap = await kernel.health_snapshot()
        self.assertEqual(snap.overall_status, HealthStatus.HEALTHY)
        return kernel, bus, personality_svcs, conv_svcs, provider

    def test_layer3_passes_7_layer_validator_and_zero_franchise_music_guard(self) -> None:
        report = LayerDependencyValidator(REPO_ROOT).validate()
        self.assertTrue(report.passed, f"Architecture violations: {report.violations}")

        forbidden = ("iron man", "stark", "avengers", "ultron", "repulsor", "spotify")
        for py_file in (REPO_ROOT / "backend" / "orchestrator").rglob("*.py"):
            text = py_file.read_text(encoding="utf-8").lower()
            for term in forbidden:
                self.assertNotIn(term, text, f"Forbidden term '{term}' in {py_file.name}")

    async def test_52_phrase_library_cooldowns_modes_and_personalisation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clock = _ClockStub()
            kernel, bus, p_svcs, _, _ = await self._boot_full_phase2_stack(
                Path(tmp), clock=clock
            )
            try:
                entries = p_svcs.phrases.list_entries()
                self.assertGreaterEqual(len(entries), 50)
                self.assertEqual(len({e.phrase_id for e in entries}), len(entries))

                res1 = await p_svcs.personality.evaluate_proactive_callout(
                    trigger_event="feed.market_threshold",
                    context={"asset": "BTC/USDT", "change_pct": "+3.4%"},
                )
                self.assertTrue(res1.delivered)
                self.assertIn("BTC/USDT", res1.spoken_text or "")
                self.assertIn("voice", res1.channels)

                voice_events = await bus.read_stream(StreamChannel.VOICE_EVENTS)
                self.assertTrue(
                    any(e.event_type == "voice.proactive_callout" for e in voice_events)
                )

                res_repeat = await p_svcs.personality.evaluate_proactive_callout(
                    trigger_event="feed.market_threshold",
                    context={"asset": "BTC/USDT", "change_pct": "+3.5%"},
                )
                self.assertFalse(res_repeat.delivered)
                self.assertIn("Cooldown", res_repeat.reason or "")

                clock.advance(200.0)
                res_after = await p_svcs.personality.evaluate_proactive_callout(
                    trigger_event="feed.market_threshold",
                    context={"asset": "NIFTY 50", "change_pct": "-1.8%"},
                )
                self.assertTrue(res_after.delivered)

                res_missing = await p_svcs.personality.evaluate_proactive_callout(
                    trigger_event="feed.sports_update",
                    context={},
                )
                self.assertFalse(res_missing.delivered)
                self.assertIn("Missing required context", res_missing.reason or "")

                await p_svcs.personality.set_conversation_mode(ConversationMode.QUIET)
                quiet_sports = await p_svcs.personality.evaluate_proactive_callout(
                    trigger_event="feed.sports_update",
                    context={"summary": "Portugal 1-0 Spain"},
                )
                self.assertFalse(quiet_sports.delivered)

                quiet_critical = await p_svcs.personality.evaluate_proactive_callout(
                    trigger_event="diagnostics.battery_low",
                )
                self.assertTrue(quiet_critical.delivered)
                self.assertEqual(quiet_critical.priority, NotificationPriority.CRITICAL)

                p_svcs.phrases.set_custom_template(
                    "phrase_01_home_arrival", "Welcome back to the desk, sir."
                )
                await p_svcs.personality.set_conversation_mode(ConversationMode.COMPANION_TALK_FIRST)
                custom_res = await p_svcs.personality.evaluate_proactive_callout(
                    trigger_event="session.home_arrival"
                )
                self.assertEqual(custom_res.spoken_text, "Welcome back to the desk, sir.")

                p_svcs.phrases.mute_phrase("phrase_07_diagnostics")
                muted_res = await p_svcs.personality.evaluate_proactive_callout(
                    trigger_event="diagnostics.sweep_started"
                )
                self.assertFalse(muted_res.delivered)
            finally:
                await kernel.shutdown()

    async def test_personality_evolution_sliders_and_cold_restart_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)

            k1, _, p1, _, _ = await self._boot_full_phase2_stack(base)
            early = await p1.personality.set_profile(PersonalityProfile.EARLY)
            self.assertEqual(early.profile, PersonalityProfile.EARLY)
            self.assertGreaterEqual(early.formality, 0.85)

            evolved = await p1.personality.evolve_gradually(
                toward=PersonalityProfile.MATURE, step_fraction=0.5
            )
            self.assertLess(evolved.formality, early.formality)
            self.assertGreater(evolved.conversational_warmth, early.conversational_warmth)

            reverted = await p1.personality.set_profile(PersonalityProfile.EARLY)
            self.assertEqual(reverted.formality, early.formality)

            await p1.personality.update_parameters(technical_detail=0.95)
            await p1.personality.set_conversation_mode(ConversationMode.PROACTIVE)
            await k1.shutdown()

            k2, _, p2, _, _ = await self._boot_full_phase2_stack(base)
            try:
                self.assertEqual(p2.personality.parameters.profile, PersonalityProfile.EARLY)
                self.assertEqual(p2.personality.parameters.technical_detail, 0.95)
                self.assertEqual(p2.personality.conversation_mode, ConversationMode.PROACTIVE)
            finally:
                await k2.shutdown()

    async def test_opt_in_tone_pulse_and_conversation_engine_prompt_adaptation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, p_svcs, conv_svcs, provider = await self._boot_full_phase2_stack(
                Path(tmp)
            )
            try:
                conv = await conv_svcs.conversation.start_conversation(title="Debugging Session")

                turn1 = await conv_svcs.conversation.process_turn(
                    conversation_id=conv.conversation_id,
                    user_text="This build is broken and NOT WORKING AGAIN!!",
                    profile=ModelRoutingProfile.FAST,
                    continuous_work_minutes=130,
                    local_hour=23,
                )
                self.assertIsNotNone(turn1.tone_pulse)
                assert turn1.tone_pulse is not None
                self.assertTrue(turn1.tone_pulse.opt_in_enabled)
                self.assertEqual(
                    turn1.tone_pulse.detected_tone,
                    ConversationalToneState.FRUSTRATED_STRESSED,
                )
                self.assertTrue(turn1.tone_pulse.suggest_break)
                self.assertTrue(turn1.tone_pulse.is_late_night_session)
                self.assertIn("non-medical", turn1.tone_pulse.disclaimer.lower())

                sent_sys = provider.requests[0].messages[0].content
                self.assertIn("ZERO banter", sent_sys)
                self.assertIn("humour=0.00", sent_sys)
                self.assertIn("130 min", sent_sys)

                await p_svcs.tone_analyser.set_opt_in(False)
                self.assertEqual(len(p_svcs.tone_analyser.list_history()), 0)

                turn2 = await conv_svcs.conversation.process_turn(
                    conversation_id=conv.conversation_id,
                    user_text="This is STILL BROKEN!!",
                    profile=ModelRoutingProfile.FAST,
                    continuous_work_minutes=30,
                    local_hour=14,
                )
                assert turn2.tone_pulse is not None
                self.assertFalse(turn2.tone_pulse.opt_in_enabled)
                self.assertEqual(
                    turn2.tone_pulse.detected_tone,
                    ConversationalToneState.FORMAL_NEUTRAL,
                )
                self.assertEqual(len(p_svcs.tone_analyser.list_history()), 0)
            finally:
                await kernel.shutdown()


if __name__ == "__main__":
    unittest.main()
