from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
import re
import time
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from jarvis_contracts import (
    AgentDomain,
    ConversationMode,
    InterruptSource,
    ModelRoutingProfile,
    PersonalityProfile,
    VisualEnvironment,
    WakeWordTrigger,
    WorkspaceId,
)

from backend.agents import AgentRuntime, AgentTaskResult
from backend.bus import BusEvent, EventBus, StreamChannel
from backend.commands import MacroMatch, VoiceMacroMatcher
from backend.orchestrator import (
    CircumstanceAssessment,
    ConversationEngine,
    DesktopContextSignal,
    PersonalityEngine,
    ProactiveCircumstanceEngine,
    SituationalSnapshot,
    UpcomingMeetingSignal,
)
from backend.security import SecurityRuntime

from .ambient_buffer import AmbientAudioRingBuffer
from .conversational_bridge import ConversationalVoiceBridge
from .interrupt import AudioSinkCallback, VoiceInterruptionController
from .models import AudioFrame, WakeWordDetection
from .stt import StreamingSTTService, TranscriptChunk
from .tts import SpeechSynthesisResult
from .wake_word import MultiWakeWordDetector

_WAKE_PREFIX_RE = re.compile(
    r"^\s*(?:hey[\s,]+jarvis|jarvis|hey[\s,]+j|j)(?:[\s,.;:!?-]+|$)",
    re.IGNORECASE,
)

_SITUATIONAL_ACK_RE = re.compile(
    r"^(?:okay|ok|alright|got\s+it|handle\s+(?:it|that|this)|on\s+it|did\s+you\s+hear\s+that|you\s+hear\s+that|help\s+me\s+with\s+that)?$",
    re.IGNORECASE,
)

_MODE_SWITCH_PATTERNS: tuple[tuple[ConversationMode, re.Pattern[str]], ...] = (
    (
        ConversationMode.QUIET,
        re.compile(r"\b(switch\s+to|enable|enter)\s+quiet\s+mode\b", re.IGNORECASE),
    ),
    (
        ConversationMode.PROACTIVE,
        re.compile(r"\b(switch\s+to|enable|enter)\s+proactive\s+mode\b", re.IGNORECASE),
    ),
    (
        ConversationMode.COMPANION_TALK_FIRST,
        re.compile(
            r"\b(switch\s+to|enable|enter)\s+(companion|talk[- ]first)\s+mode\b",
            re.IGNORECASE,
        ),
    ),
)

_COLOUR_HEX_MAP: dict[str, str] = {
    "cyan": "#00D4FF",
    "blue": "#0088FF",
    "cobalt": "#1E6BFF",
    "emerald": "#00E699",
    "green": "#00E676",
    "amber": "#FFB300",
    "gold": "#FFD54F",
    "crimson": "#FF3B5C",
    "red": "#FF3B30",
    "violet": "#9D4EDD",
    "purple": "#A855F7",
    "white": "#F0F8FF",
}


class VoicePipelineState(StrEnum):
    IDLE_LISTENING = "idle_listening"
    CAPTURING_COMMAND = "capturing_command"
    PROCESSING = "processing"
    SPEAKING = "speaking"


class VoiceTurnOutcome(BaseModel):
    turn_id: UUID = Field(default_factory=uuid4)
    transcript: str
    wake_trigger: WakeWordTrigger | None = None
    matched_macro_id: str | None = None
    delegated_agent: AgentDomain | None = None
    task_id: UUID | None = None
    response_text: str = ""
    silent_action: bool = False
    requires_approval: bool = False
    approval_id: UUID | None = None
    mode_after_turn: ConversationMode
    ack_latency_ms: float = 0.0
    total_latency_ms: float = 0.0
    speech_result: SpeechSynthesisResult | None = None
    ambient_context: str | None = None
    circumstance_posture: str | None = None
    staged_actions: list[dict[str, Any]] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)
    completed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class VoicePipelineCoordinator:
    """End-to-end Layer 5 voice loop with RAM-only pre-wake situational awareness."""

    def __init__(
        self,
        *,
        wake_detector: MultiWakeWordDetector,
        stt: StreamingSTTService,
        interruption: VoiceInterruptionController,
        agent_runtime: AgentRuntime,
        security: SecurityRuntime,
        bus: EventBus,
        personality: PersonalityEngine | None = None,
        conversation: ConversationEngine | None = None,
        macro_matcher: VoiceMacroMatcher | None = None,
        ambient_buffer: AmbientAudioRingBuffer | None = None,
        circumstance_engine: ProactiveCircumstanceEngine | None = None,
        social_bridge: ConversationalVoiceBridge | None = None,
    ) -> None:
        self._wake = wake_detector
        self._stt = stt
        self._interruption = interruption
        self._agents = agent_runtime
        self._security = security
        self._bus = bus
        self._personality = personality
        self._conversation = conversation
        self._macros = macro_matcher or VoiceMacroMatcher.from_yaml()
        self._ambient_buffer = ambient_buffer
        self._circumstance = circumstance_engine
        self._social_bridge = social_bridge
        if self._circumstance is not None and self._social_bridge is not None:
            self._circumstance.set_social_engine(self._social_bridge.engine)

        self._desktop_context = DesktopContextSignal()
        self._upcoming_meetings: list[UpcomingMeetingSignal] = []
        self._state = VoicePipelineState.IDLE_LISTENING
        self._active_conversation_id: UUID | None = None
        self._ack_latencies_ms: list[float] = []
        self._started = False

    @property
    def state(self) -> VoicePipelineState:
        return self._state

    @property
    def ack_latencies_ms(self) -> list[float]:
        return list(self._ack_latencies_ms)

    def update_live_context(
        self,
        *,
        desktop: DesktopContextSignal | None = None,
        upcoming_meetings: list[UpcomingMeetingSignal] | None = None,
    ) -> None:
        if desktop is not None:
            self._desktop_context = desktop
        if upcoming_meetings is not None:
            self._upcoming_meetings = list(upcoming_meetings)

    async def start(self) -> None:
        self._started = True

    async def stop(self) -> None:
        if self._interruption.is_speaking:
            await self._interruption.interrupt(InterruptSource.UI_BUTTON)
        self._stt.reset_buffer()
        if self._ambient_buffer is not None:
            self._ambient_buffer.purge("pipeline_stop")
        if self._social_bridge is not None:
            self._social_bridge.on_stand_down()
        self._state = VoicePipelineState.IDLE_LISTENING
        self._started = False

    def _current_mode(self) -> ConversationMode:
        if self._personality is not None:
            return self._personality.conversation_mode
        return ConversationMode.COMPANION_TALK_FIRST

    def _current_profile(self) -> PersonalityProfile:
        if self._personality is not None:
            return self._personality.parameters.profile
        return PersonalityProfile.MATURE

    @staticmethod
    def _strip_wake_prefix(text: str) -> str:
        return _WAKE_PREFIX_RE.sub("", text.strip()).strip()

    async def _stage_airlock_proposals(
        self, assessment: CircumstanceAssessment
    ) -> list[UUID]:
        created_ids: list[UUID] = []
        for proposal in assessment.staged_actions:
            if proposal.requires_approval and proposal.approval_category is not None:
                apv = await self._security.approvals.request_approval(
                    category=proposal.approval_category,
                    requesting_agent=proposal.target_agent,
                    command_id=proposal.command_id,
                    summary=proposal.title,
                    exact_action_preview={
                        "action_id": proposal.action_id,
                        "description": proposal.description,
                        **proposal.payload,
                    },
                    idempotency_key=f"situational:{proposal.action_id}",
                    lockdown_blocks_elevated=self._security.lockdown.state.elevated_approvals_blocked,
                )
                created_ids.append(apv.approval_id)
        return created_ids

    async def evaluate_proactive_circumstance(
        self,
        snapshot: SituationalSnapshot,
        *,
        explicit_wake: bool = False,
        speak_response: bool = True,
        audio_sink: AudioSinkCallback | None = None,
    ) -> tuple[CircumstanceAssessment, list[UUID], SpeechSynthesisResult | None]:
        if self._circumstance is None:
            raise RuntimeError("ProactiveCircumstanceEngine is not wired.")

        assessment = await self._circumstance.assess(
            snapshot, explicit_wake=explicit_wake, publish=True
        )
        approval_ids = await self._stage_airlock_proposals(assessment)

        should_speak = (
            speak_response
            and assessment.interjection.delivery_channel == "voice_and_hud"
            and not assessment.auto_quiet_hud_only
            and self._current_mode() != ConversationMode.QUIET
        )
        speech_res = await self._maybe_speak(
            assessment.proactive_brief,
            speak_response=should_speak,
            audio_sink=audio_sink,
        )
        self._state = VoicePipelineState.IDLE_LISTENING
        return assessment, approval_ids, speech_res

    async def process_audio_frame(
        self,
        frame: AudioFrame,
        *,
        speak_response: bool = True,
        audio_sink: AudioSinkCallback | None = None,
    ) -> VoiceTurnOutcome | None:
        if self._ambient_buffer is not None and self._security.lockdown.is_active:
            if self._ambient_buffer.frame_count > 0:
                self._ambient_buffer.purge("emergency_lockdown")
        if self._social_bridge is not None:
            self._social_bridge.on_lockdown_changed(self._security.lockdown.is_active)

        detection: WakeWordDetection | None = await self._wake.process_frame(frame)

        if detection is not None and detection.triggered_barge_in:
            await self._interruption.interrupt(
                InterruptSource.VOICE_BARGE_IN, switch_to_quiet_mode=False
            )
            self._stt.reset_buffer()
            self._state = VoicePipelineState.CAPTURING_COMMAND

        if detection is not None and detection.trigger == WakeWordTrigger.DADDYS_HOME:
            self._stt.reset_buffer()
            return await self.handle_utterance(
                "daddy's home",
                wake_trigger=detection.trigger,
                speak_response=speak_response,
                audio_sink=audio_sink,
            )

        if detection is not None:
            t_wake = time.perf_counter()
            ambient_transcript = ""
            ambient_dur = 0.0
            if (
                self._ambient_buffer is not None
                and self._ambient_buffer.enabled
                and self._ambient_buffer.frame_count > 0
                and not self._security.lockdown.is_active
            ):
                amb = await self._ambient_buffer.transcribe_recent(self._stt._provider)
                ambient_transcript = amb.transcript
                ambient_dur = amb.duration_seconds
                self._ambient_buffer.purge("consumed_on_wake")

            inline_cmd = self._strip_wake_prefix(frame.transcript_hint or "")

            if (
                ambient_transcript
                and self._circumstance is not None
                and _SITUATIONAL_ACK_RE.match(inline_cmd)
            ):
                self._stt.reset_buffer()
                snap = SituationalSnapshot(
                    ambient_transcript=ambient_transcript,
                    ambient_duration_sec=ambient_dur,
                    user_utterance=inline_cmd or detection.trigger.value,
                    desktop=self._desktop_context,
                    upcoming_meetings=list(self._upcoming_meetings),
                )
                assessment, approval_ids, speech_res = await self.evaluate_proactive_circumstance(
                    snap,
                    explicit_wake=True,
                    speak_response=speak_response,
                    audio_sink=audio_sink,
                )
                ack_ms = round((time.perf_counter() - t_wake) * 1000.0, 2)
                self._ack_latencies_ms.append(ack_ms)
                return VoiceTurnOutcome(
                    transcript=inline_cmd or detection.trigger.value,
                    wake_trigger=detection.trigger,
                    delegated_agent=AgentDomain.ORCHESTRATOR,
                    response_text=assessment.proactive_brief,
                    silent_action=assessment.auto_quiet_hud_only,
                    requires_approval=len(approval_ids) > 0,
                    approval_id=approval_ids[0] if approval_ids else None,
                    mode_after_turn=self._current_mode(),
                    ack_latency_ms=ack_ms,
                    total_latency_ms=round((time.perf_counter() - t_wake) * 1000.0, 2),
                    speech_result=speech_res,
                    ambient_context=ambient_transcript,
                    circumstance_posture=assessment.posture.value,
                    staged_actions=[s.model_dump(mode="json") for s in assessment.staged_actions],
                    data={"assessment": assessment.model_dump(mode="json")},
                )

            if inline_cmd:
                self._stt.reset_buffer()
                return await self.handle_utterance(
                    inline_cmd,
                    wake_trigger=detection.trigger,
                    speak_response=speak_response,
                    audio_sink=audio_sink,
                    ambient_context=ambient_transcript or None,
                )

            self._state = VoicePipelineState.CAPTURING_COMMAND
            self._stt.reset_buffer()
            return None

        if (
            self._state == VoicePipelineState.IDLE_LISTENING
            and not self._wake.is_in_active_window
            and self._ambient_buffer is not None
            and not self._security.lockdown.is_active
        ):
            self._ambient_buffer.push_frame(frame)
            return None

        if self._state == VoicePipelineState.CAPTURING_COMMAND or self._wake.is_in_active_window:
            self._state = VoicePipelineState.CAPTURING_COMMAND
            chunk: TranscriptChunk | None = await self._stt.ingest_frame(frame)
            if chunk is not None and chunk.text.strip():
                self._state = VoicePipelineState.IDLE_LISTENING
                return await self.handle_utterance(
                    chunk.text,
                    wake_trigger=None,
                    speak_response=speak_response,
                    audio_sink=audio_sink,
                )

        return None

    async def handle_utterance(
        self,
        utterance: str,
        *,
        wake_trigger: WakeWordTrigger | None = None,
        speak_response: bool = True,
        audio_sink: AudioSinkCallback | None = None,
        conversation_id: UUID | None = None,
        ambient_context: str | None = None,
    ) -> VoiceTurnOutcome:
        t_start = time.perf_counter()
        self._state = VoicePipelineState.PROCESSING
        self._wake.mark_conversation_active()

        cleaned = (
            self._strip_wake_prefix(utterance)
            if wake_trigger != WakeWordTrigger.DADDYS_HOME
            else utterance.strip()
        )
        if not cleaned:
            cleaned = utterance.strip()

        for target_mode, pattern in _MODE_SWITCH_PATTERNS:
            if pattern.search(cleaned):
                if self._personality is not None:
                    await self._personality.set_conversation_mode(target_mode)
                ack_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
                self._ack_latencies_ms.append(ack_ms)
                resp = f"Switched to {target_mode.value.replace('_', ' ')} mode, sir."
                speech_res = await self._maybe_speak(
                    resp,
                    speak_response=speak_response and target_mode != ConversationMode.QUIET,
                    audio_sink=audio_sink,
                )
                self._state = VoicePipelineState.IDLE_LISTENING
                return VoiceTurnOutcome(
                    transcript=cleaned,
                    wake_trigger=wake_trigger,
                    response_text=resp,
                    mode_after_turn=self._current_mode(),
                    ack_latency_ms=ack_ms,
                    total_latency_ms=round((time.perf_counter() - t_start) * 1000.0, 2),
                    speech_result=speech_res,
                    ambient_context=ambient_context,
                    data={"mode": target_mode.value},
                )

        macro_match = self._macros.match(cleaned)
        if macro_match is not None:
            return await self._execute_macro(
                macro_match,
                t_start=t_start,
                wake_trigger=wake_trigger,
                speak_response=speak_response,
                audio_sink=audio_sink,
                ambient_context=ambient_context,
            )

        ack_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        self._ack_latencies_ms.append(ack_ms)

        task = await self._agents.submit_task(
            owner_agent=AgentDomain.ORCHESTRATOR,
            request_text=cleaned,
            payload={
                "auto_delegate": True,
                **({"ambient_context": ambient_context} if ambient_context else {}),
            },
        )
        agent_res: AgentTaskResult = await self._agents.execute_task(task.task_id)

        response_text = agent_res.summary
        delegated_str = (agent_res.data.get("intent") or {}).get("target_agent")
        delegated_domain = AgentDomain(delegated_str) if delegated_str else AgentDomain.ORCHESTRATOR

        if delegated_domain == AgentDomain.ORCHESTRATOR and self._conversation is not None:
            conv_id = conversation_id or self._active_conversation_id
            if conv_id is None:
                conv = await self._conversation.start_conversation(title="Voice Session")
                conv_id = conv.conversation_id
                self._active_conversation_id = conv_id
            try:
                turn = await self._conversation.process_turn(
                    conversation_id=conv_id,
                    user_text=cleaned,
                    profile=ModelRoutingProfile.FAST,
                )
                response_text = turn.assistant_message.content
            except Exception:
                pass

        social_meta: dict[str, Any] = {}
        if self._social_bridge is not None:
            social_decision = self._social_bridge.engine.process_turn(
                speaker_id="owner",
                speaker_role=self._social_bridge.speakers.identify(None)[1],
                text=cleaned,
                addressed_to_assistant=True,
            )
            response_text = self._social_bridge.engine.composer.enforce_anti_stall(
                response_text, social_decision
            )
            self._social_bridge.engine.record_assistant_reply(response_text)
            social_meta = {
                "social_situation": social_decision.situation.value,
                "active_topic": social_decision.active_topic,
            }

        speech_res = await self._maybe_speak(
            response_text, speak_response=speak_response, audio_sink=audio_sink
        )
        self._state = VoicePipelineState.IDLE_LISTENING
        return VoiceTurnOutcome(
            transcript=cleaned,
            wake_trigger=wake_trigger,
            delegated_agent=delegated_domain,
            task_id=task.task_id,
            response_text=response_text,
            requires_approval=agent_res.requires_approval,
            approval_id=agent_res.approval_id,
            mode_after_turn=self._current_mode(),
            ack_latency_ms=ack_ms,
            total_latency_ms=round((time.perf_counter() - t_start) * 1000.0, 2),
            speech_result=speech_res,
            ambient_context=ambient_context,
            data={**agent_res.data, **social_meta},
        )

    async def _execute_macro(
        self,
        match: MacroMatch,
        *,
        t_start: float,
        wake_trigger: WakeWordTrigger | None,
        speak_response: bool,
        audio_sink: AudioSinkCallback | None,
        ambient_context: str | None = None,
    ) -> VoiceTurnOutcome:
        cmd = match.entry.definition
        cmd_id = cmd.command_id

        if cmd_id == "macro.stand_down":
            rec = await self._interruption.trigger_stand_down()
            if self._ambient_buffer is not None:
                self._ambient_buffer.purge("stand_down_macro")
            if self._social_bridge is not None:
                self._social_bridge.on_stand_down()
            ack_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            self._ack_latencies_ms.append(ack_ms)
            self._state = VoicePipelineState.IDLE_LISTENING
            return VoiceTurnOutcome(
                transcript=match.normalized_input,
                wake_trigger=wake_trigger,
                matched_macro_id=cmd_id,
                delegated_agent=cmd.domain,
                response_text="",
                silent_action=True,
                mode_after_turn=self._current_mode(),
                ack_latency_ms=ack_ms,
                total_latency_ms=ack_ms,
                data={"switched_to_quiet_mode": rec.switched_to_quiet_mode},
            )

        if cmd.approval_category is not None:
            ack_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            self._ack_latencies_ms.append(ack_ms)
            approval = await self._security.approvals.request_approval(
                category=cmd.approval_category,
                requesting_agent=cmd.domain,
                command_id=cmd_id,
                summary=f"Voice macro '{cmd.name}' requested via speech.",
                exact_action_preview={"macro": cmd_id, "slots": match.slots},
                idempotency_key=f"voice:{cmd_id}:{uuid4().hex}",
                lockdown_blocks_elevated=self._security.lockdown.state.elevated_approvals_blocked,
            )
            prompt_text = match.render_response(self._current_profile())
            speech_res = await self._maybe_speak(
                prompt_text, speak_response=speak_response, audio_sink=audio_sink
            )
            self._state = VoicePipelineState.IDLE_LISTENING
            return VoiceTurnOutcome(
                transcript=match.normalized_input,
                wake_trigger=wake_trigger,
                matched_macro_id=cmd_id,
                delegated_agent=cmd.domain,
                response_text=prompt_text,
                requires_approval=True,
                approval_id=approval.approval_id,
                mode_after_turn=self._current_mode(),
                ack_latency_ms=ack_ms,
                total_latency_ms=round((time.perf_counter() - t_start) * 1000.0, 2),
                speech_result=speech_res,
                ambient_context=ambient_context,
                data={"slots": match.slots, "approval_category": cmd.approval_category.value},
            )

        if cmd_id == "macro.daddys_home":
            ack_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            self._ack_latencies_ms.append(ack_ms)
            if self._bus.is_running:
                await self._bus.publish(
                    BusEvent(
                        stream=StreamChannel.VOICE_EVENTS,
                        event_type="deck.home_arrival",
                        producer="voice.pipeline",
                        payload={
                            "fullscreen": True,
                            "environment": VisualEnvironment.HOME_ARRIVAL.value,
                            "workspace": WorkspaceId.HOME.value,
                            "music_enabled": False,
                            "widgets": [
                                "weather",
                                "universal_markets",
                                "globe_3d",
                                "news_global",
                                "universal_sports",
                                "world_clocks_6_continents",
                                "system_diagnostics",
                                "wellbeing_tone_pulse",
                            ],
                        },
                    )
                )
            resp = match.render_response(self._current_profile())
            speech_res = await self._maybe_speak(
                resp, speak_response=speak_response, audio_sink=audio_sink
            )
            self._state = VoicePipelineState.IDLE_LISTENING
            return VoiceTurnOutcome(
                transcript=match.normalized_input,
                wake_trigger=wake_trigger,
                matched_macro_id=cmd_id,
                delegated_agent=cmd.domain,
                response_text=resp,
                mode_after_turn=self._current_mode(),
                ack_latency_ms=ack_ms,
                total_latency_ms=round((time.perf_counter() - t_start) * 1000.0, 2),
                speech_result=speech_res,
                data={"fullscreen": True, "music_enabled": False},
            )

        payload = self._build_macro_agent_payload(cmd_id, match.slots)
        ack_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        self._ack_latencies_ms.append(ack_ms)

        task = await self._agents.submit_task(
            owner_agent=cmd.domain,
            request_text=match.normalized_input,
            payload=payload,
        )
        agent_res = await self._agents.execute_task(task.task_id)

        extra_ctx = self._extract_template_context(cmd_id, agent_res)
        resp = match.render_response(self._current_profile(), extra_context=extra_ctx)
        speech_res = await self._maybe_speak(
            resp, speak_response=speak_response, audio_sink=audio_sink
        )
        self._state = VoicePipelineState.IDLE_LISTENING
        return VoiceTurnOutcome(
            transcript=match.normalized_input,
            wake_trigger=wake_trigger,
            matched_macro_id=cmd_id,
            delegated_agent=cmd.domain,
            task_id=task.task_id,
            response_text=resp,
            requires_approval=agent_res.requires_approval,
            approval_id=agent_res.approval_id,
            mode_after_turn=self._current_mode(),
            ack_latency_ms=ack_ms,
            total_latency_ms=round((time.perf_counter() - t_start) * 1000.0, 2),
            speech_result=speech_res,
            ambient_context=ambient_context,
            data={"slots": match.slots, "agent_data": agent_res.data},
        )

    @staticmethod
    def _build_macro_agent_payload(cmd_id: str, slots: dict[str, str]) -> dict[str, Any]:
        if cmd_id == "macro.change_colour":
            raw = slots.get("colour", "cyan").strip().lower()
            hex_val = (
                raw if raw.startswith("#") and len(raw) == 7 else _COLOUR_HEX_MAP.get(raw, "#00D4FF")
            )
            return {"action": "set_theme", "accent_hex": hex_val}
        if cmd_id == "macro.night_dim":
            return {
                "action": "switch_deck",
                "environment": VisualEnvironment.NIGHT.value,
                "workspace": WorkspaceId.HOME.value,
            }
        if cmd_id == "macro.pull_schematic":
            return {"action": "cad"}
        if cmd_id == "macro.explode_view":
            return {"action": "cad", "explode_factor": 2.0}
        if cmd_id == "macro.run_simulation":
            return {"action": "simulate", "iterations": 25}
        if cmd_id == "macro.plot_course":
            return {"origin": "hyderabad", "destination": slots.get("destination", "")}
        if cmd_id == "macro.run_overnight":
            return {"overnight": True, "topic": slots.get("topic", "Active session topic")}
        if cmd_id == "macro.show_perimeter":
            return {"action": "perimeter"}
        if cmd_id == "macro.protect_the_core":
            return {"action": "activate_lockdown", "reason": "Voice command 'Protect the core'."}
        if cmd_id == "macro.archive_this":
            return {"action": "archive_project", "project_id": "active_project"}
        if cmd_id == "macro.what_am_i_missing":
            return {"action": "review", "source_code": ""}
        if cmd_id == "macro.inspect_neural_matrix":
            return {"auto_delegate": False}
        return {"auto_delegate": False, **slots}

    @staticmethod
    def _extract_template_context(cmd_id: str, res: AgentTaskResult) -> dict[str, Any]:
        ctx: dict[str, Any] = {}
        if cmd_id == "macro.full_diagnostics":
            cpu = res.data.get("cpu") or {}
            pct = cpu.get("usage_pct", cpu.get("estimated_load_pct", 0.0))
            ctx["cpu"] = pct
        elif cmd_id == "macro.what_am_i_missing":
            ctx["count"] = int(res.data.get("count", 0))
        elif cmd_id == "macro.plot_course":
            km = res.data.get("straight_line_km")
            ctx["eta"] = (
                f"offline ({km} km straight-line; live traffic unavailable)"
                if km is not None
                else "unavailable offline"
            )
        return ctx

    async def _maybe_speak(
        self,
        text: str,
        *,
        speak_response: bool,
        audio_sink: AudioSinkCallback | None,
    ) -> SpeechSynthesisResult | None:
        if not speak_response or not text.strip():
            return None
        self._state = VoicePipelineState.SPEAKING
        return await self._interruption.speak_streaming(text, audio_sink=audio_sink)

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "VoicePipelineCoordinator is stopped."
        avg_ack = (
            round(sum(self._ack_latencies_ms) / len(self._ack_latencies_ms), 2)
            if self._ack_latencies_ms
            else 0.0
        )
        return (
            True,
            f"VoicePipelineCoordinator active (state={self._state.value}, "
            f"macros={len(self._macros.list_macros())}, "
            f"ambient_enabled={bool(self._ambient_buffer and self._ambient_buffer.enabled)}, "
            f"avg_ack_ms={avg_ack}).",
        )
