"""Layer 6: Command Deck Gateway — Local WebSocket Telemetry, Situational State & REST Interface.

Dependency rule: Layer 6 (INTERFACE) is the top backend layer and may import downward
from Layers 0–5 without circular imports.
"""

from __future__ import annotations

from .gateway import (
    HUD_WORKSPACES_17,
    CommandDeckGateway,
    DeckTelemetryHub,
    attach_interface_routes,
    default_honest_feed_widgets,
    register_interface_gateway_service,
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
    OrchestratorStepItem,
    RecentActivityItem,
    SituationalState,
)
from .server import JarvisAppConfig, JarvisApplication, create_fastapi_app
from .workspaces import WorkspaceDataService, WorkspaceSnapshot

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
    "JarvisAppConfig",
    "JarvisApplication",
    "OrchestratorStepItem",
    "RecentActivityItem",
    "SituationalState",
    "WorkspaceDataService",
    "WorkspaceSnapshot",
    "attach_interface_routes",
    "create_fastapi_app",
    "default_honest_feed_widgets",
    "register_interface_gateway_service",
]
