"""Layer 0 contracts for agents, subagents, and persistent tasks."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from .enums import AgentDomain, ModelRoutingProfile, TaskState


class SubagentDescriptor(BaseModel):
    model_config = ConfigDict(frozen=True)

    subagent_id: str
    name: str
    parent_domain: AgentDomain
    role: str = ""
    allowed_tools: tuple[str, ...] = ()
    enabled: bool = True


class AgentDescriptor(BaseModel):
    model_config = ConfigDict(frozen=True)

    agent_id: AgentDomain
    display_name: str
    role: str = ""
    default_routing: ModelRoutingProfile = ModelRoutingProfile.BALANCED
    subagents: tuple[SubagentDescriptor, ...] = ()
    allowed_tools: tuple[str, ...] = ()
    memory_scopes: tuple[str, ...] = ()
    enabled: bool = True
    is_dynamic: bool = False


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
