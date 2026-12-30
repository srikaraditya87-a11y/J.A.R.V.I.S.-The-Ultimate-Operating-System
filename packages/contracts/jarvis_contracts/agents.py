"""Layer 0 contracts for agents, subagents, and persistent tasks."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from .enums import AgentDomain, ApprovalCategory, ModelRoutingProfile, TaskState


class SubagentDescriptor(BaseModel):
    subagent_id: str
    parent_agent: AgentDomain
    name: str
    description: str = ""
    required_approvals: list[ApprovalCategory] = Field(default_factory=list)
    enabled: bool = True


class AgentDescriptor(BaseModel):
    agent_id: AgentDomain
    number: int = Field(..., ge=1, le=25)
    name: str
    description: str = ""
    default_model_profile: ModelRoutingProfile = ModelRoutingProfile.BALANCED
    subagents: list[SubagentDescriptor] = Field(default_factory=list)
    can_run_offline: bool = True


class TaskRecord(BaseModel):
    task_id: UUID = Field(default_factory=uuid4)
    parent_task_id: UUID | None = None
    request_text: str
    owner_agent: AgentDomain
    assigned_subagents: list[str] = Field(default_factory=list)
    state: TaskState = TaskState.CREATED
    priority: int = Field(default=3, ge=1, le=5)
    progress_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    is_overnight_job: bool = False
    idempotency_key: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
    error_message: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AgentExecutionRecord(BaseModel):
    execution_id: UUID = Field(default_factory=uuid4)
    task_id: UUID
    agent_id: AgentDomain
    subagent_id: str | None = None
    state: TaskState = TaskState.RUNNING
    input_payload: dict[str, Any] = Field(default_factory=dict)
    output_payload: dict[str, Any] | None = None
    error_message: str | None = None
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    finished_at: datetime | None = None
