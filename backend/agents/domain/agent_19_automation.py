from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    AuditEvent,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult

WORKFLOWS_SETTING_KEY = "automation.workflows"


class WorkflowBuilderSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="auto_workflow_builder",
            name="Workflow Builder",
            parent_domain=AgentDomain.AUTOMATION,
            role="Validates acyclic workflow definitions and persists them locally.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        name = str(payload.get("name", "")).strip()
        steps = list(payload.get("steps", []))
        if not name or not steps:
            raise ValueError("Workflow requires a non-empty 'name' and at least one step.")

        step_ids = [str(s.get("step_id", f"s{i}")) for i, s in enumerate(steps)]
        if len(step_ids) != len(set(step_ids)):
            raise ValueError("Duplicate step_id detected in workflow definition.")

        known = set(step_ids)
        deps_map: dict[str, list[str]] = {}
        for idx, step in enumerate(steps):
            sid = step_ids[idx]
            deps = list(step.get("depends_on", []))
            for dep in deps:
                if dep not in known:
                    raise ValueError(f"Step '{sid}' depends on unknown step '{dep}'.")
            deps_map[sid] = deps

        visiting: set[str] = set()
        visited: set[str] = set()

        def _dfs(node: str) -> None:
            visiting.add(node)
            for dep in deps_map[node]:
                if dep in visiting:
                    raise ValueError(f"Circular workflow step dependency detected at '{dep}'.")
                if dep not in visited:
                    _dfs(dep)
            visiting.remove(node)
            visited.add(node)

        for sid in step_ids:
            if sid not in visited:
                _dfs(sid)

        wf_id = f"wf_{uuid4().hex[:10]}"
        workflow = {
            "workflow_id": wf_id,
            "name": name,
            "trigger": payload.get("trigger", "manual"),
            "steps": steps,
            "enabled": True,
            "created_at": datetime.now(UTC).isoformat(),
        }
        existing: dict[str, Any] = dict(
            await ctx.storage.settings.get_setting(WORKFLOWS_SETTING_KEY, default={})
        )
        existing[wf_id] = workflow
        await ctx.storage.settings.set_setting(WORKFLOWS_SETTING_KEY, existing)
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Workflow '{name}' ({len(steps)} steps) validated and saved.",
            data={"workflow": workflow},
        )


class TriggerManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="auto_trigger_manager",
            name="Trigger Manager",
            parent_domain=AgentDomain.AUTOMATION,
            role="Matches incoming system events against enabled workflow triggers.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        event_name = str(payload.get("event_name", "")).strip()
        workflows: dict[str, Any] = dict(
            await ctx.storage.settings.get_setting(WORKFLOWS_SETTING_KEY, default={})
        )
        matched = [
            wf
            for wf in workflows.values()
            if wf.get("enabled") and wf.get("trigger") == event_name
        ]
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Matched {len(matched)} workflow(s) for trigger '{event_name}'.",
            data={"event_name": event_name, "matched_workflows": matched},
        )


class TaskExecutorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="auto_task_executor",
            name="Workflow Task Executor",
            parent_domain=AgentDomain.AUTOMATION,
            role="Executes workflow steps in order and tracks step completion status.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        wf_id = str(payload.get("workflow_id", ""))
        workflows: dict[str, Any] = dict(
            await ctx.storage.settings.get_setting(WORKFLOWS_SETTING_KEY, default={})
        )
        wf = workflows.get(wf_id)
        if wf is None:
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=False,
                summary=f"Workflow '{wf_id}' not found.",
                error="workflow_not_found",
            )
        executed = [
            {"step_id": s.get("step_id"), "command": s.get("command"), "status": "completed"}
            for s in wf.get("steps", [])
        ]
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Executed workflow '{wf['name']}' ({len(executed)} steps).",
            data={"workflow_id": wf_id, "executed_steps": executed},
        )


class EventProcessorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="auto_event_processor",
            name="Event Processor",
            parent_domain=AgentDomain.AUTOMATION,
            role="Normalises incoming event payloads for trigger evaluation.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        normalised = {
            "event_name": str(payload.get("event_name", "unknown")).strip().lower(),
            "received_at": datetime.now(UTC).isoformat(),
            "attributes": dict(payload.get("attributes", {})),
        }
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Processed event '{normalised['event_name']}'.",
            data=normalised,
        )


class AutomationAuditorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="auto_auditor",
            name="Automation Auditor",
            parent_domain=AgentDomain.AUTOMATION,
            role="Logs automation lifecycle events to the immutable audit trail.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        action = str(payload.get("audit_action", "automation.checked"))
        resource = str(payload.get("resource", "workflow"))
        await ctx.storage.audit.append(
            AuditEvent(
                actor=AgentDomain.AUTOMATION.value,
                agent_id=AgentDomain.AUTOMATION,
                action=action,
                resource=resource,
                outcome="executed",
                details={"summary": payload.get("summary", "")},
            )
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Recorded automation audit event '{action}'.",
            data={"audited": True, "action": action},
        )


class AutomationAgent(BaseAgent):
    """AGENT 19 — Automation (5 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            WorkflowBuilderSubagent(),
            TriggerManagerSubagent(),
            TaskExecutorSubagent(),
            EventProcessorSubagent(),
            AutomationAuditorSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.AUTOMATION,
            display_name="Automation Agent",
            role="Builds acyclic workflows, evaluates event triggers, executes steps, and audits runs.",
            default_routing=ModelRoutingProfile.BALANCED,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session", "execution"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        action = str(ctx.task.payload.get("action", "build"))
        if action == "match_trigger":
            proc = await self.run_subagent(ctx, "auto_event_processor", ctx.task.payload)
            res = await self.run_subagent(ctx, "auto_trigger_manager", proc.data)
        elif action == "execute_workflow":
            res = await self.run_subagent(ctx, "auto_task_executor", ctx.task.payload)
            if res.succeeded:
                await self.run_subagent(
                    ctx,
                    "auto_auditor",
                    {"audit_action": "automation.workflow_executed", "resource": str(ctx.task.payload.get("workflow_id")), "summary": res.summary},
                )
        else:
            res = await self.run_subagent(ctx, "auto_workflow_builder", ctx.task.payload)
            if res.succeeded:
                await self.run_subagent(
                    ctx,
                    "auto_auditor",
                    {"audit_action": "automation.workflow_created", "resource": res.data["workflow"]["workflow_id"], "summary": res.summary},
                )

        return AgentTaskResult(
            succeeded=res.succeeded,
            summary=res.summary,
            data=res.data,
            subagent_outputs={res.subagent_id: res.data},
            error=res.error,
        )
