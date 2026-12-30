"""Layer 4: 25-Agent Execution Framework, Principal Agents & 9-State Persistent Task Machine.

Dependency rule: May ONLY import stdlib, third-party libs, jarvis_contracts (Layer 0),
backend.kernel (Layer 0), backend.storage (Layer 1), backend.bus (Layer 2),
backend.security (Layer 2), backend.orchestrator (Layer 3), and backend.agents.*
"""

from __future__ import annotations

from jarvis_contracts import KernelLayer

from backend.bus import EventBus
from backend.kernel import JarvisKernel, ServiceDescriptor
from backend.orchestrator import DynamicModelRouter
from backend.security import SecurityRuntime
from backend.storage import StorageContainer

from .base import (
    AgentExecutionContext,
    AgentTaskResult,
    AgentToolRegistry,
    ApprovalRequiredError,
    BaseAgent,
    BaseSubagent,
    RegisteredTool,
    SubagentResult,
    ToolAuthorizationError,
)
from .domain import (
    AutomationAgent,
    CentralOrchestratorAgent,
    CodingDevelopmentAgent,
    CommunicationsAgent,
    ComputerVisionAgent,
    CreativeIntelligenceAgent,
    DataIntelligenceAgent,
    DiagnosticsAgent,
    EngineeringSimulationAgent,
    FinanceMarketsAgent,
    IntegrationManagementAgent,
    InterfaceSecurityAgent,
    LearningEducationAgent,
    MediaUtilitiesAgent,
    MemoryKnowledgeAgent,
    NavigationAgent,
    NewsIntelligenceAgent,
    ResearchIntelligenceAgent,
    SchedulerRoutinesAgent,
    SecurityPrivacyAgent,
    SportsIntelligenceAgent,
    SystemControlAgent,
    WeatherEnvironmentAgent,
    WebBrowserAgent,
    WellbeingAccessibilityAgent,
    register_agents_01_08,
    register_agents_09_17,
    register_agents_18_25,
    register_all_25_agents,
    register_default_tools_01_08,
    register_default_tools_09_17,
    register_default_tools_18_25,
)
from .runtime import AgentCollaborationError, AgentRegistrationError, AgentRuntime
from .task_machine import ALLOWED_TRANSITIONS, InvalidTaskTransitionError, TaskStateMachine


def register_agent_runtime_service(
    kernel: JarvisKernel,
    storage: StorageContainer,
    bus: EventBus,
    security: SecurityRuntime,
    *,
    router: DynamicModelRouter | None = None,
    default_timeout_seconds: float = 60.0,
) -> AgentRuntime:
    """Wires AgentRuntime into JarvisKernel at Layer 4 (AGENTS)."""
    runtime = AgentRuntime(
        storage=storage,
        bus=bus,
        security=security,
        router=router,
        default_timeout_seconds=default_timeout_seconds,
    )
    deps = ["storage_database", "event_bus", "security_runtime"]
    if router is not None:
        deps.append("orchestrator_model_router")

    kernel.register_service(
        ServiceDescriptor(
            name="agent_runtime",
            layer=KernelLayer.AGENTS,
            dependencies=tuple(deps),
            required=True,
            description="25-agent execution runtime, tool authorization, collaboration & 9-state task machine.",
            startup=runtime.start,
            shutdown=runtime.stop,
            health_check=runtime.health_check,
        )
    )
    return runtime


__all__ = [
    "ALLOWED_TRANSITIONS",
    "AgentCollaborationError",
    "AgentExecutionContext",
    "AgentRegistrationError",
    "AgentRuntime",
    "AgentTaskResult",
    "AgentToolRegistry",
    "ApprovalRequiredError",
    "AutomationAgent",
    "BaseAgent",
    "BaseSubagent",
    "CentralOrchestratorAgent",
    "CodingDevelopmentAgent",
    "CommunicationsAgent",
    "ComputerVisionAgent",
    "CreativeIntelligenceAgent",
    "DataIntelligenceAgent",
    "DiagnosticsAgent",
    "EngineeringSimulationAgent",
    "FinanceMarketsAgent",
    "IntegrationManagementAgent",
    "InterfaceSecurityAgent",
    "InvalidTaskTransitionError",
    "LearningEducationAgent",
    "MediaUtilitiesAgent",
    "MemoryKnowledgeAgent",
    "NavigationAgent",
    "NewsIntelligenceAgent",
    "RegisteredTool",
    "ResearchIntelligenceAgent",
    "SchedulerRoutinesAgent",
    "SecurityPrivacyAgent",
    "SportsIntelligenceAgent",
    "SubagentResult",
    "SystemControlAgent",
    "TaskStateMachine",
    "ToolAuthorizationError",
    "WeatherEnvironmentAgent",
    "WebBrowserAgent",
    "WellbeingAccessibilityAgent",
    "register_agent_runtime_service",
    "register_agents_01_08",
    "register_agents_09_17",
    "register_agents_18_25",
    "register_all_25_agents",
    "register_default_tools_01_08",
    "register_default_tools_09_17",
    "register_default_tools_18_25",
]
