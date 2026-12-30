from __future__ import annotations

from typing import Any

from jarvis_contracts import AgentDescriptor, ApprovalCategory

from ..base import BaseAgent
from ..runtime import AgentRuntime
from .agent_09_finance import FinanceMarketsAgent
from .agent_10_sports import SportsIntelligenceAgent
from .agent_11_memory import MemoryKnowledgeAgent
from .agent_12_research import ResearchIntelligenceAgent
from .agent_13_scheduler import SchedulerRoutinesAgent
from .agent_14_wellbeing import WellbeingAccessibilityAgent
from .agent_15_interface_security import InterfaceSecurityAgent
from .agent_16_coding import CodingDevelopmentAgent
from .agent_17_computer_vision import ComputerVisionAgent


def register_default_tools_09_17(runtime: AgentRuntime) -> None:
    """Registers baseline permission-gated tools for Principal Agents 09–17."""
    if runtime.tools.get_tool("vision.capture_frame") is None:
        async def _capture_frame(args: dict[str, Any]) -> dict[str, Any]:
            return {"tool": "vision.capture_frame", "captured": True, "arguments": args}

        runtime.tools.register_tool(
            "vision.capture_frame",
            _capture_frame,
            description="Authorised single-frame camera capture (explicit owner approval required).",
            approval_category=ApprovalCategory.SENSITIVE_ACCESS,
            requires_network=False,
        )


async def register_agents_09_17(
    runtime: AgentRuntime,
    *,
    register_baseline_tools: bool = True,
) -> list[AgentDescriptor]:
    """Instantiates and registers Principal Agents 09 through 17 into AgentRuntime."""
    if register_baseline_tools:
        register_default_tools_09_17(runtime)

    agents: list[BaseAgent] = [
        FinanceMarketsAgent(),
        SportsIntelligenceAgent(),
        MemoryKnowledgeAgent(),
        ResearchIntelligenceAgent(),
        SchedulerRoutinesAgent(),
        WellbeingAccessibilityAgent(),
        InterfaceSecurityAgent(),
        CodingDevelopmentAgent(),
        ComputerVisionAgent(),
    ]
    descriptors: list[AgentDescriptor] = []
    for agent in agents:
        descriptors.append(await runtime.register_agent(agent))
    return descriptors
