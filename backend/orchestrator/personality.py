from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from jarvis_contracts import (
    ConversationMode,
    ConversationalToneState,
    NotificationPriority,
    PersonalityParameters,
    PersonalityProfile,
    WellbeingTonePulse,
)

from backend.bus import BusEvent, EventBus, StreamChannel
from backend.storage import SettingsRepository

from .phrases import PhraseDeliveryDecision, PhraseLibrary

PERSONALITY_SETTINGS_KEY = "personality.parameters"
CONVERSATION_MODE_SETTINGS_KEY = "personality.conversation_mode"

EARLY_PROFILE_BASELINE = PersonalityParameters(
    profile=PersonalityProfile.EARLY,
    formality=0.90,
    humour_frequency=0.10,
    response_length=0.35,
    assertiveness=0.55,
    conversational_warmth=0.25,
    technical_detail=0.80,
    proactive_frequency=0.55,
)

MATURE_PROFILE_BASELINE = PersonalityParameters(
    profile=PersonalityProfile.MATURE,
    formality=0.60,
    humour_frequency=0.45,
    response_length=0.42,
    assertiveness=0.65,
    conversational_warmth=0.70,
    technical_detail=0.78,
    proactive_frequency=0.88,
)


def _clamp01(value: float) -> float:
    return round(max(0.0, min(1.0, value)), 3)


@dataclass(frozen=True)
class ProactiveCalloutResult:
    delivered: bool
    mode: ConversationMode
    spoken_text: str | None
    channels: tuple[str, ...]
    priority: NotificationPriority
    reason: str | None = None


class PersonalityEngine:
    """Instruction-driven British-English personality & Companion (Talk-First) engine."""

    def __init__(
        self,
        settings: SettingsRepository,
        bus: EventBus,
        phrases: PhraseLibrary | None = None,
        *,
        initial_mode: ConversationMode = ConversationMode.COMPANION_TALK_FIRST,
    ) -> None:
        self._settings = settings
        self._bus = bus
        self.phrases = phrases or PhraseLibrary()
        self._params = MATURE_PROFILE_BASELINE.model_copy(deep=True)
        self._mode = initial_mode
        self._started = False

    @property
    def parameters(self) -> PersonalityParameters:
        return self._params

    @property
    def conversation_mode(self) -> ConversationMode:
        return self._mode

    async def start(self) -> None:
        saved_params = await self._settings.get_setting(PERSONALITY_SETTINGS_KEY)
        if saved_params is not None:
            self._params = PersonalityParameters.model_validate(saved_params)

        saved_mode = await self._settings.get_setting(CONVERSATION_MODE_SETTINGS_KEY)
        if saved_mode is not None:
            self._mode = ConversationMode(str(saved_mode))
        self._started = True

    async def stop(self) -> None:
        self._started = False

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "PersonalityEngine is stopped."
        return (
            True,
            f"PersonalityEngine active (profile={self._params.profile.value}, mode={self._mode.value}).",
        )

    async def set_profile(self, profile: PersonalityProfile) -> PersonalityParameters:
        baseline = (
            EARLY_PROFILE_BASELINE
            if profile == PersonalityProfile.EARLY
            else MATURE_PROFILE_BASELINE
        )
        self._params = baseline.model_copy(deep=True)
        await self._persist_parameters()
        return self._params

    async def update_parameters(self, **updates: Any) -> PersonalityParameters:
        merged = self._params.model_dump()
        merged.update(updates)
        self._params = PersonalityParameters.model_validate(merged)
        await self._persist_parameters()
        return self._params

    async def evolve_gradually(
        self,
        *,
        toward: PersonalityProfile = PersonalityProfile.MATURE,
        step_fraction: float = 0.25,
    ) -> PersonalityParameters:
        frac = max(0.05, min(1.0, step_fraction))
        target = (
            EARLY_PROFILE_BASELINE
            if toward == PersonalityProfile.EARLY
            else MATURE_PROFILE_BASELINE
        )
        cur = self._params

        def lerp(a: float, b: float) -> float:
            return _clamp01(a + (b - a) * frac)

        next_profile = toward if frac >= 0.95 else cur.profile
        if toward == PersonalityProfile.MATURE and lerp(cur.conversational_warmth, target.conversational_warmth) >= 0.55:
            next_profile = PersonalityProfile.MATURE
        elif toward == PersonalityProfile.EARLY and lerp(cur.formality, target.formality) >= 0.80:
            next_profile = PersonalityProfile.EARLY

        self._params = PersonalityParameters(
            profile=next_profile,
            formality=lerp(cur.formality, target.formality),
            humour_frequency=lerp(cur.humour_frequency, target.humour_frequency),
            response_length=lerp(cur.response_length, target.response_length),
            assertiveness=lerp(cur.assertiveness, target.assertiveness),
            conversational_warmth=lerp(cur.conversational_warmth, target.conversational_warmth),
            technical_detail=lerp(cur.technical_detail, target.technical_detail),
            proactive_frequency=lerp(cur.proactive_frequency, target.proactive_frequency),
        )
        await self._persist_parameters()
        return self._params

    async def set_conversation_mode(self, mode: ConversationMode) -> ConversationMode:
        self._mode = mode
        await self._settings.set_setting(CONVERSATION_MODE_SETTINGS_KEY, mode.value)
        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.VOICE_EVENTS,
                    event_type="voice.mode_changed",
                    producer="orchestrator.personality",
                    payload={"mode": mode.value},
                )
            )
        return self._mode

    async def _persist_parameters(self) -> None:
        await self._settings.set_setting(
            PERSONALITY_SETTINGS_KEY, self._params.model_dump(mode="json")
        )

    def build_system_prompt(self, *, tone_pulse: WellbeingTonePulse | None = None) -> str:
        p = self._params
        eff_humour = p.humour_frequency
        eff_length = p.response_length
        tone_directive = "Maintain a calm, composed, articulate British-English demeanour."

        if tone_pulse is not None and tone_pulse.opt_in_enabled:
            if tone_pulse.detected_tone == ConversationalToneState.FRUSTRATED_STRESSED:
                eff_humour = 0.0
                eff_length = min(eff_length, 0.25)
                tone_directive = (
                    "User signals indicate frustration or high pressure: respond with calm, "
                    "brief, solution-first precision and ZERO banter or humour."
                )
            elif tone_pulse.detected_tone == ConversationalToneState.RUSHED_TERSE:
                eff_humour = min(eff_humour, 0.1)
                eff_length = min(eff_length, 0.25)
                tone_directive = (
                    "User signals indicate urgency: deliver the answer or action first in minimal words."
                )
            elif tone_pulse.detected_tone == ConversationalToneState.FATIGUED_LATE_HOURS:
                eff_humour = min(eff_humour, 0.15)
                eff_length = min(eff_length, 0.35)
                tone_directive = (
                    "Late-night extended session detected: keep pacing calm, clear, and concise."
                )
            if tone_pulse.suggest_break:
                tone_directive += (
                    f" Note: continuous session is {tone_pulse.continuous_work_minutes} min; "
                    "gently offer a brief break suggestion once without nagging."
                )

        profile_desc = (
            "EARLY PROFILE: Highly formal, precise, matter-of-fact, minimal familiarity."
            if p.profile == PersonalityProfile.EARLY
            else "MATURE PROFILE: Warm, articulate, subtly witty when appropriate, deeply preference-aware."
        )
        mode_desc = {
            ConversationMode.COMPANION_TALK_FIRST: (
                "COMPANION (TALK-FIRST) MODE: Actively volunteer relevant insights, anomalies, "
                "and next steps without waiting to be asked; yield immediately on interruption."
            ),
            ConversationMode.PROACTIVE: (
                "PROACTIVE MODE: Share meaningful briefings and important updates cleanly."
            ),
            ConversationMode.QUIET: (
                "QUIET MODE: Stay strictly concise and avoid unsolicited commentary."
            ),
        }[self._mode]

        return (
            "IDENTITY: You are J.A.R.V.I.S. (Just A Rather Very Intelligent System), an original "
            "British-English intelligent computing environment. Never imitate copyrighted dialogue.\n"
            f"PROFILE: {profile_desc}\n"
            f"MODE: {mode_desc}\n"
            f"TONE ADAPTATION: {tone_directive}\n"
            "BEHAVIOURAL PARAMETERS (0.0-1.0): "
            f"formality={p.formality:.2f}, humour={eff_humour:.2f}, length={eff_length:.2f}, "
            f"assertiveness={p.assertiveness:.2f}, warmth={p.conversational_warmth:.2f}, "
            f"technical_detail={p.technical_detail:.2f}, proactive={p.proactive_frequency:.2f}."
        )

    async def evaluate_proactive_callout(
        self,
        *,
        trigger_event: str,
        context: dict[str, Any] | None = None,
    ) -> ProactiveCalloutResult:
        decision: PhraseDeliveryDecision = self.phrases.evaluate_trigger(
            trigger_event,
            mode=self._mode,
            personality=self._params,
            context=context,
        )
        if not decision.should_deliver:
            return ProactiveCalloutResult(
                delivered=False,
                mode=self._mode,
                spoken_text=None,
                channels=decision.channels,
                priority=decision.priority,
                reason=decision.suppressed_reason,
            )

        if self._bus.is_running and "voice" in decision.channels and decision.rendered_text:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.VOICE_EVENTS,
                    event_type="voice.proactive_callout",
                    producer="orchestrator.personality",
                    payload={
                        "phrase_id": decision.phrase_id,
                        "trigger_event": trigger_event,
                        "priority": decision.priority.value,
                        "text": decision.rendered_text,
                        "mode": self._mode.value,
                    },
                )
            )

        return ProactiveCalloutResult(
            delivered=True,
            mode=self._mode,
            spoken_text=decision.rendered_text,
            channels=decision.channels,
            priority=decision.priority,
        )
