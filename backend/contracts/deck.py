"""Layer 0 contracts for Command Deck HUD, 3D scene graph, and visual environments."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class VisualEnvironment(str, Enum):
    """The 6 visual environments defined in Phase 14."""

    HOME_ARRIVAL = "HOME_ARRIVAL"
    STARK_WORKSHOP = "STARK_WORKSHOP"
    NEURAL_CORE = "NEURAL_CORE"
    GLOBAL_INTELLIGENCE = "GLOBAL_INTELLIGENCE"
    FOCUS = "FOCUS"
    NIGHT = "NIGHT"


class VisualObject(BaseModel):
    """Persistent spatial object inside the Direct Manipulation 3D/HUD scene graph."""

    object_id: str = Field(..., min_length=2, max_length=64)
    widget_type: str = Field(..., min_length=2, max_length=64)
    workspace: str = Field(..., min_length=2, max_length=64)
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    width: float = Field(default=1.0, gt=0.0)
    height: float = Field(default=1.0, gt=0.0)
    opacity: float = Field(default=1.0, ge=0.0, le=1.0)
    pinned: bool = False
    group_id: Optional[str] = None
    color_token: Optional[str] = None
    metadata: Dict[str, str] = Field(default_factory=dict)

    class Config:
        extra = "forbid"


class DeckLayout(BaseModel):
    """Versioned Command Deck layout respecting manual layout locks."""

    layout_id: str = Field(..., min_length=4, max_length=64)
    name: str = Field(..., min_length=1, max_length=120)
    environment: VisualEnvironment = VisualEnvironment.HOME_ARRIVAL
    version: int = Field(default=1, ge=1)
    locked: bool = False
    reduced_motion: bool = False
    objects: List[VisualObject] = Field(default_factory=list)
    updated_at: datetime

    class Config:
        extra = "forbid"


class NotificationItem(BaseModel):
    """Prioritized HUD/voice notification obeying cooldown governance."""

    notification_id: str = Field(..., min_length=4, max_length=64)
    title: str = Field(..., min_length=1, max_length=160)
    body: str = Field(..., min_length=1, max_length=1000)
    priority: int = Field(default=3, ge=1, le=5, description="1=critical, 5=low")
    spoken_allowed: bool = False
    source_agent: str = Field(..., min_length=2, max_length=64)
    dismissed: bool = False
    created_at: datetime

    class Config:
        extra = "forbid"
