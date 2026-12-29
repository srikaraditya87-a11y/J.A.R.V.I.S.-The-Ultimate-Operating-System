from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from .enums import AgentDomain, ApprovalCategory


class RetryPolicy(BaseModel):
    model_config = ConfigDict(frozen=True)

    max_attempts: int = Field(default=1, ge=1, le=5)
    backoff_seconds: float = Field(default=1.0, ge=0.0)
    retryable_errors: tuple[str, ...] = ("TimeoutError", "ConnectionError")


class CommandDefinition(BaseModel):
    """Typed schema for every entry in the 5,550+ Command Ecosystem (Section 12.2)."""

    model_config = ConfigDict(frozen=True)

    command_id: str = Field(..., pattern=r"^[a-z0-9_]+\.[a-z0-9_]+(\.[a-z0-9_]+)?$")
    domain: AgentDomain
    name: str
    description: str
    intent_examples: tuple[str, ...] = ()
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    handler_ref: str
    required_permissions: tuple[str, ...] = ()
    approval_category: ApprovalCategory | None = None
    tool_dependencies: tuple[str, ...] = ()
    timeout_seconds: float = Field(default=30.0, gt=0.0)
    retry_policy: RetryPolicy = Field(default_factory=RetryPolicy)
    idempotent: bool = True
    audit_enabled: bool = True
    is_priority_macro: bool = False
    response_template: str | None = None


class CommandExecutionRequest(BaseModel):
    request_id: UUID = Field(default_factory=uuid4)
    command_id: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    actor_user_id: str = "local_owner"
    session_id: UUID | None = None
    idempotency_key: str | None = None
    approved_token: str | None = None
    requested_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CommandExecutionResult(BaseModel):
    request_id: UUID
    command_id: str
    succeeded: bool
    output: dict[str, Any] = Field(default_factory=dict)
    spoken_response: str | None = None
    requires_approval: bool = False
    approval_id: UUID | None = None
    error: str | None = None
    duration_ms: float = 0.0
    completed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
