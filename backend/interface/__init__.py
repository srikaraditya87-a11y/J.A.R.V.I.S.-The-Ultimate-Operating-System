"""Layer 6: Command Deck Gateway — Local WebSocket Telemetry, Situational State & REST Interface.

Dependency rule: Layer 6 (INTERFACE) is the top backend layer and may import downward
from Layers 0–5 without circular imports.
"""

from __future__ import annotations

from jarvis_contracts import KernelLayer

from backend.agents import AgentRuntime
from backend.bus import EventBus
from backend.kernel import JarvisKernel, ServiceDescriptor
from backend.orchestrator import PersonalityEngine
from backend.security import SecurityRuntime
from backend.storage import StorageContainer
from backend.voice import VoiceInterruptionController, VoicePipelineCoordinator

from .gateway import (
    HUD_WORKSPACES_17,
    CommandDeckGateway,
    DeckTelemetryHub,
    attach_interface_routes,
    default_honest_feed_widgets,
)
from .models import (
    AgentMatrixRow,
    AgentMatrixStatus,
    CenterpieceView,
    CircumstancePosture,
    DeckClientCommand,
    DeckCommandResult,
    DeckCommandType,
    DeckMode,
    DeckTelemetryFrame,
    DeckVisualState,
    DeckWSMessage,
    FeedWidgetStatus,
    RecentActivityItem,
    SituationalState,
)


def register_interface_gateway_service(
    kernel: JarvisKernel,
    storage: StorageContainer,
    bus: EventBus,
    security: SecurityRuntime,
    *,
    agents: AgentRuntime | None = None,
    personality: PersonalityEngine | None = None,
    interruption: VoiceInterruptionController | None = None,
    voice_pipeline: VoicePipelineCoordinator | None = None,
) -> CommandDeckGateway:
    """Wires CommandDeckGateway into JarvisKernel at Layer 6 (INTERFACE)."""
    gateway = CommandDeckGateway(
        kernel=kernel,
        storage=storage,
        bus=bus,
        security=security,
        agents=agents,
        personality=personality,
        interruption=interruption,
        voice_pipeline=voice_pipeline,
    )
    deps = ["storage_database", "event_bus", "security_runtime"]
    if agents is not None:
        deps.append("agent_runtime")
    if personality is not None:
        deps.append("orchestrator_personality_engine")
    if voice_pipeline is not None:
        deps.append("voice_pipeline_coordinator")

    kernel.register_service(
        ServiceDescriptor(
            name="interface_command_deck_gateway",
            layer=KernelLayer.INTERFACE,
            dependencies=tuple(deps),
            required=False,
            description="Local-only WebSocket telemetry hub, situational state & auto-reveal HUD gateway.",
            startup=gateway.start,
            shutdown=gateway.stop,
            health_check=gateway.health_check,
        )
    )
    return gateway


__all__ = [
    "AgentMatrixRow",
    "AgentMatrixStatus",
    "CenterpieceView",
    "CircumstancePosture",
    "CommandDeckGateway",
    "DeckClientCommand",
    "DeckCommandResult",
    "DeckCommandType",
    "DeckMode",
    "DeckTelemetryFrame",
    "DeckTelemetryHub",
    "DeckVisualState",
    "DeckWSMessage",
    "FeedWidgetStatus",
    "HUD_WORKSPACES_17",
    "RecentActivityItem",
    "SituationalState",
    "attach_interface_routes",
    "default_honest_feed_widgets",
    "register_interface_gateway_service",
]
