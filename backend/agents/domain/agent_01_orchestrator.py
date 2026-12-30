from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from backend.orchestrator import ModelMessage, ModelRequest

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult


@dataclass(frozen=True)
class _IntentRule:
    domain: AgentDomain
    profile: ModelRoutingProfile
    pattern: re.Pattern[str]


# Deterministic zero-latency intent classifier covering all 25 Principal Agent domains.
_INTENT_RULES: tuple[_IntentRule, ...] = (
    _IntentRule(
        AgentDomain.DIAGNOSTICS,
        ModelRoutingProfile.FAST,
        re.compile(
            r"\b(diagnostic|diagnostics|cpu|gpu|ram|memory\s+usage|storage|disk|battery|network\s+health|vitals|overheat)\b",
            re.IGNORECASE,
        ),
    ),
    _IntentRule(
        AgentDomain.SYSTEM_CONTROL,
        ModelRoutingProfile.FAST,
        re.compile(
            r"\b(volume|mute|unmute|screenshot|open\s+app|launch|close\s+window|clean\s+slate|use\s+my\s+laptop|process\s+list)\b",
            re.IGNORECASE,
        ),
    ),
    _IntentRule(
        AgentDomain.WEATHER,
        ModelRoutingProfile.FAST,
        re.compile(r"\b(weather|forecast|rain|temperature|aqi|air\s+quality|humidity|storm)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.NEWS,
        ModelRoutingProfile.FAST,
        re.compile(r"\b(news|headline|bbc|breaking|current\s+affairs|world\s+update)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.NAVIGATION,
        ModelRoutingProfile.FAST,
        re.compile(r"\b(route|directions|navigate|plot\s+a\s+course|maps|distance\s+to|eta\s+to)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.COMMUNICATIONS,
        ModelRoutingProfile.BALANCED,
        re.compile(r"\b(email|gmail|message|draft\s+to|patch\s+.*through|contact|notify)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.WEB_BROWSER,
        ModelRoutingProfile.BALANCED,
        re.compile(r"\b(browse|open\s+url|website|webpage|download\s+from|playwright|search\s+web)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.FINANCE,
        ModelRoutingProfile.BALANCED,
        re.compile(r"\b(stock|nifty|sensex|bitcoin|btc|crypto|market|expense|spent|budget|portfolio)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.SPORTS,
        ModelRoutingProfile.FAST,
        re.compile(r"\b(cricket|football|ipl|premier\s+league|champions\s+league|portugal|formula\s+1|f1|tennis|score)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.MEMORY,
        ModelRoutingProfile.FAST,
        re.compile(r"\b(remember|archive\s+this|idea\s+bank|capture\s+idea|preferences|recall\s+memory)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.RESEARCH,
        ModelRoutingProfile.ADVANCED,
        re.compile(r"\b(research|dossier|cross-reference|overnight|citations|deep\s+dive|literature\s+review)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.SCHEDULER,
        ModelRoutingProfile.FAST,
        re.compile(r"\b(calendar|schedule|remind\s+me|timer|alarm|morning\s+briefing|routine)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.WELLBEING,
        ModelRoutingProfile.FAST,
        re.compile(r"\b(break\s+reminder|ergonomic|accessibility|well-being|tone\s+pulse|focus\s+check)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.INTERFACE_SECURITY,
        ModelRoutingProfile.FAST,
        re.compile(r"\b(command\s+deck|layout|theme|night\s+environment|accent\s+colour|clear\s+the\s+table)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.CODING,
        ModelRoutingProfile.ADVANCED,
        re.compile(r"\b(code|python|typescript|debug|refactor|unit\s+test|git|github|repository|bug)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.COMPUTER_VISION,
        ModelRoutingProfile.BALANCED,
        re.compile(r"\b(camera|ocr|reconstruct\s+the\s+scene|image\s+analysis|scan\s+document|diagram\s+read)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.ENGINEERING,
        ModelRoutingProfile.ADVANCED,
        re.compile(r"\b(schematic|cad|exploded\s+view|simulation|circuit|mechanical|3d\s+model|physics)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.AUTOMATION,
        ModelRoutingProfile.BALANCED,
        re.compile(r"\b(workflow|automate|trigger\s+rule|cron|macro\s+chain)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.CREATIVE,
        ModelRoutingProfile.BALANCED,
        re.compile(r"\b(design\s+asset|3d\s+asset|animation\s+plan|visual\s+concept|wireframe)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.LEARNING,
        ModelRoutingProfile.BALANCED,
        re.compile(r"\b(explain|study\s+plan|practice\s+questions|teach\s+me|flashcard|concept)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.DATA_INTELLIGENCE,
        ModelRoutingProfile.ADVANCED,
        re.compile(r"\b(dataset|csv|statistics|chart|anomaly|show\s+me\s+the\s+pattern|clean\s+data)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.INTEGRATIONS,
        ModelRoutingProfile.BALANCED,
        re.compile(r"\b(connector|oauth|integration\s+health|api\s+token|webhook)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.SECURITY_PRIVACY,
        ModelRoutingProfile.BALANCED,
        re.compile(r"\b(lockdown|protect\s+the\s+core|perimeter|audit\s+log|permission|security\s+check)\b", re.IGNORECASE),
    ),
    _IntentRule(
        AgentDomain.MEDIA_UTILITIES,
        ModelRoutingProfile.FAST,
        re.compile(r"\b(youtube|video\s+playback|media\s+workspace|pause\s+video)\b", re.IGNORECASE),
    ),
)


class IntentClassifierSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="orch_intent_classifier",
            name="Intent Classifier",
            parent_domain=AgentDomain.ORCHESTRATOR,
            role="Zero-latency rule-based intent classification with DynamicModelRouter fallback.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        text = str(payload.get("text") or ctx.task.request_text)
        matches: list[tuple[AgentDomain, ModelRoutingProfile]] = []
        for rule in _INTENT_RULES:
            if rule.pattern.search(text):
                matches.append((rule.domain, rule.profile))

        if matches:
            primary_domain, primary_profile = matches[0]
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Deterministically classified intent -> {primary_domain.value}.",
                data={
                    "target_agent": primary_domain.value,
                    "secondary_agents": [d.value for d, _ in matches[1:]],
                    "routing_profile": primary_profile.value,
                    "method": "deterministic_rules",
                    "confidence": 0.92 if len(matches) == 1 else 0.78,
                    "ambiguous": False,
                },
            )

        # Fallback to DynamicModelRouter when prompt is ambiguous and a router is wired
        if ctx.router is not None:
            domain_list = ", ".join(d.value for d in AgentDomain)
            req = ModelRequest(
                task_id=ctx.task.task_id,
                agent_id=AgentDomain.ORCHESTRATOR,
                profile=ModelRoutingProfile.FAST,
                messages=[
                    ModelMessage(
                        role="system",
                        content=(
                            "Classify the user request into ONE agent domain ID from: "
                            f"{domain_list}. Reply with only the agent_id."
                        ),
                    ),
                    ModelMessage(role="user", content=text),
                ],
                max_output_tokens=48,
                temperature=0.0,
            )
            try:
                res = await ctx.router.route_and_generate(req)
                raw = res.content.strip()
                resolved = next(
                    (d for d in AgentDomain if d.value in raw),
                    AgentDomain.ORCHESTRATOR,
                )
                return SubagentResult(
                    subagent_id=self.descriptor.subagent_id,
                    succeeded=True,
                    summary=f"Model-routed ambiguous intent -> {resolved.value}.",
                    data={
                        "target_agent": resolved.value,
                        "secondary_agents": [],
                        "routing_profile": ModelRoutingProfile.BALANCED.value,
                        "method": "model_router_fallback",
                        "model_used": f"{res.provider}:{res.model_name}",
                        "confidence": 0.70,
                        "ambiguous": True,
                    },
                )
            except Exception as exc:
                return SubagentResult(
                    subagent_id=self.descriptor.subagent_id,
                    succeeded=True,
                    summary="Fallback router unavailable; retaining Central Orchestrator.",
                    data={
                        "target_agent": AgentDomain.ORCHESTRATOR.value,
                        "secondary_agents": [],
                        "routing_profile": ModelRoutingProfile.BALANCED.value,
                        "method": "default_fallback",
                        "confidence": 0.40,
                        "ambiguous": True,
                        "router_error": str(exc),
                    },
                )

        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary="No deterministic match and no router attached; retaining Orchestrator.",
            data={
                "target_agent": AgentDomain.ORCHESTRATOR.value,
                "secondary_agents": [],
                "routing_profile": ModelRoutingProfile.BALANCED.value,
                "method": "default_fallback",
                "confidence": 0.40,
                "ambiguous": True,
            },
        )


class TaskPlannerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="orch_task_planner",
            name="Task Planner",
            parent_domain=AgentDomain.ORCHESTRATOR,
            role="Decomposes user requests into ordered agent execution steps.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        primary = str(payload.get("target_agent", AgentDomain.ORCHESTRATOR.value))
        secondary = list(payload.get("secondary_agents", []))
        steps = [
            {
                "step": 1,
                "agent": primary,
                "action": "primary_execution",
                "request": ctx.task.request_text,
            }
        ]
        for idx, sec_agent in enumerate(secondary, start=2):
            steps.append(
                {
                    "step": idx,
                    "agent": sec_agent,
                    "action": "supporting_execution",
                    "request": ctx.task.request_text,
                }
            )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Planned {len(steps)} step(s) starting with {primary}.",
            data={"steps": steps},
        )


class ModelRouterSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="orch_model_router",
            name="Model Router Coordinator",
            parent_domain=AgentDomain.ORCHESTRATOR,
            role="Selects the optimal routing profile for the planned execution.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        profile = str(payload.get("routing_profile", ModelRoutingProfile.BALANCED.value))
        available_models = (
            [m.spec_id for m in ctx.router.list_models()] if ctx.router is not None else []
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Selected routing profile '{profile}'.",
            data={"routing_profile": profile, "registered_models": available_models},
        )


class AgentCoordinatorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="orch_agent_coordinator",
            name="Agent Coordinator",
            parent_domain=AgentDomain.ORCHESTRATOR,
            role="Delegates planned steps to registered Principal Agents via AgentRuntime.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        steps = list(payload.get("steps", []))
        auto_delegate = bool(payload.get("auto_delegate", True))
        delegated_results: dict[str, Any] = {}
        unregistered: list[str] = []

        if not auto_delegate:
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary="Plan created (auto_delegate disabled).",
                data={"delegated_results": {}, "unregistered_agents": []},
            )

        for step in steps:
            target = AgentDomain(step["agent"])
            if target == AgentDomain.ORCHESTRATOR:
                continue
            try:
                child_payload = dict(ctx.task.payload.get("delegate_payload", {}))
                child_res = await ctx.collaborate(
                    target,
                    str(step["request"]),
                    payload=child_payload,
                )
                delegated_results[target.value] = {
                    "succeeded": child_res.succeeded,
                    "summary": child_res.summary,
                    "data": child_res.data,
                    "requires_approval": child_res.requires_approval,
                    "approval_id": str(child_res.approval_id) if child_res.approval_id else None,
                    "error": child_res.error,
                }
            except KeyError:
                unregistered.append(target.value)

        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Coordinated {len(delegated_results)} specialist agent(s).",
            data={
                "delegated_results": delegated_results,
                "unregistered_agents": unregistered,
            },
        )


class ExecutionSupervisorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="orch_execution_supervisor",
            name="Execution Supervisor",
            parent_domain=AgentDomain.ORCHESTRATOR,
            role="Verifies specialist outputs and consolidates final completion status.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        delegated = dict(payload.get("delegated_results", {}))
        unregistered = list(payload.get("unregistered_agents", []))
        failures = [k for k, v in delegated.items() if not v.get("succeeded")]
        approvals = [k for k, v in delegated.items() if v.get("requires_approval")]

        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=len(failures) == 0,
            summary=(
                "All delegated specialists succeeded."
                if not failures
                else f"Delegated issues in: {', '.join(failures)}."
            ),
            data={
                "verified_count": len(delegated) - len(failures),
                "failed_agents": failures,
                "pending_approval_agents": approvals,
                "unregistered_agents": unregistered,
            },
        )


class CentralOrchestratorAgent(BaseAgent):
    """AGENT 01 — Central Orchestrator (5 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            IntentClassifierSubagent(),
            TaskPlannerSubagent(),
            ModelRouterSubagent(),
            AgentCoordinatorSubagent(),
            ExecutionSupervisorSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.ORCHESTRATOR,
            display_name="Central Orchestrator",
            role="Interprets requests, plans multi-agent workflows, routes models, and verifies outcomes.",
            default_routing=ModelRoutingProfile.BALANCED,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session", "project", "preference", "execution"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        await ctx.report_progress(15.0, ["orch_intent_classifier"])
        intent = await self.run_subagent(ctx, "orch_intent_classifier", {"text": ctx.task.request_text})

        await ctx.report_progress(35.0, ["orch_task_planner", "orch_model_router"])
        plan = await self.run_subagent(ctx, "orch_task_planner", intent.data)
        route_info = await self.run_subagent(ctx, "orch_model_router", intent.data)

        await ctx.report_progress(65.0, ["orch_agent_coordinator"])
        coord = await self.run_subagent(
            ctx,
            "orch_agent_coordinator",
            {
                "steps": plan.data["steps"],
                "auto_delegate": ctx.task.payload.get("auto_delegate", True),
            },
        )

        await ctx.report_progress(90.0, ["orch_execution_supervisor"])
        sup = await self.run_subagent(ctx, "orch_execution_supervisor", coord.data)

        return AgentTaskResult(
            succeeded=sup.succeeded,
            summary=f"Orchestrated '{intent.data['target_agent']}' ({intent.data['method']}): {sup.summary}",
            data={
                "intent": intent.data,
                "plan": plan.data,
                "routing": route_info.data,
                "coordination": coord.data,
                "supervision": sup.data,
            },
            subagent_outputs={
                intent.subagent_id: intent.data,
                plan.subagent_id: plan.data,
                route_info.subagent_id: route_info.data,
                coord.subagent_id: coord.data,
                sup.subagent_id: sup.data,
            },
            model_used=intent.data.get("model_used"),
            error=None if sup.succeeded else sup.summary,
        )
