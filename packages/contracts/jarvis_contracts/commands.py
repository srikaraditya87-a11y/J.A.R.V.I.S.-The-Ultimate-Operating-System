"""Layer 0 contracts for commands and retry policies."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from .enums import AgentDomain, ApprovalCategory, FeatureFlag, TaskState


class RetryPolicy(BaseModel):
    max_attempts: int = Field(default=3, ge=1, le=10)
    backoff_seconds: float = Field(default=1.0, ge=0.0, le=300.0)
    exponential: bool = True


class CommandDefinition(BaseModel):
    command_id: str
    domain: AgentDomain
    name: str
    description: str
    intent_examples: tuple[str, ...] = ()
    handler_ref: str = ""
    approval_category: ApprovalCategory | None = None
    is_mcu_macro: bool = False
    response_template: str = ""
    idempotent: bool = True
    retry_policy: RetryPolicy = Field(default_factory=RetryPolicy)
    feature_flag: FeatureFlag | None = None
    enabled: bool = True


class CommandExecutionRequest(BaseModel):
    execution_id: UUID = Field(default_factory=uuid4)
    command_id: str
    raw_utterance: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = None
    approval_id: UUID | None = None
    requested_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CommandExecutionResult(BaseModel):
    execution_id: UUID
    command_id: str
    state: TaskState
    spoken_response: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    completed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
