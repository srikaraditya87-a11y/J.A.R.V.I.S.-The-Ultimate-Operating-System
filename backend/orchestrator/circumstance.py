from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
import re
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from jarvis_contracts import AgentDomain, ApprovalCategory, KernelLayer

from backend.bus import BusEvent, EventBus, StreamChannel
from backend.kernel import JarvisKernel, ServiceDescriptor

from .social_awareness import MultiSpeakerSocialEngine, SpeakerRole


class SituationalPosture(StrEnum):
    RELAXED_IDLE = "relaxed_idle"
    DEEP_WORK = "deep_work"
    COLLABORATING_IN_ROOM = "collaborating_in_room"
    MEETING_IMMINENT = "meeting_imminent"
    IN_MEETING = "in_meeting"
    URGENT_CRISIS = "urgent_crisis"


class UpcomingMeetingSignal(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str
    starts_in_minutes: float = Field(..., ge=-120.0, le=1440.0)
    is_urgent: bool = False
    participants: tuple[str, ...] = ()


class DesktopContextSignal(BaseModel):
    model_config = ConfigDict(frozen=True)

    foreground_app: str = ""
    window_title: str = ""
    active_call_detected: bool = False
    idle_seconds: float = Field(default=0.0, ge=0.0)


class SituationalSnapshot(BaseModel):
    """Fused local context snapshot evaluated when wake words fire or live events arrive."""

    ambient_transcript: str = ""
    ambient_duration_sec: float = Field(default=0.0, ge=0.0)
    user_utterance: str = ""
    desktop: DesktopContextSignal = Field(default_factory=DesktopContextSignal)
    upcoming_meetings: list[UpcomingMeetingSignal] = Field(default_factory=list)
    unread_urgent_count: int = Field(default=0, ge=0)
    running_tasks_count: int = Field(default=0, ge=0)
    camera_scene_hint: str | None = None
    captured_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class StagedActionProposal(BaseModel):
    model_config = ConfigDict(frozen=True)

    action_id: str = Field(default_factory=lambda: f"stg_{uuid4().hex[:10]}")
    title: str
    description: str
    target_agent: AgentDomain
    command_id: str
    payload: dict[str, Any] = Field(default_factory=dict)
    requires_approval: bool = False
    approval_category: ApprovalCategory | None = None


class ProactiveInterjectionDecision(BaseModel):
    model_config = ConfigDict(frozen=True)

    should_interject: bool
    urgency_score: float = Field(..., ge=0.0, le=1.0)
    relevance_score: float = Field(..., ge=0.0, le=1.0)
    interruptibility_score: float = Field(..., ge=0.0, le=1.0)
    composite_score: float = Field(..., ge=0.0, le=1.0)
    delivery_channel: str  # "voice_and_hud" | "hud_only" | "defer"
    spoken_brief: str
    reason: str


class CircumstanceAssessment(BaseModel):
    assessment_id: UUID = Field(default_factory=uuid4)
    posture: SituationalPosture
    confidence: float = Field(..., ge=0.0, le=1.0)
    extracted_action_items: list[str] = Field(default_factory=list)
    proactive_brief: str
    recommended_response_style: str
    auto_quiet_hud_only: bool = False
    stimulus_energy: float = Field(..., ge=0.0, le=1.0)
    staged_actions: list[StagedActionProposal] = Field(default_factory=list)
    interjection: ProactiveInterjectionDecision
    assessed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


_URGENT_RE = re.compile(
    r"\b(urgent|asap|emergency|right\s+now|immediately|critical|dropped|outage|deadline\s+now)\b",
    re.IGNORECASE,
)
_MEETING_RE = re.compile(
    r"\b(meeting|call|standup|sync|zoom|teams|google\s+meet|huddle|briefing|join\s+the\s+call)\b",
    re.IGNORECASE,
)
_DIRECTIVE_RE = re.compile(
    r"(?:you\s+(?:have\s+to|need\s+to|must|should)|please|go\s+ahead\s+and|can\s+you)\s+([^.!?;]+)",
    re.IGNORECASE,
)
_SEND_MSG_RE = re.compile(
    r"\b(send|email|message|notify|reply|text|ping|update\s+the\s+team)\b",
    re.IGNORECASE,
)
_BRIEF_OR_PREP_RE = re.compile(
    r"\b(brief|slides|report|notes|summary|prepare|pull\s+up|check\s+the\s+file|deck)\b",
    re.IGNORECASE,
)
_CALL_APPS = ("zoom", "teams", "meet", "webex", "discord", "slack huddle")
_DEEP_WORK_APPS = ("code", "vscode", "cursor", "pycharm", "terminal", "wt.exe", "powershell", "obsidian")


class ProactiveCircumstanceEngine:
    """Layer 3 Situational Classifier & Proactive Interjection Governor (Urgency x Relevance x Interruptibility)."""

    def __init__(
        self,
        bus: EventBus | None = None,
        social_engine: MultiSpeakerSocialEngine | None = None,
    ) -> None:
        self._bus = bus
        self._social_engine = social_engine
        self._latest: CircumstanceAssessment | None = None
        self._started = False

    def set_social_engine(self, social_engine: MultiSpeakerSocialEngine | None) -> None:
        self._social_engine = social_engine

    @property
    def social_engine(self) -> MultiSpeakerSocialEngine | None:
        return self._social_engine

    @property
    def latest_assessment(self) -> CircumstanceAssessment | None:
        return self._latest

    async def start(self) -> None:
        self._started = True

    async def stop(self) -> None:
        self._started = False

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "ProactiveCircumstanceEngine is stopped."
        posture = self._latest.posture.value if self._latest else SituationalPosture.RELAXED_IDLE.value
        return True, f"ProactiveCircumstanceEngine active (posture={posture})."

    @staticmethod
    def extract_action_items(text: str) -> list[str]:
        cleaned = " ".join(text.strip().split())
        if not cleaned:
            return []
        found: list[str] = []
        for match in _DIRECTIVE_RE.finditer(cleaned):
            raw_clause = match.group(1).strip(" ,.;:")
            parts = [
                p.strip(" ,.;:")
                for p in re.split(
                    r"\band\s+(?=(?:send|prepare|open|check|email|message|pull|pause|update|draft|finish|handle|do)\b)",
                    raw_clause,
                    flags=re.IGNORECASE,
                )
            ]
            for part in parts:
                if part and part.lower() not in {x.lower() for x in found}:
                    found.append(part)
        return found[:5]

    async def assess(
        self,
        snapshot: SituationalSnapshot,
        *,
        explicit_wake: bool = False,
        publish: bool = True,
    ) -> CircumstanceAssessment:
        """Classifies live surroundings, pre-stages safe actions, and scores proactive interjection."""
        combined_text = f"{snapshot.ambient_transcript} {snapshot.user_utterance}".strip()
        app_lower = f"{snapshot.desktop.foreground_app} {snapshot.desktop.window_title}".lower()
        guest_present = False
        if self._social_engine is not None:
            active_speakers = self._social_engine.memory.active_speakers()
            guest_present = any(role != SpeakerRole.OWNER for role in active_speakers.values())

        in_live_call = snapshot.desktop.active_call_detected or any(
            app in app_lower for app in _CALL_APPS
        )
        in_deep_work = any(app in app_lower for app in _DEEP_WORK_APPS)

        imminent_meetings = [
            m for m in snapshot.upcoming_meetings if -5.0 <= m.starts_in_minutes <= 15.0
        ]
        urgent_meeting_signal = any(m.is_urgent for m in imminent_meetings) or (
            bool(_URGENT_RE.search(combined_text)) and bool(_MEETING_RE.search(combined_text))
        )
        has_urgent_language = bool(_URGENT_RE.search(combined_text)) or snapshot.unread_urgent_count > 0
        extracted_items = self.extract_action_items(snapshot.ambient_transcript)

        if in_live_call and not explicit_wake:
            posture = SituationalPosture.IN_MEETING
            confidence = 0.92
            style = "silent_hud_only"
            stimulus_energy = 0.22
            auto_quiet = True
        elif urgent_meeting_signal:
            posture = SituationalPosture.URGENT_CRISIS
            confidence = 0.94
            style = "executive_action_first"
            stimulus_energy = 0.92
            auto_quiet = False
        elif has_urgent_language and (bool(extracted_items) or explicit_wake):
            posture = SituationalPosture.URGENT_CRISIS
            confidence = 0.88
            style = "executive_action_first"
            stimulus_energy = 0.88
            auto_quiet = False
        elif imminent_meetings or bool(_MEETING_RE.search(snapshot.ambient_transcript)):
            posture = SituationalPosture.MEETING_IMMINENT
            confidence = 0.86
            style = "crisp_prepared_brief"
            stimulus_energy = 0.76
            auto_quiet = False
        elif in_live_call:
            posture = SituationalPosture.IN_MEETING
            confidence = 0.90
            style = "silent_hud_only"
            stimulus_energy = 0.26
            auto_quiet = True
        elif extracted_items or guest_present or (len(snapshot.ambient_transcript.split()) >= 5):
            posture = SituationalPosture.COLLABORATING_IN_ROOM
            confidence = 0.80
            style = "proactive_concise"
            stimulus_energy = 0.62
            auto_quiet = False
        elif in_deep_work:
            posture = SituationalPosture.DEEP_WORK
            confidence = 0.84
            style = "minimal_focused"
            stimulus_energy = 0.34
            auto_quiet = False
        else:
            posture = SituationalPosture.RELAXED_IDLE
            confidence = 0.78
            style = "composed_companion"
            stimulus_energy = 0.16
            auto_quiet = False

        staged: list[StagedActionProposal] = []
        if posture in {SituationalPosture.URGENT_CRISIS, SituationalPosture.MEETING_IMMINENT}:
            if snapshot.running_tasks_count > 0:
                staged.append(
                    StagedActionProposal(
                        title="Pause non-critical background work",
                        description="Throttle non-essential background tasks during urgent meeting window.",
                        target_agent=AgentDomain.ORCHESTRATOR,
                        command_id="orchestrator.throttle_background",
                        payload={"mode": "meeting_priority"},
                        requires_approval=False,
                    )
                )

        if _BRIEF_OR_PREP_RE.search(combined_text) or imminent_meetings:
            topic = (
                imminent_meetings[0].title
                if imminent_meetings
                else (extracted_items[0] if extracted_items else "Upcoming meeting brief")
            )
            staged.append(
                StagedActionProposal(
                    title=f"Stage quick brief: {topic[:48]}",
                    description="Pull relevant session memory and context notes onto the Focus Deck.",
                    target_agent=AgentDomain.MEMORY,
                    command_id="memory.stage_brief",
                    payload={"query": topic},
                    requires_approval=False,
                )
            )

        if _SEND_MSG_RE.search(combined_text):
            msg_task = next(
                (item for item in extracted_items if _SEND_MSG_RE.search(item)),
                "Send status update / joining shortly",
            )
            staged.append(
                StagedActionProposal(
                    title="Draft outbound status update (Airlock gated)",
                    description=f"Prepared draft for '{msg_task}'. Requires Click & Hold approval before dispatch.",
                    target_agent=AgentDomain.COMMUNICATIONS,
                    command_id="comms.send_message",
                    payload={"draft_summary": msg_task, "channel": "default"},
                    requires_approval=True,
                    approval_category=ApprovalCategory.SEND_MESSAGE,
                )
            )

        urgency = (
            0.95
            if posture == SituationalPosture.URGENT_CRISIS
            else 0.80
            if posture == SituationalPosture.MEETING_IMMINENT
            else 0.58
            if posture == SituationalPosture.COLLABORATING_IN_ROOM
            else 0.25
        )
        relevance = 0.95 if (explicit_wake or extracted_items or imminent_meetings) else 0.40
        interruptibility = (
            1.0
            if explicit_wake
            else 0.12
            if posture == SituationalPosture.IN_MEETING
            else 0.45
            if posture == SituationalPosture.DEEP_WORK
            else 0.85
        )
        composite = round(urgency * relevance * interruptibility, 3)

        brief = self._compose_brief(
            posture=posture,
            extracted_items=extracted_items,
            imminent_meetings=imminent_meetings,
            staged=staged,
            explicit_wake=explicit_wake,
        )

        if explicit_wake and posture != SituationalPosture.IN_MEETING:
            delivery = "voice_and_hud"
            should_interject = True
            reason = "Direct wake with live situational context fused."
        elif posture == SituationalPosture.IN_MEETING:
            delivery = "hud_only"
            should_interject = True
            reason = "Active call detected — suppressing voice output to HUD-only notifications."
        elif composite >= 0.45:
            delivery = "voice_and_hud"
            should_interject = True
            reason = f"High-priority circumstance (score={composite}) warrants immediate proactive brief."
        elif urgency >= 0.65:
            delivery = "hud_only"
            should_interject = True
            reason = f"Elevated urgency during {posture.value} — surfacing silently on HUD."
        else:
            delivery = "defer"
            should_interject = False
            reason = f"Low urgency/interruptibility (score={composite}) — deferring interjection."

        interjection = ProactiveInterjectionDecision(
            should_interject=should_interject,
            urgency_score=round(urgency, 2),
            relevance_score=round(relevance, 2),
            interruptibility_score=round(interruptibility, 2),
            composite_score=composite,
            delivery_channel=delivery,
            spoken_brief=brief,
            reason=reason,
        )

        assessment = CircumstanceAssessment(
            posture=posture,
            confidence=confidence,
            extracted_action_items=extracted_items,
            proactive_brief=brief,
            recommended_response_style=style,
            auto_quiet_hud_only=auto_quiet,
            stimulus_energy=stimulus_energy,
            staged_actions=staged,
            interjection=interjection,
        )
        self._latest = assessment

        if publish and self._bus is not None and self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.VOICE_EVENTS,
                    event_type="situational.assessment",
                    producer="orchestrator.circumstance",
                    payload=assessment.model_dump(mode="json"),
                )
            )
        return assessment

    @staticmethod
    def _compose_brief(
        *,
        posture: SituationalPosture,
        extracted_items: list[str],
        imminent_meetings: list[UpcomingMeetingSignal],
        staged: list[StagedActionProposal],
        explicit_wake: bool,
    ) -> str:
        airlock_count = sum(1 for a in staged if a.requires_approval)
        action_suffix = ""
        if extracted_items:
            action_suffix = f" Caught: {'; '.join(extracted_items[:2])}."
        if airlock_count > 0:
            action_suffix += f" Staged {airlock_count} action(s) in the Security Airlock for approval."
        elif staged:
            action_suffix += f" Ready with {len(staged)} staged step(s)."

        if posture == SituationalPosture.URGENT_CRISIS:
            prefix = "Understood, sir — urgent situation logged." if explicit_wake else "Urgent situation detected, sir."
            return f"{prefix}{action_suffix}".strip()
        if posture == SituationalPosture.MEETING_IMMINENT:
            if imminent_meetings:
                m = imminent_meetings[0]
                mins = max(0, int(round(m.starts_in_minutes)))
                return f"Meeting '{m.title}' starts in {mins} min.{action_suffix}".strip()
            return f"Meeting context detected.{action_suffix}".strip()
        if posture == SituationalPosture.IN_MEETING:
            return "Active call detected — holding voice output and switching to HUD-only updates."
        if posture == SituationalPosture.COLLABORATING_IN_ROOM:
            return f"I caught the room context, sir.{action_suffix}".strip()
        if posture == SituationalPosture.DEEP_WORK:
            return "Deep work posture active — keeping interruptions minimal."
        return "Systems nominal. Standing by."


def register_circumstance_service(
    kernel: JarvisKernel,
    bus: EventBus,
) -> ProactiveCircumstanceEngine:
    """Wires ProactiveCircumstanceEngine into JarvisKernel at Layer 3 (ORCHESTRATOR)."""
    engine = ProactiveCircumstanceEngine(bus=bus)
    kernel.register_service(
        ServiceDescriptor(
            name="orchestrator_circumstance_engine",
            layer=KernelLayer.ORCHESTRATOR,
            dependencies=("event_bus",),
            required=False,
            description="Situational circumstance classifier and proactive interjection governor.",
            startup=engine.start,
            shutdown=engine.stop,
            health_check=engine.health_check,
        )
    )
    return engine
