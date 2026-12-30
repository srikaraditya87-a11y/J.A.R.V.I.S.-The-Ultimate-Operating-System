from __future__ import annotations

from typing import Any

from jarvis_contracts import AgentDescriptor

from ..base import BaseAgent
from ..runtime import AgentRuntime
from .agent_18_engineering import EngineeringSimulationAgent
from .agent_19_automation import AutomationAgent
from .agent_20_creative import CreativeIntelligenceAgent
from .agent_21_learning import LearningEducationAgent
from .agent_22_data_intelligence import DataIntelligenceAgent
from .agent_23_integrations import IntegrationManagementAgent
from .agent_24_security_privacy import SecurityPrivacyAgent
from .agent_25_media_utilities import MediaUtilitiesAgent
from .pack_01_08 import register_agents_01_08
from .pack_09_17 import register_agents_09_17


def register_default_tools_18_25(runtime: AgentRuntime) -> None:
    """Registers baseline tools for Principal Agents 18–25, including real lockdown activation."""
    if runtime.tools.get_tool("integrations.call_api") is None:
        async def _call_api(args: dict[str, Any]) -> dict[str, Any]:
            return {"tool": "integrations.call_api", "executed": True, "arguments": args}

        runtime.tools.register_tool(
            "integrations.call_api",
            _call_api,
            description="Dispatch verified API request through Universal Connector Gateway.",
            approval_category=None,
            requires_network=True,
        )

    if runtime.tools.get_tool("security.activate_lockdown") is None:
        async def _activate_lockdown(args: dict[str, Any]) -> dict[str, Any]:
            state = await runtime._security.lockdown.activate(
                actor="agent_24_security_privacy",
                reason=str(args.get("reason", "Emergency lockdown triggered via Agent 24.")),
            )
            return state.model_dump(mode="json")

        runtime.tools.register_tool(
            "security.activate_lockdown",
            _activate_lockdown,
            description="Engage Emergency Lockdown ('Protect the Core') via SecurityRuntime.",
            approval_category=None,
            requires_network=False,
        )

    if runtime.tools.get_tool("media.video_control") is None:
        async def _video_control(args: dict[str, Any]) -> dict[str, Any]:
            return {"tool": "media.video_control", "executed": True, "arguments": args}

        runtime.tools.register_tool(
            "media.video_control",
            _video_control,
            description="Control non-music video search and playback.",
            approval_category=None,
            requires_network=True,
        )


async def register_agents_18_25(
    runtime: AgentRuntime,
    *,
    music_controls_enabled: bool = False,
    register_baseline_tools: bool = True,
) -> list[AgentDescriptor]:
    """Instantiates and registers Principal Agents 18 through 25 into AgentRuntime."""
    if register_baseline_tools:
        register_default_tools_18_25(runtime)

    agents: list[BaseAgent] = [
        EngineeringSimulationAgent(),
        AutomationAgent(),
        CreativeIntelligenceAgent(),
        LearningEducationAgent(),
        DataIntelligenceAgent(),
        IntegrationManagementAgent(),
        SecurityPrivacyAgent(),
        MediaUtilitiesAgent(music_controls_enabled=music_controls_enabled),
    ]
    descriptors: list[AgentDescriptor] = []
    for agent in agents:
        descriptors.append(await runtime.register_agent(agent))
    return descriptors


async def register_all_25_agents(
    runtime: AgentRuntime,
    *,
    laptop_navigation_enabled: bool = False,
    music_controls_enabled: bool = False,
    register_baseline_tools: bool = True,
) -> list[AgentDescriptor]:
    """Registers the complete 25 Principal Agent registry (115 subagents) into AgentRuntime."""
    d1 = await register_agents_01_08(
        runtime,
        laptop_navigation_enabled=laptop_navigation_enabled,
        register_baseline_tools=register_baseline_tools,
    )
    d2 = await register_agents_09_17(
        runtime,
        register_baseline_tools=register_baseline_tools,
    )
    d3 = await register_agents_18_25(
        runtime,
        music_controls_enabled=music_controls_enabled,
        register_baseline_tools=register_baseline_tools,
    )
    return [*d1, *d2, *d3]
