"""Layer 0 contracts for the 5,550-Command Ecosystem and MCU Macros."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from .enums import AgentId, ApprovalCategory, TaskState


class CommandDefinition(BaseModel):
    """Structured definition for a registered J.A.R.V.I.S. command."""

    command_id: str = Field(..., min_length=3, max_length=100)
    name: str = Field(..., min_length=2, max_length=120)
    domain: str = Field(..., min_length=2, max_length=64)
    owner_agent_id: AgentId
    description: str = Field(..., min_length=1, max_length=500)
    utterance_patterns: List[str] = Field(default_factory=list)
    required_approvals: List[ApprovalCategory] = Field(default_factory=list)
    idempotent: bool = True
    feature_flag: Optional[str] = None
    enabled: bool = True

    class Config:
        extra = "forbid"


class McuMacroDefinition(BaseModel):
    """Priority-1 cinematic macro definition (IM1 -> AoU)."""

    macro_id: str = Field(..., min_length=3, max_length=80)
    phrase: str = Field(..., min_length=2, max_length=120)
    era: str = Field(..., min_length=2, max_length=40)
    response_text: str = Field(..., min_length=1, max_length=400)
    owner_agent_id: AgentId
    actions: List[str] = Field(default_factory=list)
    required_approvals: List[ApprovalCategory] = Field(default_factory=list)
    feature_flag: Optional[str] = None
    cooldown_seconds: int = Field(default=0, ge=0, le=86400)
    enabled: bool = True

    class Config:
        extra = "forbid"


class CommandExecutionRequest(BaseModel):
    """Invocation payload for executing a registered command."""

    execution_id: str = Field(..., min_length=4, max_length=64)
    command_id: str = Field(..., min_length=3, max_length=100)
    raw_utterance: Optional[str] = None
    arguments: Dict[str, Any] = Field(default_factory=dict)
    idempotency_key: Optional[str] = None
    approval_id: Optional[str] = None

    class Config:
        extra = "forbid"


class CommandExecutionResult(BaseModel):
    """Result payload returned after executing a command."""

    execution_id: str = Field(..., min_length=4, max_length=64)
    command_id: str = Field(..., min_length=3, max_length=100)
    state: TaskState
    spoken_response: Optional[str] = None
    data: Dict[str, Any] = Field(default_factory=dict)
    error_message: Optional[str] = None

    class Config:
        extra = "forbid"
