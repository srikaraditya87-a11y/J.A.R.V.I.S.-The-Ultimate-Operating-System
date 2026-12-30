from __future__ import annotations

import re
from typing import Any
from uuid import UUID

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    DeckLayoutSnapshot,
    ModelRoutingProfile,
    SubagentDescriptor,
    VisualEnvironment,
    WorkspaceId,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class CommandDeckManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="ui_deck_manager",
            name="Command Deck Manager",
            parent_domain=AgentDomain.INTERFACE_SECURITY,
            role="Switches visual environments and workspaces while respecting manual layout locks.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        env = VisualEnvironment(str(payload.get("environment", VisualEnvironment.HOME_ARRIVAL.value)))
        workspace = WorkspaceId(str(payload.get("workspace", WorkspaceId.HOME.value)))
        is_automatic = bool(payload.get("automatic_adaptation", False))

        active_id = await ctx.storage.settings.get_setting("deck.active_layout_id")
        if active_id is not None:
            current = await ctx.storage.settings.get_layout(UUID(str(active_id)))
            if current is not None and current.manual_layout_locked and is_automatic:
                return SubagentResult(
                    subagent_id=self.descriptor.subagent_id,
                    succeeded=False,
                    summary="Automatic layout change skipped: manual layout lock is active.",
                    data={"manual_layout_locked": True, "layout_id": str(current.layout_id)},
                    error="manual_layout_locked",
                )

        await ctx.storage.settings.set_setting(
            "deck.active_state",
            {"environment": env.value, "workspace": workspace.value},
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Command Deck switched to {env.value} / {workspace.value}.",
            data={"environment": env.value, "workspace": workspace.value},
        )


class LayoutManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="ui_layout_manager",
            name="Layout Manager",
            parent_domain=AgentDomain.INTERFACE_SECURITY,
            role="Saves, versions, locks, and restores persistent DeckLayoutSnapshot records.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        if payload.get("action") == "load" and payload.get("layout_id"):
            snap = await ctx.storage.settings.get_layout(UUID(str(payload["layout_id"])))
            if snap is None:
                return SubagentResult(
                    subagent_id=self.descriptor.subagent_id,
                    succeeded=False,
                    summary="Requested layout not found.",
                    error="layout_not_found",
                )
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Loaded layout '{snap.name}' v{snap.version}.",
                data={"layout": snap.model_dump(mode="json")},
            )

        snap = DeckLayoutSnapshot(
            name=str(payload.get("name", "Custom Command Deck")),
            version=int(payload.get("version", 1)),
            environment=VisualEnvironment(
                str(payload.get("environment", VisualEnvironment.ENGINEERING_WORKSHOP.value))
            ),
            active_workspace=WorkspaceId(str(payload.get("workspace", WorkspaceId.HOME.value))),
            manual_layout_locked=bool(payload.get("manual_layout_locked", False)),
            snap_to_grid=bool(payload.get("snap_to_grid", True)),
            reduced_motion=bool(payload.get("reduced_motion", False)),
            high_contrast=bool(payload.get("high_contrast", False)),
        )
        await ctx.storage.settings.save_layout(snap)
        await ctx.storage.settings.set_setting("deck.active_layout_id", str(snap.layout_id))
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Saved layout '{snap.name}' (locked={snap.manual_layout_locked}).",
            data={"layout": snap.model_dump(mode="json")},
        )


class ThemeManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="ui_theme_manager",
            name="Theme Manager",
            parent_domain=AgentDomain.INTERFACE_SECURITY,
            role="Validates and persists pure-black geometric accent colour palettes.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        accent = str(payload.get("accent_hex", "#00D4FF")).strip()
        if not _HEX_COLOR_RE.match(accent):
            raise ValueError(f"Invalid hex colour '{accent}'; expected #RRGGBB.")
        theme = {
            "background_hex": "#000000",
            "accent_hex": accent.upper(),
            "illumination": float(payload.get("illumination", 0.75)),
        }
        await ctx.storage.settings.set_setting("deck.theme", theme)
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Command Deck accent updated to {theme['accent_hex']}.",
            data={"theme": theme},
        )


class PermissionManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="ui_permission_manager",
            name="Permission Manager",
            parent_domain=AgentDomain.INTERFACE_SECURITY,
            role="Surfaces pending approval requests for owner inspection on the HUD.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        pending = await ctx.storage.approvals.list_pending()
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"{len(pending)} pending approval request(s).",
            data={"pending_approvals": [a.model_dump(mode="json") for a in pending]},
        )


class AuditMonitorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="ui_audit_monitor",
            name="Audit Monitor",
            parent_domain=AgentDomain.INTERFACE_SECURITY,
            role="Retrieves recent immutable audit trail records for the Security HUD.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        limit = int(payload.get("limit", 25))
        events = await ctx.storage.audit.list_recent(limit=limit)
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Retrieved {len(events)} recent audit event(s).",
            data={"audit_events": [e.model_dump(mode="json") for e in events]},
        )


class InterfaceSecurityAgent(BaseAgent):
    """AGENT 15 — Interface and Security Presentation (5 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            CommandDeckManagerSubagent(),
            LayoutManagerSubagent(),
            ThemeManagerSubagent(),
            PermissionManagerSubagent(),
            AuditMonitorSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.INTERFACE_SECURITY,
            display_name="Interface and Security Presentation Agent",
            role="Manages Command Deck environments, versioned layouts, manual locks, themes, approvals, and audit views.",
            default_routing=ModelRoutingProfile.FAST,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session", "preference"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        action = str(ctx.task.payload.get("action", "switch_deck"))
        if action in {"save_layout", "load"}:
            res = await self.run_subagent(ctx, "ui_layout_manager", ctx.task.payload)
        elif action == "set_theme":
            res = await self.run_subagent(ctx, "ui_theme_manager", ctx.task.payload)
        elif action == "pending_approvals":
            res = await self.run_subagent(ctx, "ui_permission_manager", ctx.task.payload)
        elif action == "audit_tail":
            res = await self.run_subagent(ctx, "ui_audit_monitor", ctx.task.payload)
        else:
            res = await self.run_subagent(ctx, "ui_deck_manager", ctx.task.payload)

        return AgentTaskResult(
            succeeded=res.succeeded,
            summary=res.summary,
            data=res.data,
            subagent_outputs={res.subagent_id: res.data},
            error=res.error,
        )
