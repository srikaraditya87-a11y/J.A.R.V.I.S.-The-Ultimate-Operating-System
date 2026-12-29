"""Layer 0 contracts for the 25 Principal Agents, Subagents, and Task Machine."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from .enums import AgentId, ApprovalCategory, ModelTier, TaskState


class SubagentDefinition(BaseModel):
    """Metadata describing a specialized subagent owned by a Principal Agent."""

    subagent_id: str = Field(..., min_length=2, max_length=64)
    parent_agent_id: AgentId
    display_name: str = Field(..., min_length=2, max_length=120)
    description: str = Field(default="")
    required_approvals: List[ApprovalCategory] = Field(default_factory=list)
    enabled: bool = True

    class Config:
        extra = "forbid"


class AgentDefinition(BaseModel):
    """Static registration contract for one of the 25 Principal Agents."""

    agent_id: AgentId
    number: int = Field(..., ge=1, le=25)
    display_name: str = Field(..., min_length=2, max_length=120)
    domain: str = Field(..., min_length=2, max_length=80)
    description: str = Field(default="")
    default_model_tier: ModelTier = ModelTier.BALANCED
    subagents: List[SubagentDefinition] = Field(default_factory=list)
    can_run_offline: bool = True

    class Config:
        extra = "forbid"


class TaskRecord(BaseModel):
    """Persistent task entity across the 9-state Task State Machine."""

    task_id: str = Field(..., min_length=4, max_length=64)
    parent_task_id: Optional[str] = None
    conversation_id: Optional[str] = None
    owner_agent_id: AgentId
    title: str = Field(..., min_length=1, max_length=200)
    state: TaskState = TaskState.PENDING
    idempotency_key: Optional[str] = Field(
        default=None,
        description="Required for non-idempotent actions to guarantee cold-reboot safety.",
    )
    approval_id: Optional[str] = None
    retry_count: int = Field(default=0, ge=0, le=10)
    max_retries: int = Field(default=3, ge=0, le=10)
    timeout_seconds: int = Field(default=300, ge=1, le=86400)
    payload: Dict[str, Any] = Field(default_factory=dict)
    result: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        extra = "forbid"


class AgentExecutionRequest(BaseModel):
    """Typed invocation envelope passed from Orchestrator (L3) to an Agent (L4)."""

    request_id: str = Field(..., min_length=4, max_length=64)
    task_id: str = Field(..., min_length=4, max_length=64)
    agent_id: AgentId
    subagent_id: Optional[str] = None
    intent: str = Field(..., min_length=1, max_length=2000)
    parameters: Dict[str, Any] = Field(default_factory=dict)
    model_tier: ModelTier = ModelTier.BALANCED
    idempotency_key: Optional[str] = None
    approval_id: Optional[str] = None

    class Config:
        extra = "forbid"


class AgentExecutionResult(BaseModel):
    """Typed execution outcome returned by an Agent (L4) to Orchestrator (L3)."""

    request_id: str = Field(..., min_length=4, max_length=64)
    task_id: str = Field(..., min_length=4, max_length=64)
    agent_id: AgentId
    state: TaskState
    summary: str = Field(default="")
    output: Dict[str, Any] = Field(default_factory=dict)
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    duration_ms: Optional[int] = Field(default=None, ge=0)

    class Config:
        extra = "forbid"
