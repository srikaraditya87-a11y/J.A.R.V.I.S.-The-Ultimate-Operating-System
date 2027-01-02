from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from jarvis_contracts import (
    AgentDomain,
    ConversationMode,
    DataFreshness,
    VisualEnvironment,
    WorkspaceId,
)


class DeckMode(StrEnum):
    FOCUS_NEURAL = "focus_neural"
    COMMAND_DECK = "command_deck"


class CenterpieceView(StrEnum):
    NEURAL_NETWORK = "neural_network"
    EARTH_GLOBE = "earth_globe"


class CircumstancePosture(StrEnum):
    RELAXED_IDLE = "relaxed_idle"
    DEEP_WORK = "deep_work"
    COLLABORATING_IN_ROOM = "collaborating_in_room"
    MEETING_IMMINENT = "meeting_imminent"
    IN_MEETING = "in_meeting"
    URGENT_CRISIS = "urgent_crisis"


class AgentMatrixStatus(StrEnum):
    IDLE = "IDLE"
    LISTENING = "LISTENING"
    EXECUTING = "EXECUTING"


class DeckCommandType(StrEnum):
    SWITCH_WORKSPACE = "switch_workspace"
    SWITCH_ENVIRONMENT = "switch_environment"
    SET_DECK_MODE = "set_deck_mode"
    SET_CENTERPIECE = "set_centerpiece"
    SET_THEME = "set_theme"
    TOGGLE_LAYOUT_LOCK = "toggle_layout_lock"
    TOGGLE_AMBIENT_BUFFER = "toggle_ambient_buffer"
    TOGGLE_CAMERA = "toggle_camera"
    SAVE_LAYOUT = "save_layout"
    LIST_LAYOUTS = "list_layouts"
    LOAD_LAYOUT = "load_layout"
    DELETE_LAYOUT = "delete_layout"
    UPDATE_PANEL_LAYOUT = "update_panel_layout"
    RESET_PANEL_LAYOUT = "reset_panel_layout"
    TOGGLE_SNAP_TO_GRID = "toggle_snap_to_grid"
    TRIGGER_SILENCE = "trigger_silence"
    DECIDE_APPROVAL = "decide_approval"
    SUBMIT_UTTERANCE = "submit_utterance"
    HOVER_REVEAL = "hover_reveal"
    INJECT_STIMULUS = "inject_stimulus"
    SET_CIRCUMSTANCE = "set_circumstance"
    FETCH_WORKSPACE = "fetch_workspace"
    WORKSPACE_ACTION = "workspace_action"
    POLL_LIVE_FEEDS = "poll_live_feeds"


class FeedWidgetStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    widget_id: str
    label: str
    freshness: DataFreshness = DataFreshness.UNAVAILABLE
    source: str | None = None
    summary: str = "Unavailable (connector offline or API key unset)"
    payload: dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AgentMatrixRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    index: int = Field(..., ge=1, le=25)
    agent_id: AgentDomain
    display_name: str
    status: AgentMatrixStatus = AgentMatrixStatus.IDLE
    active_task_count: int = Field(default=0, ge=0)
    activity_level: float = Field(default=0.05, ge=0.0, le=1.0)


class RecentActivityItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    activity_id: str
    title: str
    category: str
    outcome: str = "executed"
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class OrchestratorStepItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    step_name: str
    status: str  # "completed" | "running" | "pending"
    duration_ms: float | None = None


class SituationalState(BaseModel):
    posture: CircumstancePosture = CircumstancePosture.RELAXED_IDLE
    ambient_buffer_enabled: bool = True
    ambient_window_seconds: int = Field(default=45, ge=15, le=60)
    camera_enabled: bool = False
    proactive_brief: str = "Systems nominal. Listening for wake word or hover reveal."
    stimulus_energy: float = Field(default=0.12, ge=0.0, le=1.0)
    stimulus_source: str = "idle"
    social_situation: str | None = None
    guest_present: bool = False
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class DeckVisualState(BaseModel):
    deck_mode: DeckMode = DeckMode.FOCUS_NEURAL
    centerpiece: CenterpieceView = CenterpieceView.NEURAL_NETWORK
    environment: VisualEnvironment = VisualEnvironment.HOME_ARRIVAL
    active_workspace: WorkspaceId = WorkspaceId.HOME
    active_workspace_slug: str = "command_deck"
    accent_hex: str = "#00D4FF"
    background_hex: str = "#000000"
    manual_layout_locked: bool = False
    snap_to_grid: bool = True
    reduced_motion: bool = False
    high_contrast: bool = False
    hovered: bool = False
    active_layout_id: UUID | None = None
    panels: list[dict[str, Any]] = Field(default_factory=list)


class DeckTelemetryFrame(BaseModel):
    """Authoritative real-time state frame streamed to the 3D Command Deck."""

    frame_id: UUID = Field(default_factory=uuid4)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    kernel_status: str = "healthy"
    uptime_seconds: int = Field(default=0, ge=0)
    visual_state: DeckVisualState = Field(default_factory=DeckVisualState)
    situational: SituationalState = Field(default_factory=SituationalState)
    conversation_mode: ConversationMode = ConversationMode.COMPANION_TALK_FIRST
    voice_state: str = "idle_listening"
    lockdown_active: bool = False
    music_controls_enabled: bool = False
    laptop_navigation_status: str = "ON_HOLD"
    host_vitals: dict[str, Any] = Field(default_factory=dict)
    active_tasks_count: int = 0
    pending_approvals_count: int = 0
    pending_approvals: list[dict[str, Any]] = Field(default_factory=list)
    registered_agents_count: int = 0
    active_agents_count: int = 0
    agents_matrix: list[AgentMatrixRow] = Field(default_factory=list)
    orchestrator_steps: list[OrchestratorStepItem] = Field(default_factory=list)
    recent_activity: list[RecentActivityItem] = Field(default_factory=list)
    feed_widgets: list[FeedWidgetStatus] = Field(default_factory=list)


class DeckWSMessage(BaseModel):
    """Envelope pushed over ws://127.0.0.1:8000/ws/v1/deck."""

    model_config = ConfigDict(frozen=True)

    message_id: UUID = Field(default_factory=uuid4)
    message_type: str  # "telemetry_frame" | "bus_event" | "command_ack" | "auto_surface"
    channel: str
    payload: dict[str, Any] = Field(default_factory=dict)
    emitted_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class DeckClientCommand(BaseModel):
    command_id: UUID = Field(default_factory=uuid4)
    command_type: DeckCommandType
    actor: str = "local_owner"
    payload: dict[str, Any] = Field(default_factory=dict)


class DeckCommandResult(BaseModel):
    command_id: UUID
    command_type: DeckCommandType
    succeeded: bool
    message: str
    data: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    completed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
