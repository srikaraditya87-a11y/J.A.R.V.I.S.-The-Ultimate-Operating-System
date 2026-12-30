from __future__ import annotations

from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult


class ThreatMonitorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="sec_threat_monitor",
            name="Threat Monitor",
            parent_domain=AgentDomain.SECURITY_PRIVACY,
            role="Scans recent audit logs for denied operations, escalations, and security anomalies.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        recent = await ctx.storage.audit.list_recent(limit=int(payload.get("limit", 100)))
        denied = [ev for ev in recent if ev.outcome == "denied"]
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Threat sweep: {len(denied)} denied event(s) in last {len(recent)} audit entries.",
            data={
                "scanned_events": len(recent),
                "denied_count": len(denied),
                "denied_actions": [ev.action for ev in denied[:10]],
            },
        )


class CredentialProtectionSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="sec_credential_protection",
            name="Credential Protection",
            parent_domain=AgentDomain.SECURITY_PRIVACY,
            role="Verifies CredentialVault encryption health and cipher suite status.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        ok, detail = await ctx.storage.vault.health_check()
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=ok,
            summary=detail,
            data={"vault_healthy": ok, "cipher_suite": ctx.storage.vault.cipher_suite},
        )


class PermissionEvaluatorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="sec_permission_evaluator",
            name="Permission Evaluator",
            parent_domain=AgentDomain.SECURITY_PRIVACY,
            role="Summarises pending owner approval gates.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        pending = await ctx.storage.approvals.list_pending()
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Pending approval gates: {len(pending)}.",
            data={"pending_count": len(pending)},
        )


class PolicyEnforcementSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="sec_policy_enforcement",
            name="Policy Enforcement",
            parent_domain=AgentDomain.SECURITY_PRIVACY,
            role="Activates Emergency Lockdown ('Protect the Core') and inspects lockdown status.",
            allowed_tools=("security.activate_lockdown",),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        if payload.get("action") == "activate_lockdown":
            out = await ctx.invoke_tool(
                "security.activate_lockdown",
                {"reason": str(payload.get("reason", "Manual security lockdown requested."))},
                resource="system:lockdown",
                subagent=self.descriptor,
            )
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary="Emergency lockdown activated; outbound connectors and elevated approvals frozen.",
                data=out,
            )
        state = await ctx.storage.settings.get_setting("security.lockdown_state", default={"active": False})
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Lockdown active={bool(state.get('active', False))}.",
            data={"lockdown_state": state},
        )


class SecurityAuditorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="sec_auditor",
            name="Security Auditor",
            parent_domain=AgentDomain.SECURITY_PRIVACY,
            role="Produces a consolidated local security perimeter overview.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary="Security perimeter posture compiled.",
            data={
                "threat_summary": payload.get("threat", {}),
                "vault_summary": payload.get("vault", {}),
                "lockdown_summary": payload.get("lockdown", {}),
            },
        )


class SecurityPrivacyAgent(BaseAgent):
    """AGENT 24 — Security and Privacy (5 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            ThreatMonitorSubagent(),
            CredentialProtectionSubagent(),
            PermissionEvaluatorSubagent(),
            PolicyEnforcementSubagent(),
            SecurityAuditorSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.SECURITY_PRIVACY,
            display_name="Security and Privacy Agent",
            role="Monitors audit threats, verifies vault encryption, enforces lockdown, and audits permissions.",
            default_routing=ModelRoutingProfile.BALANCED,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=("security.activate_lockdown",),
            memory_scopes=("session", "execution"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        action = str(ctx.task.payload.get("action", "perimeter"))
        if action == "activate_lockdown":
            res = await self.run_subagent(ctx, "sec_policy_enforcement", ctx.task.payload)
            return AgentTaskResult(
                succeeded=res.succeeded,
                summary=res.summary,
                data=res.data,
                subagent_outputs={res.subagent_id: res.data},
                error=res.error,
            )

        threat = await self.run_subagent(ctx, "sec_threat_monitor", ctx.task.payload)
        vault = await self.run_subagent(ctx, "sec_credential_protection", ctx.task.payload)
        perms = await self.run_subagent(ctx, "sec_permission_evaluator", ctx.task.payload)
        lockdown = await self.run_subagent(ctx, "sec_policy_enforcement", {})
        audit = await self.run_subagent(
            ctx,
            "sec_auditor",
            {"threat": threat.data, "vault": vault.data, "lockdown": lockdown.data},
        )
        return AgentTaskResult(
            succeeded=True,
            summary=f"{threat.summary} {vault.summary}",
            data={
                "threat": threat.data,
                "vault": vault.data,
                "permissions": perms.data,
                "lockdown": lockdown.data,
            },
            subagent_outputs={
                threat.subagent_id: threat.data,
                vault.subagent_id: vault.data,
                perms.subagent_id: perms.data,
                lockdown.subagent_id: lockdown.data,
                audit.subagent_id: audit.data,
            },
        )
