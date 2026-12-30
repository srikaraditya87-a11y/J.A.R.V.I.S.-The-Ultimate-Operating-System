from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from jarvis_contracts import (
    ConversationMode,
    DataFreshness,
    VisualEnvironment,
    WorkspaceId,
)


class DeckCommandType(StrEnum):
    SWITCH_WORKSPACE = "switch_workspace"
    SWITCH_ENVIRONMENT = "switch_environment"
    SET_THEME = "set_theme"
    TOGGLE_LAYOUT_LOCK = "toggle_layout_lock"
    SAVE_LAYOUT = "save_layout"
    TRIGGER_SILENCE = "trigger_silence"
    DECIDE_APPROVAL = "decide_approval"
    SUBMIT_UTTERANCE = "submit_utterance"


class FeedWidgetStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    widget_id: str
    label: str
    freshness: DataFreshness = DataFreshness.UNAVAILABLE
    source: str | None = None
    summary: str = "Unavailable (connector offline or API key unset)"
    payload: dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class DeckVisualState(BaseModel):
    environment: VisualEnvironment = VisualEnvironment.HOME_ARRIVAL
    active_workspace: WorkspaceId = WorkspaceId.HOME
    accent_hex: str = "#00D4FF"
    background_hex: str = "#000000"
    manual_layout_locked: bool = False
    reduced_motion: bool = False
    high_contrast: bool = False
    active_layout_id: UUID | None = None


class DeckTelemetryFrame(BaseModel):
    """Authoritative live state frame streamed to the 3D Command Deck."""

    frame_id: UUID = Field(default_factory=uuid4)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    kernel_status: str = "healthy"
    visual_state: DeckVisualState = Field(default_factory=DeckVisualState)
    conversation_mode: ConversationMode = ConversationMode.COMPANION_TALK_FIRST
    voice_state: str = "idle_listening"
    lockdown_active: bool = False
    music_controls_enabled: bool = False
    laptop_navigation_status: str = "ON_HOLD"
    host_vitals: dict[str, Any] = Field(default_factory=dict)
    active_tasks_count: int = 0
    pending_approvals_count: int = 0
    registered_agents_count: int = 0
    feed_widgets: list[FeedWidgetStatus] = Field(default_factory=list)


class DeckWSMessage(BaseModel):
    """Envelope pushed over ws://127.0.0.1:8000/ws/v1/deck."""

    model_config = ConfigDict(frozen=True)

    message_id: UUID = Field(default_factory=uuid4)
    message_type: str  # "telemetry_frame" | "bus_event" | "command_ack"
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
