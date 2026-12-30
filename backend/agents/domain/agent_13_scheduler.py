from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ModelRoutingProfile,
    ScheduledRoutineRule,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult

DEFAULT_ROUTINES: tuple[ScheduledRoutineRule, ...] = (
    ScheduledRoutineRule(
        routine_id="routine_morning_briefing",
        name="8:00 AM Automatic Morning Briefing",
        trigger_type="cron",
        schedule_expr="0 8 * * *",
        timezone="Asia/Kolkata",
        actions=["orchestrator.compile_morning_briefing", "research.deliver_overnight_reports"],
    ),
    ScheduledRoutineRule(
        routine_id="routine_night_mode",
        name="10:00 PM Auto Night Mode",
        trigger_type="cron",
        schedule_expr="0 22 * * *",
        timezone="Asia/Kolkata",
        actions=["interface.switch_environment:night", "system.set_volume_pct:25"],
    ),
    ScheduledRoutineRule(
        routine_id="routine_two_hour_break",
        name="2-Hour Continuous Work Break Guard",
        trigger_type="continuous_work_duration",
        schedule_expr="120m",
        timezone="Asia/Kolkata",
        actions=["wellbeing.evaluate_tone_pulse", "voice.suggest_break"],
    ),
)


class CalendarManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="sched_calendar",
            name="Calendar Manager",
            parent_domain=AgentDomain.SCHEDULER,
            role="Stores and lists local calendar events.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        events: list[dict[str, Any]] = list(
            await ctx.storage.settings.get_setting("scheduler.calendar_events", default=[])
        )
        if payload.get("action") == "add_event":
            ev = {
                "event_id": f"cal_{uuid4().hex[:10]}",
                "title": str(payload["title"]),
                "starts_at": str(payload["starts_at"]),
                "timezone": str(payload.get("timezone", "Asia/Kolkata")),
            }
            events.append(ev)
            await ctx.storage.settings.set_setting("scheduler.calendar_events", events)
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Scheduled '{ev['title']}' at {ev['starts_at']}.",
                data={"event": ev, "total_events": len(events)},
            )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Loaded {len(events)} calendar event(s).",
            data={"events": events},
        )


class ReminderManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="sched_reminders",
            name="Reminder Manager",
            parent_domain=AgentDomain.SCHEDULER,
            role="Creates and lists persistent reminders and countdown timers.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        reminders: list[dict[str, Any]] = list(
            await ctx.storage.settings.get_setting("scheduler.reminders", default=[])
        )
        if payload.get("action") == "add_reminder":
            item = {
                "reminder_id": f"rem_{uuid4().hex[:10]}",
                "message": str(payload.get("message", ctx.task.request_text)),
                "due_at": str(payload.get("due_at", "")),
                "created_at": datetime.now(UTC).isoformat(),
            }
            reminders.append(item)
            await ctx.storage.settings.set_setting("scheduler.reminders", reminders)
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Reminder saved: '{item['message'][:60]}'.",
                data={"reminder": item, "total_reminders": len(reminders)},
            )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Retrieved {len(reminders)} active reminder(s).",
            data={"reminders": reminders},
        )


class RoutineManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="sched_routines",
            name="Routine Manager",
            parent_domain=AgentDomain.SCHEDULER,
            role="Manages built-in proactive routines (8 AM Briefing, 10 PM Night Mode, 2h Work Guard).",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        saved = await ctx.storage.settings.get_setting("scheduler.routines")
        if saved is None:
            saved = [r.model_dump(mode="json") for r in DEFAULT_ROUTINES]
            await ctx.storage.settings.set_setting("scheduler.routines", saved)
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Loaded {len(saved)} proactive routine(s).",
            data={"routines": saved},
        )


class TimeCoordinatorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="sched_time_coordinator",
            name="Time Coordinator",
            parent_domain=AgentDomain.SCHEDULER,
            role="Computes exact IANA multi-continent world clocks.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        zones = list(
            payload.get(
                "timezones",
                [
                    "Asia/Kolkata",
                    "Europe/London",
                    "America/New_York",
                    "America/Sao_Paulo",
                    "Africa/Johannesburg",
                    "Asia/Tokyo",
                    "Australia/Sydney",
                ],
            )
        )
        now_utc = datetime.now(UTC)
        clocks = [
            {
                "iana_timezone": tz,
                "local_iso": now_utc.astimezone(ZoneInfo(tz)).isoformat(),
                "utc_offset": now_utc.astimezone(ZoneInfo(tz)).strftime("%z"),
            }
            for tz in zones
        ]
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Computed exact IANA times for {len(clocks)} zone(s).",
            data={"utc_iso": now_utc.isoformat(), "clocks": clocks},
        )


class SchedulerRoutinesAgent(BaseAgent):
    """AGENT 13 — Scheduler and Routines (4 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            CalendarManagerSubagent(),
            ReminderManagerSubagent(),
            RoutineManagerSubagent(),
            TimeCoordinatorSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.SCHEDULER,
            display_name="Scheduler and Routines Agent",
            role="Coordinates calendar entries, reminders, automated proactive routines, and world clocks.",
            default_routing=ModelRoutingProfile.FAST,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session", "preference"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        action = str(ctx.task.payload.get("action", "world_clocks"))
        if action in {"add_event", "list_events"}:
            res = await self.run_subagent(ctx, "sched_calendar", ctx.task.payload)
        elif action in {"add_reminder", "list_reminders"}:
            res = await self.run_subagent(ctx, "sched_reminders", ctx.task.payload)
        elif action == "list_routines":
            res = await self.run_subagent(ctx, "sched_routines", ctx.task.payload)
        else:
            res = await self.run_subagent(ctx, "sched_time_coordinator", ctx.task.payload)

        return AgentTaskResult(
            succeeded=res.succeeded,
            summary=res.summary,
            data=res.data,
            subagent_outputs={res.subagent_id: res.data},
            error=res.error,
        )
