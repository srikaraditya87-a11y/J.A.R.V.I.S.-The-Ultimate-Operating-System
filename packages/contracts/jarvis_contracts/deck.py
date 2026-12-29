from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from .enums import AgentDomain, VisualEnvironment


class WorkspaceId(StrEnum):
    """All 17 Command Deck primary workspaces (Section 21)."""

    HOME = "home"
    NEURAL_CORE = "neural_core"
    AGENTS = "agents"
    RESEARCH = "research"
    ENGINEERING = "engineering"
    COMPUTER = "computer"
    BROWSER = "browser"
    GLOBAL_INTELLIGENCE = "global_intelligence"
    COMMUNICATIONS = "communications"
    CALENDAR = "calendar"
    MEMORY = "memory"
    INTEGRATIONS = "integrations"
    DIAGNOSTICS = "diagnostics"
    AUTOMATION = "automation"
    CODING = "coding"
    MEDIA = "media"
    SETTINGS = "settings"


class Vector3D(BaseModel):
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0


class VisualObjectNode(BaseModel):
    """Every direct-manipulable object on the 3D Command Deck (Section 6.5)."""

    object_id: UUID = Field(default_factory=uuid4)
    object_type: str  # e.g. "panel", "orb", "globe", "cad_model", "info_card", "clock_strip"
    label: str
    position: Vector3D = Field(default_factory=Vector3D)
    rotation: Vector3D = Field(default_factory=Vector3D)
    scale: Vector3D = Field(default_factory=lambda: Vector3D(x=1.0, y=1.0, z=1.0))
    depth_layer: int = Field(default=0, ge=-10, le=10)
    transparency: float = Field(default=0.88, ge=0.05, le=1.0)
    colour_hex: str = Field(default="#00D4FF", pattern=r"^#[0-9A-Fa-f]{6}$")
    illumination: float = Field(default=0.75, ge=0.0, le=2.0)
    animation_speed: float = Field(default=1.0, ge=0.0, le=3.0)
    visible: bool = True
    pinned: bool = False
    group_id: str | None = None
    data_source: str | None = None
    associated_agent: AgentDomain | None = None
    is_approximate_model: bool = False


class DeckLayoutSnapshot(BaseModel):
    """Versioned layout state with manual-lock override protection (Section 6.3 & 6.4)."""

    layout_id: UUID = Field(default_factory=uuid4)
    name: str
    version: int = Field(default=1, ge=1)
    environment: VisualEnvironment = VisualEnvironment.HOME_ARRIVAL
    active_workspace: WorkspaceId = WorkspaceId.HOME
    manual_layout_locked: bool = False
    snap_to_grid: bool = True
    reduced_motion: bool = False
    high_contrast: bool = False
    objects: list[VisualObjectNode] = Field(default_factory=list)
    saved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ObservationTier(StrEnum):
    DIRECTLY_OBSERVED = "directly_observed"
    MODEL_INTERPRETATION = "model_interpretation"
    ESTIMATED = "estimated"
    EXTERNAL_SOURCE = "external_source"
    UNKNOWN = "unknown"


class VisualFinding(BaseModel):
    statement: str
    tier: ObservationTier
    confidence: float = Field(..., ge=0.0, le=1.0)


class HolographicInfoCard(BaseModel):
    """Structured output card for Camera & Visual Intelligence (Section 8.4)."""

    card_id: UUID = Field(default_factory=uuid4)
    subject: str
    overall_confidence: float = Field(..., ge=0.0, le=1.0)
    findings: list[VisualFinding] = Field(default_factory=list)
    extracted_text: str | None = None
    measurements: dict[str, Any] = Field(default_factory=dict)
    supporting_sources: list[str] = Field(default_factory=list)
    analysis_method: str
    limitations: list[str] = Field(default_factory=list)
    dismissed: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
