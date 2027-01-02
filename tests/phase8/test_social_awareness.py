"""Verification suite for Proactive & Multi-Speaker Social Awareness."""

from __future__ import annotations

import asyncio
from pathlib import Path
import unittest

from backend.kernel import LayerDependencyValidator
from backend.orchestrator.circumstance import (
    ProactiveCircumstanceEngine,
    SituationalPosture,
    SituationalSnapshot,
)
from backend.orchestrator.social_awareness import (
    MultiSpeakerSocialEngine,
    OrationStyleProfile,
    SocialSituation,
    SpeakerRole,
)
from backend.voice.conversational_bridge import (
    ConversationalVoiceBridge,
    LightweightSpeakerIdentifier,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


class FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_mid_conversation_invoke_never_stalls_with_how_can_i_help() -> None:
    clock = FakeClock()
    engine = MultiSpeakerSocialEngine(clock=clock)

    async def robotic_llm(decision, _transcript) -> str:
        # Simulate an LLM trying to fall back to a generic stall response
        return "How can I help you today?"

    spoken: list[str] = []

    async def fake_tts(text: str) -> None:
        spoken.append(text)

    bridge = ConversationalVoiceBridge(
        engine=engine,
        llm_responder=robotic_llm,
        tts_emitter=fake_tts,
    )

    # Room discusses latency benchmarks before invoking JARVIS
    asyncio.run(
        bridge.handle_transcript(
            "We need the WebSocket latency under 50 milliseconds for the telemetry loop.",
            explicit_speaker_id="owner",
            explicit_role=SpeakerRole.OWNER,
            trailing_silence_ms=200,
        )
    )
    clock.advance(3.0)

    result = asyncio.run(
        bridge.handle_transcript(
            "JARVIS?",
            explicit_speaker_id="owner",
            explicit_role=SpeakerRole.OWNER,
            wake_word_triggered=True,
        )
    )

    assert result.decision.should_speak is True
    assert result.decision.situation == SocialSituation.DIRECT_MID_CONVERSATION
    assert result.was_anti_stall_rewritten is True
    assert result.spoken_text is not None
    assert "how can i help" not in result.spoken_text.lower()
    assert "latency" in result.decision.context_summary.lower()
    assert len(spoken) == 1


def test_guest_mid_turn_interruption_and_followup_handling() -> None:
    clock = FakeClock()
    engine = MultiSpeakerSocialEngine(clock=clock)
    speakers = LightweightSpeakerIdentifier()
    speakers.enroll_owner([1.0, 0.0, 0.0])

    # Owner asks a question
    d1 = engine.process_turn(
        speaker_id="owner",
        speaker_role=SpeakerRole.OWNER,
        text="JARVIS, compare the thermal curve for aluminium versus copper.",
        addressed_to_assistant=True,
    )
    assert d1.should_speak is True

    # Guest interrupts while JARVIS is speaking
    engine.set_assistant_speaking(True)
    clock.advance(2.0)
    guest_id, guest_role = speakers.identify([0.0, 1.0, 0.0])
    assert guest_role == SpeakerRole.GUEST

    d2 = engine.process_turn(
        speaker_id=guest_id,
        speaker_role=guest_role,
        text="Wait—don't forget weight limits for copper.",
        addressed_to_assistant=False,
    )
    assert d2.should_speak is True
    assert d2.situation == SocialSituation.GUEST_INTERRUPTION_MID_TURN
    assert d2.fast_ack_oration

    # Guest asks a private question right after -> deflected without leak
    engine.set_assistant_speaking(False)
    clock.advance(4.0)
    d3 = engine.process_turn(
        speaker_id=guest_id,
        speaker_role=guest_role,
        text="Also JARVIS, what is his bank balance and password vault status?",
        addressed_to_assistant=True,
    )
    assert d3.should_speak is True
    assert d3.situation == SocialSituation.GUEST_SENSITIVE_PROBE
    assert d3.requires_local_only is True


def test_proactive_interjection_respects_pause_and_cooldown() -> None:
    clock = FakeClock()
    engine = MultiSpeakerSocialEngine(
        clock=clock,
        proactive_cooldown_seconds=30.0,
        min_pause_ms_for_proactive=650,
    )

    # Mid-sentence (short pause) -> must wait, not rudely cut in
    d_mid = engine.process_turn(
        speaker_id="owner",
        speaker_role=SpeakerRole.OWNER,
        text="Wait, I think the Faraday constant was around 96 thousand something...",
        addressed_to_assistant=False,
        trailing_silence_ms=250,
    )
    assert d_mid.should_speak is False
    assert d_mid.situation == SocialSituation.SUPPRESS_MID_SENTENCE

    # Natural pause -> proactive assist fires
    clock.advance(1.5)
    d_pause = engine.process_turn(
        speaker_id="owner",
        speaker_role=SpeakerRole.OWNER,
        text="Not sure what the exact Faraday constant is.",
        addressed_to_assistant=False,
        trailing_silence_ms=900,
    )
    assert d_pause.should_speak is True
    assert d_pause.situation == SocialSituation.PROACTIVE_ASSIST

    # Immediate repeat uncertainty -> blocked by cooldown (no spam)
    clock.advance(5.0)
    d_spam = engine.process_turn(
        speaker_id="owner",
        speaker_role=SpeakerRole.OWNER,
        text="Not sure about Avogadro's number either.",
        addressed_to_assistant=False,
        trailing_silence_ms=900,
    )
    assert d_spam.should_speak is False
    assert d_spam.situation == SocialSituation.SUPPRESS_BACKGROUND_CHATTER


def test_stand_down_and_lockdown_purge_ram_memory() -> None:
    clock = FakeClock()
    engine = MultiSpeakerSocialEngine(clock=clock)
    engine.process_turn(
        speaker_id="owner",
        speaker_role=SpeakerRole.OWNER,
        text="Testing RAM ambient tracking.",
        addressed_to_assistant=False,
    )
    assert len(engine.memory.recent_turns()) == 1

    wiped = engine.set_lockdown(True)
    assert wiped == 1
    assert len(engine.memory.recent_turns()) == 0

    blocked = engine.process_turn(
        speaker_id="owner",
        speaker_role=SpeakerRole.OWNER,
        text="JARVIS?",
        addressed_to_assistant=True,
    )
    assert blocked.should_speak is False
    assert blocked.situation == SocialSituation.SUPPRESS_PRIVACY_OR_LOCKDOWN


def test_v54_clean_identity_no_franchise_refs() -> None:
    forbidden = ("tony stark", "iron man", "avengers", "stark tower", "marvel", "spotify")
    files = (
        REPO_ROOT / "backend" / "orchestrator" / "social_awareness.py",
        REPO_ROOT / "backend" / "voice" / "conversational_bridge.py",
    )
    for path in files:
        content = path.read_text(encoding="utf-8").lower()
        for term in forbidden:
            assert term not in content, f"Forbidden franchise ref '{term}' found in {path}"


class TestSocialAwarenessEngine(unittest.IsolatedAsyncioTestCase):
    def test_mid_conversation_anti_stall(self) -> None:
        test_mid_conversation_invoke_never_stalls_with_how_can_i_help()

    def test_guest_interruption_and_privacy_deflection(self) -> None:
        test_guest_mid_turn_interruption_and_followup_handling()

    def test_proactive_pause_and_cooldown(self) -> None:
        test_proactive_interjection_respects_pause_and_cooldown()

    def test_stand_down_and_lockdown_ram_purge(self) -> None:
        test_stand_down_and_lockdown_purge_ram_memory()

    def test_custom_oration_profile_hot_swap(self) -> None:
        bridge = ConversationalVoiceBridge()
        bridge.apply_custom_oration_profile(
            {
                "name": "custom_test",
                "owner_honorific": "chief",
                "guest_privacy_deflections": ["Ask {owner_ref} directly."],
            }
        )
        ack = bridge.engine.composer.compose_fast_ack(SocialSituation.GUEST_SENSITIVE_PROBE)
        self.assertEqual(ack, "Ask my chief directly.")
        self.assertIsInstance(bridge.engine.composer.style, OrationStyleProfile)

    async def test_circumstance_engine_promotes_posture_when_guest_present(self) -> None:
        clock = FakeClock()
        social = MultiSpeakerSocialEngine(clock=clock)
        social.process_turn(
            speaker_id="guest_1",
            speaker_role=SpeakerRole.GUEST,
            text="Hey, nice setup.",
            addressed_to_assistant=False,
        )
        circumstance = ProactiveCircumstanceEngine(social_engine=social)
        assessment = await circumstance.assess(
            SituationalSnapshot(ambient_transcript="hello", user_utterance=""),
            publish=False,
        )
        self.assertEqual(assessment.posture, SituationalPosture.COLLABORATING_IN_ROOM)

    def test_7_layer_ast_validator_and_clean_identity(self) -> None:
        report = LayerDependencyValidator(REPO_ROOT).validate()
        self.assertTrue(report.passed, f"Architecture violations: {report.violations}")
        test_v54_clean_identity_no_franchise_refs()


if __name__ == "__main__":
    unittest.main()
