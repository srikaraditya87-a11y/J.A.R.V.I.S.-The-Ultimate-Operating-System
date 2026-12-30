from __future__ import annotations

from typing import Any

from jarvis_contracts import AgentDescriptor, ApprovalCategory

from ..base import BaseAgent
from ..runtime import AgentRuntime
from .agent_01_orchestrator import CentralOrchestratorAgent
from .agent_02_system_control import SystemControlAgent
from .agent_03_diagnostics import DiagnosticsAgent
from .agent_04_web_browser import WebBrowserAgent
from .agent_05_navigation import NavigationAgent
from .agent_06_communications import CommunicationsAgent
from .agent_07_news import NewsIntelligenceAgent
from .agent_08_weather import WeatherEnvironmentAgent


def register_default_tools_01_08(runtime: AgentRuntime) -> None:
    """Registers baseline local & approval-gated tools for Principal Agents 01–08."""
    defaults: list[tuple[str, Any, str, ApprovalCategory | None, bool]] = [
        (
            "system.set_volume",
            _noop_tool("system.set_volume"),
            "Set system audio volume percentage or mute.",
            None,
            False,
        ),
        (
            "system.capture_screenshot",
            _noop_tool("system.capture_screenshot"),
            "Capture desktop screenshot via Windows companion.",
            None,
            False,
        ),
        (
            "system.window_action",
            _noop_tool("system.window_action"),
            "Manage active desktop windows.",
            None,
            False,
        ),
        (
            "system.launch_app",
            _noop_tool("system.launch_app"),
            "Launch an approved local desktop application.",
            None,
            False,
        ),
        (
            "system.terminate_process",
            _noop_tool("system.terminate_process"),
            "Terminate a running host process (approval required).",
            ApprovalCategory.PRIVILEGED_OP,
            False,
        ),
        (
            "system.clean_slate",
            _noop_tool("system.clean_slate"),
            "Run Clean Slate checkpoint and session reset (approval required).",
            ApprovalCategory.PRIVILEGED_OP,
            False,
        ),
        (
            "browser.navigate",
            _noop_tool("browser.navigate"),
            "Navigate Playwright browser workspace to a validated HTTP(S) URL.",
            None,
            True,
        ),
        (
            "browser.search",
            _noop_tool("browser.search"),
            "Run structured web search via verified provider.",
            None,
            True,
        ),
        (
            "browser.automate",
            _noop_tool("browser.automate"),
            "Execute structured Playwright automation steps.",
            ApprovalCategory.PRIVILEGED_OP,
            True,
        ),
        (
            "browser.download",
            _noop_tool("browser.download"),
            "Download an authorised file from a validated URL.",
            ApprovalCategory.OVERWRITE_FILE,
            True,
        ),
        (
            "comms.dispatch_message",
            _noop_tool("comms.dispatch_message"),
            "Send an outbound email or message (strictly owner approval-gated).",
            ApprovalCategory.SEND_MESSAGE,
            True,
        ),
    ]
    for name, handler, desc, category, needs_net in defaults:
        if runtime.tools.get_tool(name) is None:
            runtime.tools.register_tool(
                name,
                handler,
                description=desc,
                approval_category=category,
                requires_network=needs_net,
            )


def _noop_tool(tool_name: str) -> Any:
    async def _handler(args: dict[str, Any]) -> dict[str, Any]:
        return {"tool": tool_name, "executed": True, "arguments": args}

    return _handler


async def register_agents_01_08(
    runtime: AgentRuntime,
    *,
    laptop_navigation_enabled: bool = False,
    register_baseline_tools: bool = True,
) -> list[AgentDescriptor]:
    """Instantiates and registers Principal Agents 01 through 08 into AgentRuntime."""
    if register_baseline_tools:
        register_default_tools_01_08(runtime)

    agents: list[BaseAgent] = [
        CentralOrchestratorAgent(),
        SystemControlAgent(laptop_navigation_enabled=laptop_navigation_enabled),
        DiagnosticsAgent(),
        WebBrowserAgent(),
        NavigationAgent(),
        CommunicationsAgent(),
        NewsIntelligenceAgent(),
        WeatherEnvironmentAgent(),
    ]
    descriptors: list[AgentDescriptor] = []
    for agent in agents:
        descriptors.append(await runtime.register_agent(agent))
    return descriptors
