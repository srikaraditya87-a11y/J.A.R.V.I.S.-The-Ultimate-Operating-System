from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import time
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from jarvis_contracts import (
    ConversationMode,
    NotificationPriority,
    PersonalityParameters,
    PersonalityProfile,
)


class PhraseEntry(BaseModel):
    """Structured definition for every situational phrase (Section 4)."""

    model_config = ConfigDict(frozen=True)

    phrase_id: str
    situation: str
    trigger_event: str
    template: str
    priority: NotificationPriority = NotificationPriority.INFORMATIONAL
    required_context_keys: tuple[str, ...] = ()
    delivery_style: str = "composed"
    channels: tuple[str, ...] = ("voice", "text")
    cooldown_seconds: int = Field(default=60, ge=0)
    allow_personalisation: bool = True


@dataclass(frozen=True)
class PhraseDeliveryDecision:
    phrase_id: str
    should_deliver: bool
    rendered_text: str | None
    channels: tuple[str, ...]
    priority: NotificationPriority
    suppressed_reason: str | None = None


DEFAULT_PHRASE_ENTRIES: tuple[PhraseEntry, ...] = (
    PhraseEntry(phrase_id="phrase_01_home_arrival", situation="Home arrival", trigger_event="session.home_arrival", template="Welcome back, sir. Your environment is ready.", priority=NotificationPriority.IMPORTANT, delivery_style="warm_ceremonial", cooldown_seconds=300),
    PhraseEntry(phrase_id="phrase_02_system_activation", situation="System activation", trigger_event="kernel.online", template="Good evening. Intelligence systems are coming online.", priority=NotificationPriority.IMPORTANT, delivery_style="composed", cooldown_seconds=120),
    PhraseEntry(phrase_id="phrase_03_morning_greeting", situation="Morning greeting", trigger_event="routine.morning_greeting", template="Good morning, sir. The day is ready when you are.", priority=NotificationPriority.IMPORTANT, delivery_style="warm", cooldown_seconds=43200),
    PhraseEntry(phrase_id="phrase_04_evening_greeting", situation="Evening greeting", trigger_event="routine.evening_greeting", template="Good evening. Shall we review the day's developments?", priority=NotificationPriority.INFORMATIONAL, delivery_style="warm", cooldown_seconds=43200),
    PhraseEntry(phrase_id="phrase_05_workshop_activation", situation="Workshop activation", trigger_event="workspace.engineering_opened", template="Engineering workspace initialised.", priority=NotificationPriority.ROUTINE, delivery_style="crisp", cooldown_seconds=120),
    PhraseEntry(phrase_id="phrase_06_engineering_assistance", situation="Engineering assistance", trigger_event="engineering.schematic_loaded", template="I've prepared the technical workspace for inspection.", priority=NotificationPriority.INFORMATIONAL, delivery_style="analytical", cooldown_seconds=90),
    PhraseEntry(phrase_id="phrase_07_diagnostics", situation="Diagnostics", trigger_event="diagnostics.sweep_started", template="Running a complete system health assessment.", priority=NotificationPriority.INFORMATIONAL, delivery_style="analytical", cooldown_seconds=60),
    PhraseEntry(phrase_id="phrase_08_security_warning", situation="Security warning", trigger_event="security.attention_required", template="Sir, an operation requires your attention.", priority=NotificationPriority.CRITICAL, delivery_style="urgent_calm", cooldown_seconds=10),
    PhraseEntry(phrase_id="phrase_09_research_completion", situation="Research completion", trigger_event="research.completed", template="Research is complete. I've prepared the findings.", priority=NotificationPriority.IMPORTANT, delivery_style="composed", cooldown_seconds=30),
    PhraseEntry(phrase_id="phrase_10_technical_failure", situation="Technical failure", trigger_event="system.technical_failure", template="We've encountered an unexpected technical difficulty.", priority=NotificationPriority.CRITICAL, delivery_style="calm_direct", cooldown_seconds=15),
    PhraseEntry(phrase_id="phrase_11_successful_execution", situation="Successful execution", trigger_event="task.completed", template="Operation completed successfully.", priority=NotificationPriority.ROUTINE, delivery_style="crisp", cooldown_seconds=45),
    PhraseEntry(phrase_id="phrase_12_overheating", situation="Overheating", trigger_event="diagnostics.cpu_overheat", template="Processor temperatures are elevated. I recommend investigating.", priority=NotificationPriority.CRITICAL, delivery_style="urgent_calm", cooldown_seconds=180),
    PhraseEntry(phrase_id="phrase_13_battery_warning", situation="Battery warning", trigger_event="diagnostics.battery_low", template="Power reserves are becoming limited.", priority=NotificationPriority.CRITICAL, delivery_style="urgent_calm", cooldown_seconds=300),
    PhraseEntry(phrase_id="phrase_14_calendar_reminder", situation="Calendar reminder", trigger_event="calendar.upcoming", template="Your next scheduled appointment is approaching.", priority=NotificationPriority.IMPORTANT, delivery_style="composed", cooldown_seconds=300),
    PhraseEntry(phrase_id="phrase_15_notification", situation="Notification", trigger_event="comms.notification", template="You have a new notification.", priority=NotificationPriority.ROUTINE, delivery_style="brief", cooldown_seconds=60),
    PhraseEntry(phrase_id="phrase_16_important_news", situation="Important news", trigger_event="feed.breaking_news", template="An important development has entered the news cycle: {headline}.", priority=NotificationPriority.IMPORTANT, required_context_keys=("headline",), delivery_style="analytical", cooldown_seconds=180),
    PhraseEntry(phrase_id="phrase_17_sports", situation="Sports update", trigger_event="feed.sports_update", template="Your selected sporting event has an update: {summary}.", priority=NotificationPriority.IMPORTANT, required_context_keys=("summary",), delivery_style="conversational", cooldown_seconds=30),
    PhraseEntry(phrase_id="phrase_18_markets", situation="Market movement", trigger_event="feed.market_threshold", template="A market movement has crossed your notification threshold: {asset} moved {change_pct}.", priority=NotificationPriority.IMPORTANT, required_context_keys=("asset", "change_pct"), delivery_style="analytical", cooldown_seconds=180),
    PhraseEntry(phrase_id="phrase_19_audio_controls", situation="Audio controls", trigger_event="system.audio_ready", template="System audio controls are calibrated and ready.", priority=NotificationPriority.ROUTINE, delivery_style="crisp", cooldown_seconds=60),
    PhraseEntry(phrase_id="phrase_20_media", situation="Media workspace", trigger_event="workspace.media_ready", template="Your media workspace is available.", priority=NotificationPriority.ROUTINE, delivery_style="crisp", cooldown_seconds=90),
    PhraseEntry(phrase_id="phrase_21_research_start", situation="Research start", trigger_event="research.started", template="Beginning the investigation now.", priority=NotificationPriority.INFORMATIONAL, delivery_style="composed", cooldown_seconds=30),
    PhraseEntry(phrase_id="phrase_22_research_finished", situation="Research finished", trigger_event="research.sources_organised", template="I've completed the investigation and organised the sources.", priority=NotificationPriority.IMPORTANT, delivery_style="analytical", cooldown_seconds=30),
    PhraseEntry(phrase_id="phrase_23_agent_coordination", situation="Agent coordination", trigger_event="agents.coordinating", template="The specialist teams are coordinating their findings.", priority=NotificationPriority.ROUTINE, delivery_style="composed", cooldown_seconds=60),
    PhraseEntry(phrase_id="phrase_24_background_processing", situation="Background processing", trigger_event="task.backgrounded", template="I'll continue processing this task in the background.", priority=NotificationPriority.INFORMATIONAL, delivery_style="composed", cooldown_seconds=45),
    PhraseEntry(phrase_id="phrase_25_long_running_task", situation="Long-running task", trigger_event="task.long_running", template="This operation requires additional processing time.", priority=NotificationPriority.INFORMATIONAL, delivery_style="composed", cooldown_seconds=120),
    PhraseEntry(phrase_id="phrase_26_file_discovery", situation="File discovery", trigger_event="computer.file_located", template="I've located a matching file. Shall I verify it?", priority=NotificationPriority.INFORMATIONAL, delivery_style="polite", cooldown_seconds=20),
    PhraseEntry(phrase_id="phrase_27_file_analysis", situation="File analysis", trigger_event="computer.file_analysed", template="The document has been analysed.", priority=NotificationPriority.INFORMATIONAL, delivery_style="analytical", cooldown_seconds=30),
    PhraseEntry(phrase_id="phrase_28_image_recognition", situation="Image recognition", trigger_event="vision.features_identified", template="I've identified several visible features worth examining.", priority=NotificationPriority.INFORMATIONAL, delivery_style="analytical", cooldown_seconds=30),
    PhraseEntry(phrase_id="phrase_29_visual_inspection", situation="Visual inspection", trigger_event="vision.cards_ready", template="The visual inspection is ready for review.", priority=NotificationPriority.IMPORTANT, delivery_style="composed", cooldown_seconds=30),
    PhraseEntry(phrase_id="phrase_30_camera_activation", situation="Camera activation", trigger_event="vision.camera_enabled", template="Camera access has been authorised. Preview is active.", priority=NotificationPriority.IMPORTANT, delivery_style="clear_transparent", cooldown_seconds=5),
    PhraseEntry(phrase_id="phrase_31_camera_deactivation", situation="Camera deactivation", trigger_event="vision.camera_disabled", template="Camera access has been disabled.", priority=NotificationPriority.IMPORTANT, delivery_style="clear_transparent", cooldown_seconds=5),
    PhraseEntry(phrase_id="phrase_32_network_diagnostics", situation="Network diagnostics", trigger_event="diagnostics.network_check", template="I'm examining the network connection.", priority=NotificationPriority.INFORMATIONAL, delivery_style="analytical", cooldown_seconds=60),
    PhraseEntry(phrase_id="phrase_33_storage_warning", situation="Storage warning", trigger_event="diagnostics.storage_threshold", template="Available storage is approaching your configured threshold.", priority=NotificationPriority.IMPORTANT, delivery_style="calm_direct", cooldown_seconds=600),
    PhraseEntry(phrase_id="phrase_34_memory_utilisation", situation="Memory utilisation", trigger_event="diagnostics.ram_shift", template="Memory utilisation has changed.", priority=NotificationPriority.ROUTINE, delivery_style="brief", channels=("text",), cooldown_seconds=300),
    PhraseEntry(phrase_id="phrase_35_app_launching", situation="Application launching", trigger_event="computer.app_launching", template="Opening the requested application.", priority=NotificationPriority.ROUTINE, delivery_style="crisp", cooldown_seconds=15),
    PhraseEntry(phrase_id="phrase_36_browser_control", situation="Browser control", trigger_event="browser.workspace_ready", template="The browser workspace is ready.", priority=NotificationPriority.ROUTINE, delivery_style="crisp", cooldown_seconds=60),
    PhraseEntry(phrase_id="phrase_37_desktop_automation", situation="Desktop automation", trigger_event="computer.desktop_op_identified", template="I've identified the requested desktop operation.", priority=NotificationPriority.INFORMATIONAL, delivery_style="composed", cooldown_seconds=20),
    PhraseEntry(phrase_id="phrase_38_interruption", situation="Interruption", trigger_event="voice.barge_in", template="Of course. I'm listening.", priority=NotificationPriority.IMPORTANT, delivery_style="attentive", cooldown_seconds=2),
    PhraseEntry(phrase_id="phrase_39_cancellation", situation="Cancellation", trigger_event="task.cancelled", template="The requested task has been cancelled.", priority=NotificationPriority.IMPORTANT, delivery_style="crisp", cooldown_seconds=5),
    PhraseEntry(phrase_id="phrase_40_correction", situation="Correction", trigger_event="conversation.correction", template="Understood. I'll revise the operation.", priority=NotificationPriority.INFORMATIONAL, delivery_style="composed", cooldown_seconds=5),
    PhraseEntry(phrase_id="phrase_41_approval", situation="Approval required", trigger_event="approval.requested", template="The operation is ready for your authorisation.", priority=NotificationPriority.CRITICAL, delivery_style="clear_transparent", cooldown_seconds=5),
    PhraseEntry(phrase_id="phrase_42_denial", situation="Operation denied", trigger_event="security.denied", template="That operation is not authorised.", priority=NotificationPriority.CRITICAL, delivery_style="firm_polite", cooldown_seconds=5),
    PhraseEntry(phrase_id="phrase_43_error", situation="Unexpected error", trigger_event="system.error", template="An unexpected error has interrupted the process.", priority=NotificationPriority.CRITICAL, delivery_style="calm_direct", cooldown_seconds=15),
    PhraseEntry(phrase_id="phrase_44_recovery", situation="Recovery completed", trigger_event="kernel.recovered", template="Recovery has completed. Services are responding.", priority=NotificationPriority.IMPORTANT, delivery_style="reassuring", cooldown_seconds=60),
    PhraseEntry(phrase_id="phrase_45_reconnection", situation="Reconnection", trigger_event="network.reconnected", template="The connection has been restored.", priority=NotificationPriority.INFORMATIONAL, delivery_style="crisp", cooldown_seconds=120),
    PhraseEntry(phrase_id="phrase_46_night_mode", situation="Night mode", trigger_event="routine.night_mode_activated", template="Night environment activated.", priority=NotificationPriority.IMPORTANT, delivery_style="soft_brief", cooldown_seconds=3600),
    PhraseEntry(phrase_id="phrase_47_morning_briefing", situation="Morning briefing", trigger_event="routine.morning_briefing_ready", template="Your morning briefing is ready.", priority=NotificationPriority.IMPORTANT, delivery_style="warm_composed", cooldown_seconds=3600),
    PhraseEntry(phrase_id="phrase_48_session_completion", situation="Session completion", trigger_event="session.saved", template="The work session has been saved.", priority=NotificationPriority.ROUTINE, delivery_style="composed", cooldown_seconds=60),
    PhraseEntry(phrase_id="phrase_49_welcome", situation="Command Deck welcome", trigger_event="deck.opened", template="Welcome to your Command Deck.", priority=NotificationPriority.INFORMATIONAL, delivery_style="warm", cooldown_seconds=300),
    PhraseEntry(phrase_id="phrase_50_general_conversation", situation="General conversation", trigger_event="conversation.ready", template="Certainly, sir. How may I assist?", priority=NotificationPriority.ROUTINE, delivery_style="polite", cooldown_seconds=15),
    PhraseEntry(phrase_id="phrase_51_overnight_report_ready", situation="Overnight research ready", trigger_event="research.overnight_ready", template="Your overnight research on {topic} is compiled and ready for review.", priority=NotificationPriority.IMPORTANT, required_context_keys=("topic",), delivery_style="analytical", cooldown_seconds=300),
    PhraseEntry(phrase_id="phrase_52_break_guard", situation="Two-hour work break suggestion", trigger_event="wellbeing.break_suggested", template="You've been focused continuously for {minutes} minutes, sir. A brief pause would be well advised.", priority=NotificationPriority.IMPORTANT, required_context_keys=("minutes",), delivery_style="warm_considerate", cooldown_seconds=1800),
)


class PhraseLibrary:
    """Manages the 52-phrase library with trigger lookup, cooldowns, and personalisation."""

    def __init__(
        self,
        entries: tuple[PhraseEntry, ...] = DEFAULT_PHRASE_ENTRIES,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._entries: dict[str, PhraseEntry] = {e.phrase_id: e for e in entries}
        self._by_trigger: dict[str, PhraseEntry] = {e.trigger_event: e for e in entries}
        self._clock = clock
        self._last_fired: dict[str, float] = {}
        self._muted_phrases: set[str] = set()
        self._custom_templates: dict[str, str] = {}
        self._custom_cooldowns: dict[str, int] = {}

    def list_entries(self) -> list[PhraseEntry]:
        return list(self._entries.values())

    def get(self, phrase_id: str) -> PhraseEntry | None:
        return self._entries.get(phrase_id)

    def get_by_trigger(self, trigger_event: str) -> PhraseEntry | None:
        return self._by_trigger.get(trigger_event)

    def mute_phrase(self, phrase_id: str) -> None:
        self._muted_phrases.add(phrase_id)

    def unmute_phrase(self, phrase_id: str) -> None:
        self._muted_phrases.discard(phrase_id)

    def set_custom_template(self, phrase_id: str, template: str) -> None:
        entry = self._entries.get(phrase_id)
        if entry is None:
            raise KeyError(f"Unknown phrase_id '{phrase_id}'.")
        if not entry.allow_personalisation:
            raise PermissionError(f"Phrase '{phrase_id}' does not permit personalisation.")
        self._custom_templates[phrase_id] = template

    def set_cooldown_override(self, phrase_id: str, cooldown_seconds: int) -> None:
        if phrase_id not in self._entries:
            raise KeyError(f"Unknown phrase_id '{phrase_id}'.")
        self._custom_cooldowns[phrase_id] = max(0, cooldown_seconds)

    def evaluate_trigger(
        self,
        trigger_event: str,
        *,
        mode: ConversationMode,
        personality: PersonalityParameters,
        context: dict[str, Any] | None = None,
    ) -> PhraseDeliveryDecision:
        entry = self._by_trigger.get(trigger_event)
        if entry is None:
            return PhraseDeliveryDecision(
                phrase_id="unknown",
                should_deliver=False,
                rendered_text=None,
                channels=(),
                priority=NotificationPriority.ROUTINE,
                suppressed_reason=f"No phrase registered for trigger '{trigger_event}'.",
            )

        if entry.phrase_id in self._muted_phrases:
            return PhraseDeliveryDecision(
                phrase_id=entry.phrase_id,
                should_deliver=False,
                rendered_text=None,
                channels=(),
                priority=entry.priority,
                suppressed_reason="Muted by user personalisation.",
            )

        if mode == ConversationMode.QUIET and entry.priority != NotificationPriority.CRITICAL:
            return PhraseDeliveryDecision(
                phrase_id=entry.phrase_id,
                should_deliver=False,
                rendered_text=None,
                channels=("text",),
                priority=entry.priority,
                suppressed_reason="Quiet Mode suppresses non-critical announcements.",
            )

        if (
            mode == ConversationMode.PROACTIVE
            and entry.priority == NotificationPriority.ROUTINE
            and personality.proactive_frequency < 0.7
        ):
            return PhraseDeliveryDecision(
                phrase_id=entry.phrase_id,
                should_deliver=False,
                rendered_text=None,
                channels=("text",),
                priority=entry.priority,
                suppressed_reason="Routine event suppressed under current proactive frequency.",
            )

        now = self._clock()
        cooldown = self._custom_cooldowns.get(entry.phrase_id, entry.cooldown_seconds)
        last_ts = self._last_fired.get(entry.phrase_id)
        if last_ts is not None and (now - last_ts) < cooldown:
            return PhraseDeliveryDecision(
                phrase_id=entry.phrase_id,
                should_deliver=False,
                rendered_text=None,
                channels=(),
                priority=entry.priority,
                suppressed_reason=f"Cooldown active ({cooldown}s).",
            )

        ctx = context or {}
        missing_keys = [k for k in entry.required_context_keys if k not in ctx or ctx[k] is None]
        if missing_keys:
            return PhraseDeliveryDecision(
                phrase_id=entry.phrase_id,
                should_deliver=False,
                rendered_text=None,
                channels=(),
                priority=entry.priority,
                suppressed_reason=f"Missing required context keys: {', '.join(missing_keys)}.",
            )

        template = self._custom_templates.get(entry.phrase_id, entry.template)
        rendered = template.format(**ctx) if entry.required_context_keys else template

        if personality.profile == PersonalityProfile.EARLY and rendered.startswith("I've "):
            rendered = "I have " + rendered[5:]

        channels = entry.channels
        if mode == ConversationMode.COMPANION_TALK_FIRST and "voice" not in channels:
            if entry.priority in {NotificationPriority.CRITICAL, NotificationPriority.IMPORTANT}:
                channels = ("voice", "text")

        self._last_fired[entry.phrase_id] = now
        return PhraseDeliveryDecision(
            phrase_id=entry.phrase_id,
            should_deliver=True,
            rendered_text=rendered,
            channels=channels,
            priority=entry.priority,
        )
