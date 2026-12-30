from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ConnectorStatus,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult

CONNECTOR_REGISTRY_SETTING_KEY = "integrations.connector_registry"


class ConnectorRegistrySubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="int_connector_registry",
            name="Connector Registry",
            parent_domain=AgentDomain.INTEGRATIONS,
            role="Tracks all connectors across the 9-stage ConnectorStatus lifecycle with honest read/write flags.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        registry: dict[str, Any] = dict(
            await ctx.storage.settings.get_setting(CONNECTOR_REGISTRY_SETTING_KEY, default={})
        )
        action = str(payload.get("action", "list"))

        if action == "register":
            cid = str(payload["connector_id"]).strip()
            caps = [str(c).lower() for c in payload.get("capabilities", ["read"])]
            status = ConnectorStatus(str(payload.get("status", ConnectorStatus.PLANNED.value)))

            if status == ConnectorStatus.WRITE_TESTED and "write" not in caps:
                raise ValueError(
                    f"Read-only connector '{cid}' cannot be represented with status 'write_tested'."
                )

            entry = {
                "connector_id": cid,
                "display_name": str(payload.get("display_name", cid)),
                "status": status.value,
                "capabilities": caps,
                "updated_at": datetime.now(UTC).isoformat(),
            }
            registry[cid] = entry
            await ctx.storage.settings.set_setting(CONNECTOR_REGISTRY_SETTING_KEY, registry)
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Registered connector '{cid}' ({status.value}, caps={caps}).",
                data={"connector": entry},
            )

        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Loaded {len(registry)} registered connector(s).",
            data={"connectors": list(registry.values())},
        )


class OAuthManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="int_oauth_manager",
            name="OAuth Manager",
            parent_domain=AgentDomain.INTEGRATIONS,
            role="Tracks OAuth2 scope declarations and auth-configuration state.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        cid = str(payload.get("connector_id", "unknown"))
        scopes = list(payload.get("scopes", []))
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Prepared OAuth scope manifest for '{cid}' ({len(scopes)} scopes).",
            data={"connector_id": cid, "scopes": scopes, "status": ConnectorStatus.AUTH_CONFIGURED.value},
        )


class APIExecutorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="int_api_executor",
            name="API Executor",
            parent_domain=AgentDomain.INTEGRATIONS,
            role="Validates connector read/write capability flags before dispatching external API requests.",
            allowed_tools=("integrations.call_api",),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        cid = str(payload.get("connector_id", "")).strip()
        operation = str(payload.get("operation", "read")).lower()
        registry: dict[str, Any] = dict(
            await ctx.storage.settings.get_setting(CONNECTOR_REGISTRY_SETTING_KEY, default={})
        )
        entry = registry.get(cid)
        if entry is None:
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=False,
                summary=f"Connector '{cid}' is not registered.",
                error="connector_not_found",
            )
        if operation == "write" and "write" not in entry.get("capabilities", []):
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=False,
                summary=f"Connector '{cid}' is read-only; write operation blocked.",
                error="connector_read_only",
            )
        out = await ctx.invoke_tool(
            "integrations.call_api",
            {"connector_id": cid, "operation": operation, "endpoint": payload.get("endpoint", "/")},
            resource=f"connector:{cid}",
            subagent=self.descriptor,
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Executed {operation} call on connector '{cid}'.",
            data=out,
        )


class TokenManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="int_token_manager",
            name="Token Manager",
            parent_domain=AgentDomain.INTEGRATIONS,
            role="Stores and revokes connector API keys/tokens exclusively inside the encrypted CredentialVault.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        cid = str(payload["connector_id"]).strip()
        op = str(payload.get("token_op", "store")).lower()
        vault_key_id = f"vlt_conn_{cid}"

        if op == "revoke":
            deleted = await ctx.storage.vault.delete_secret(vault_key_id)
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Revoked vaulted token for '{cid}' (existed={deleted}).",
                data={"connector_id": cid, "revoked": deleted, "status": ConnectorStatus.REVOKED.value},
            )

        secret_value = str(payload.get("secret_value", "")).strip()
        if not secret_value:
            raise ValueError("secret_value is required to store a connector credential.")

        meta = await ctx.storage.vault.store_secret(
            label=f"connector:{cid}",
            secret_value=secret_value,
            vault_key_id=vault_key_id,
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Encrypted credential stored for '{cid}' under '{meta.vault_key_id}'.",
            data={
                "connector_id": cid,
                "vault_key_id": meta.vault_key_id,
                "cipher_suite": meta.cipher_suite,
            },
        )


class IntegrationHealthMonitorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="int_health_monitor",
            name="Integration Health Monitor",
            parent_domain=AgentDomain.INTEGRATIONS,
            role="Summarises connector verification stages across the registry.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        registry: dict[str, Any] = dict(
            await ctx.storage.settings.get_setting(CONNECTOR_REGISTRY_SETTING_KEY, default={})
        )
        counts: dict[str, int] = {}
        for entry in registry.values():
            st = str(entry.get("status", "planned"))
            counts[st] = counts.get(st, 0) + 1
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Connector health summary across {len(registry)} connector(s).",
            data={"total": len(registry), "by_status": counts},
        )


class IntegrationManagementAgent(BaseAgent):
    """AGENT 23 — Integration Management (5 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            ConnectorRegistrySubagent(),
            OAuthManagerSubagent(),
            APIExecutorSubagent(),
            TokenManagerSubagent(),
            IntegrationHealthMonitorSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.INTEGRATIONS,
            display_name="Integration Management Agent",
            role="Manages the 9-stage connector registry, OAuth scopes, vaulted credentials, and API execution.",
            default_routing=ModelRoutingProfile.BALANCED,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=("integrations.call_api",),
            memory_scopes=("session", "execution"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        action = str(ctx.task.payload.get("action", "health"))
        if action in {"register", "list"}:
            res = await self.run_subagent(ctx, "int_connector_registry", ctx.task.payload)
        elif action == "oauth":
            res = await self.run_subagent(ctx, "int_oauth_manager", ctx.task.payload)
        elif action == "call_api":
            res = await self.run_subagent(ctx, "int_api_executor", ctx.task.payload)
        elif action == "token":
            res = await self.run_subagent(ctx, "int_token_manager", ctx.task.payload)
        else:
            res = await self.run_subagent(ctx, "int_health_monitor", ctx.task.payload)

        return AgentTaskResult(
            succeeded=res.succeeded,
            summary=res.summary,
            data=res.data,
            subagent_outputs={res.subagent_id: res.data},
            error=res.error,
        )
