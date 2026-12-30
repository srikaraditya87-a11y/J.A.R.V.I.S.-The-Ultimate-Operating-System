from __future__ import annotations

import os
import platform
from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    LaptopNavigationSession,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult


class WindowsControllerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="sys_windows_controller",
            name="Windows Controller",
            parent_domain=AgentDomain.SYSTEM_CONTROL,
            role="Handles OS volume, mute, screenshots, and window operations via approved tools.",
            allowed_tools=("system.set_volume", "system.capture_screenshot", "system.window_action"),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        action = str(payload.get("action", "status"))
        if action == "set_volume":
            level = int(payload.get("level_pct", 50))
            if not (0 <= level <= 100):
                raise ValueError("Volume level_pct must be between 0 and 100.")
            out = await ctx.invoke_tool(
                "system.set_volume",
                {"level_pct": level, "mute": bool(payload.get("mute", False))},
                resource="os:audio",
                subagent=self.descriptor,
            )
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"System volume set to {level}%.",
                data=out,
            )
        if action == "screenshot":
            out = await ctx.invoke_tool(
                "system.capture_screenshot",
                {"region": payload.get("region", "full")},
                resource="os:display",
                subagent=self.descriptor,
            )
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary="Screenshot captured.",
                data=out,
            )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"OS controller ready on {platform.system()} {platform.release()}.",
            data={"os": platform.system(), "release": platform.release()},
        )


class ApplicationManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="sys_application_manager",
            name="Application Manager",
            parent_domain=AgentDomain.SYSTEM_CONTROL,
            role="Launches and inspects approved desktop applications.",
            allowed_tools=("system.launch_app",),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        app_name = str(payload.get("app_name", "")).strip()
        if not app_name:
            raise ValueError("app_name is required for ApplicationManagerSubagent.")
        out = await ctx.invoke_tool(
            "system.launch_app",
            {"app_name": app_name, "args": list(payload.get("args", []))},
            resource=f"app:{app_name}",
            subagent=self.descriptor,
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Launch requested for '{app_name}'.",
            data=out,
        )


class ProcessManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="sys_process_manager",
            name="Process Manager",
            parent_domain=AgentDomain.SYSTEM_CONTROL,
            role="Inspects current runtime process info and approval-gated process control.",
            allowed_tools=("system.terminate_process",),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        if payload.get("action") == "terminate":
            pid = int(payload["pid"])
            out = await ctx.invoke_tool(
                "system.terminate_process",
                {"pid": pid},
                resource=f"pid:{pid}",
                subagent=self.descriptor,
            )
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Process {pid} terminated.",
                data=out,
            )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary="Reported current backend process identity.",
            data={"pid": os.getpid(), "cwd": os.getcwd()},
        )


class DeviceControllerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="sys_device_controller",
            name="Device Controller",
            parent_domain=AgentDomain.SYSTEM_CONTROL,
            role="Reports local host device capabilities and hardware context.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary="Host device profile gathered.",
            data={
                "machine": platform.machine(),
                "processor": platform.processor() or "unknown",
                "node": platform.node(),
                "python_version": platform.python_version(),
            },
        )


class SessionManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="sys_session_manager",
            name="Session Manager",
            parent_domain=AgentDomain.SYSTEM_CONTROL,
            role="Handles Clean Slate checkpoints and session lifecycle.",
            allowed_tools=("system.clean_slate",),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        if payload.get("action") == "clean_slate":
            out = await ctx.invoke_tool(
                "system.clean_slate",
                {"flush_temp": True},
                resource="session:all",
                subagent=self.descriptor,
            )
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary="Clean Slate checkpoint executed.",
                data=out,
            )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary="Session state nominal.",
            data={"session_status": "active"},
        )


class SystemControlAgent(BaseAgent):
    """AGENT 02 — System Control (5 subagents). Respects ON_HOLD Laptop Navigation Mode."""

    def __init__(self, *, laptop_navigation_enabled: bool = False) -> None:
        self._laptop_navigation_enabled = laptop_navigation_enabled
        subs: list[BaseSubagent] = [
            WindowsControllerSubagent(),
            ApplicationManagerSubagent(),
            ProcessManagerSubagent(),
            DeviceControllerSubagent(),
            SessionManagerSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.SYSTEM_CONTROL,
            display_name="System Control Agent",
            role="Manages OS volume, apps, windows, processes, devices, and session checkpoints.",
            default_routing=ModelRoutingProfile.FAST,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(
                "system.set_volume",
                "system.capture_screenshot",
                "system.window_action",
                "system.launch_app",
                "system.terminate_process",
                "system.clean_slate",
            ),
            memory_scopes=("session", "execution"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        # Section 9.6: Laptop Navigation Mode is strictly ON HOLD until enabled
        lower_req = ctx.task.request_text.lower()
        if "use my laptop" in lower_req or ctx.task.payload.get("action") == "laptop_navigation":
            if not self._laptop_navigation_enabled:
                reserved = LaptopNavigationSession()
                return AgentTaskResult(
                    succeeded=False,
                    summary="Laptop Navigation Mode ('use my laptop') is currently ON HOLD by configuration.",
                    data=reserved.model_dump(mode="json"),
                    error="feature_on_hold",
                )

        action = str(ctx.task.payload.get("action", "device_status"))
        if action in {"set_volume", "screenshot"}:
            res = await self.run_subagent(ctx, "sys_windows_controller", ctx.task.payload)
        elif action == "launch_app":
            res = await self.run_subagent(ctx, "sys_application_manager", ctx.task.payload)
        elif action in {"process_info", "terminate"}:
            res = await self.run_subagent(ctx, "sys_process_manager", ctx.task.payload)
        elif action == "clean_slate":
            res = await self.run_subagent(ctx, "sys_session_manager", ctx.task.payload)
        else:
            res = await self.run_subagent(ctx, "sys_device_controller", ctx.task.payload)

        return AgentTaskResult(
            succeeded=res.succeeded,
            summary=res.summary,
            data=res.data,
            subagent_outputs={res.subagent_id: res.data},
            error=res.error,
        )
