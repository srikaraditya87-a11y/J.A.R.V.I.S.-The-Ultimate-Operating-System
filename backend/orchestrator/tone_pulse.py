from __future__ import annotations

from collections import deque
from datetime import UTC, datetime
import re

from jarvis_contracts import ConversationalToneState, WellbeingTonePulse

from backend.bus import BusEvent, EventBus, StreamChannel
from backend.storage import SettingsRepository

TONE_PULSE_OPT_IN_KEY = "wellbeing.tone_pulse_opt_in"
NON_MEDICAL_DISCLAIMER = (
    "Non-medical local heuristic based solely on text and session-duration signals."
)

_FRUSTRATION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(broken|useless|stupid|annoying|frustrated|furious|angry|hate\s+this|wtf|damn|shut\s+up|stop\s+talking|doesn't\s+work|not\s+working\s+again)\b",
        re.IGNORECASE,
    ),
    re.compile(r"[!?]{2,}"),
)

_RUSHED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(asap|quick|quickly|hurry|fast|now|just\s+do\s+it|skip\s+details|tldr)\b", re.IGNORECASE),
)

_FORMAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(please|kindly|could\s+you|would\s+you|thank\s+you|appreciate|regards)\b", re.IGNORECASE),
)


class ToneWellbeingAnalyser:
    """Opt-in, local-only conversational tone & fatigue heuristic (Section 32).

    Strictly non-medical: never diagnoses health conditions and never secretly
    inspects camera or microphone biometrics.
    """

    def __init__(
        self,
        settings: SettingsRepository,
        bus: EventBus,
        *,
        default_opt_in: bool = True,
        break_threshold_minutes: int = 120,
        history_limit: int = 30,
    ) -> None:
        self._settings = settings
        self._bus = bus
        self._opt_in_enabled = default_opt_in
        self._break_threshold_minutes = break_threshold_minutes
        self._history: deque[WellbeingTonePulse] = deque(maxlen=history_limit)

    @property
    def opt_in_enabled(self) -> bool:
        return self._opt_in_enabled

    async def load_persisted_preference(self) -> bool:
        saved = await self._settings.get_setting(TONE_PULSE_OPT_IN_KEY)
        if isinstance(saved, bool):
            self._opt_in_enabled = saved
        return self._opt_in_enabled

    async def set_opt_in(self, enabled: bool) -> bool:
        self._opt_in_enabled = enabled
        await self._settings.set_setting(TONE_PULSE_OPT_IN_KEY, enabled)
        if not enabled:
            self._history.clear()
        return self._opt_in_enabled

    def list_history(self) -> list[WellbeingTonePulse]:
        return list(self._history)

    def clear_history(self) -> None:
        self._history.clear()

    async def analyse(
        self,
        user_text: str,
        *,
        continuous_work_minutes: int = 0,
        local_hour: int | None = None,
    ) -> WellbeingTonePulse:
        hour = local_hour if local_hour is not None else datetime.now().hour
        is_late_night = hour >= 22 or hour < 5
        suggest_break = continuous_work_minutes >= self._break_threshold_minutes

        if not self._opt_in_enabled:
            return WellbeingTonePulse(
                opt_in_enabled=False,
                detected_tone=ConversationalToneState.FORMAL_NEUTRAL,
                continuous_work_minutes=continuous_work_minutes,
                is_late_night_session=is_late_night,
                recommended_assistant_style="standard_configured",
                suggest_break=suggest_break,
                disclaimer=NON_MEDICAL_DISCLAIMER,
                recorded_at=datetime.now(UTC),
            )

        tone, style = self._classify_text_and_session(
            user_text=user_text,
            continuous_work_minutes=continuous_work_minutes,
            is_late_night=is_late_night,
        )

        pulse = WellbeingTonePulse(
            opt_in_enabled=True,
            detected_tone=tone,
            continuous_work_minutes=continuous_work_minutes,
            is_late_night_session=is_late_night,
            recommended_assistant_style=style,
            suggest_break=suggest_break,
            disclaimer=NON_MEDICAL_DISCLAIMER,
            recorded_at=datetime.now(UTC),
        )
        self._history.append(pulse)

        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.TELEMETRY_60HZ,
                    event_type="wellbeing.tone_pulse",
                    producer="orchestrator.tone_pulse",
                    payload={
                        "detected_tone": pulse.detected_tone.value,
                        "continuous_work_minutes": pulse.continuous_work_minutes,
                        "is_late_night_session": pulse.is_late_night_session,
                        "suggest_break": pulse.suggest_break,
                        "recommended_assistant_style": pulse.recommended_assistant_style,
                    },
                )
            )
        return pulse

    def _classify_text_and_session(
        self,
        *,
        user_text: str,
        continuous_work_minutes: int,
        is_late_night: bool,
    ) -> tuple[ConversationalToneState, str]:
        stripped = user_text.strip()
        words = stripped.split()
        alpha_chars = [ch for ch in stripped if ch.isalpha()]
        upper_ratio = (
            sum(1 for ch in alpha_chars if ch.isupper()) / len(alpha_chars)
            if len(alpha_chars) >= 8
            else 0.0
        )

        frustration_hits = sum(1 for pat in _FRUSTRATION_PATTERNS if pat.search(stripped))
        if frustration_hits > 0 or upper_ratio >= 0.65:
            return (
                ConversationalToneState.FRUSTRATED_STRESSED,
                "calm_concise_zero_banter",
            )

        rushed_hits = sum(1 for pat in _RUSHED_PATTERNS if pat.search(stripped))
        if rushed_hits > 0 or (0 < len(words) <= 3 and stripped.endswith("!")):
            return (
                ConversationalToneState.RUSHED_TERSE,
                "brief_action_first",
            )

        if is_late_night and continuous_work_minutes >= 90:
            return (
                ConversationalToneState.FATIGUED_LATE_HOURS,
                "gentle_pacing_concise",
            )

        formal_hits = sum(1 for pat in _FORMAL_PATTERNS if pat.search(stripped))
        if formal_hits > 0:
            return (
                ConversationalToneState.FORMAL_NEUTRAL,
                "composed_formal",
            )

        return (
            ConversationalToneState.CALM_FOCUSED,
            "composed_british_peer",
        )
