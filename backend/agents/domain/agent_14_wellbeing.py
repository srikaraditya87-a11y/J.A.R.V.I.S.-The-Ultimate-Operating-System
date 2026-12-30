from __future__ import annotations

import re
from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ConversationalToneState,
    ModelRoutingProfile,
    SubagentDescriptor,
    WellbeingTonePulse,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult

_MEDICAL_DIAGNOSIS_RE = re.compile(
    r"\b(diagnose|do\s+i\s+have\s+depression|prescribe|what\s+disease\s+do\s+i\s+have|medical\s+diagnosis|clinical\s+disorder)\b",
    re.IGNORECASE,
)


class BreakReminderSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="well_break_reminder",
            name="Break Reminder",
            parent_domain=AgentDomain.WELLBEING,
            role="Evaluates continuous work duration and recommends optional breaks after 120 minutes.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        minutes = int(payload.get("continuous_work_minutes", 0))
        threshold = int(payload.get("threshold_minutes", 120))
        due = minutes >= threshold
        pulse = WellbeingTonePulse(
            opt_in_enabled=bool(payload.get("opt_in_enabled", True)),
            detected_tone=ConversationalToneState.FATIGUED_LATE_HOURS
            if due
            else ConversationalToneState.CALM_FOCUSED,
            continuous_work_minutes=minutes,
            is_late_night_session=bool(payload.get("is_late_night", False)),
            recommended_assistant_style="gentle_pacing_concise" if due else "composed_concise",
            suggest_break=due,
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=(
                f"Break suggested after {minutes} continuous minutes."
                if due
                else f"Session duration {minutes} min (below {threshold} min break guard)."
            ),
            data=pulse.model_dump(mode="json"),
        )


class AccessibilityAssistantSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="well_accessibility",
            name="Accessibility Assistant",
            parent_domain=AgentDomain.WELLBEING,
            role="Persists Section 24 accessibility preferences (reduced motion, high contrast, text scale).",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        current = dict(
            await ctx.storage.settings.get_setting(
                "accessibility.preferences",
                default={
                    "reduced_motion": False,
                    "high_contrast": False,
                    "keyboard_only": False,
                    "text_scale": 1.0,
                    "visual_alerts_for_audio": True,
                },
            )
        )
        for key in ("reduced_motion", "high_contrast", "keyboard_only", "text_scale", "visual_alerts_for_audio"):
            if key in payload:
                current[key] = payload[key]
        await ctx.storage.settings.set_setting("accessibility.preferences", current)
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary="Accessibility preferences updated and persisted.",
            data={"accessibility": current},
        )


class ErgonomicGuidanceSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="well_ergonomics",
            name="Ergonomic Guidance",
            parent_domain=AgentDomain.WELLBEING,
            role="Provides non-medical desk ergonomics and 20-20-20 eye-rest reminders.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        tips = [
            "Follow the 20-20-20 eye-rest rule: look 20 feet away for 20 seconds.",
            "Keep top of monitor near eye level and shoulders relaxed.",
            "Stand or stretch for 3–5 minutes every 2 hours.",
        ]
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary="Provided general non-medical ergonomic guidance.",
            data={"guidance": tips, "medical_advice": False},
        )


class NotificationQuietingSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="well_notification_quieting",
            name="Notification Quieting",
            parent_domain=AgentDomain.WELLBEING,
            role="Manages focus/quiet notification thresholds.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        min_priority = str(payload.get("min_priority", "important"))
        await ctx.storage.settings.set_setting("notifications.min_priority", min_priority)
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Notification threshold set to '{min_priority}' and above.",
            data={"min_priority": min_priority},
        )


class WellbeingAccessibilityAgent(BaseAgent):
    """AGENT 14 — Wellbeing and Accessibility (4 subagents). Strictly non-medical."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            BreakReminderSubagent(),
            AccessibilityAssistantSubagent(),
            ErgonomicGuidanceSubagent(),
            NotificationQuietingSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.WELLBEING,
            display_name="Wellbeing and Accessibility Agent",
            role="Manages break guards, accessibility controls, ergonomic reminders, and notification quieting (non-medical).",
            default_routing=ModelRoutingProfile.FAST,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session", "preference"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        if _MEDICAL_DIAGNOSIS_RE.search(ctx.task.request_text):
            return AgentTaskResult(
                succeeded=False,
                summary="I cannot diagnose medical or clinical conditions. Please consult a qualified clinician.",
                data={"policy": "strictly_non_medical"},
                error="medical_diagnosis_prohibited",
            )

        action = str(ctx.task.payload.get("action", "break_check"))
        if action == "accessibility":
            res = await self.run_subagent(ctx, "well_accessibility", ctx.task.payload)
        elif action == "ergonomics":
            res = await self.run_subagent(ctx, "well_ergonomics", ctx.task.payload)
        elif action == "quiet_notifications":
            res = await self.run_subagent(ctx, "well_notification_quieting", ctx.task.payload)
        else:
            res = await self.run_subagent(ctx, "well_break_reminder", ctx.task.payload)

        return AgentTaskResult(
            succeeded=res.succeeded,
            summary=res.summary,
            data=res.data,
            subagent_outputs={res.subagent_id: res.data},
            error=res.error,
        )
