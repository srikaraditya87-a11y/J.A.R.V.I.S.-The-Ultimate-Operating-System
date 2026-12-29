from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from .enums import AgentDomain, ApprovalCategory


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"
    EXPIRED = "expired"


class ApprovalRequest(BaseModel):
    approval_id: UUID = Field(default_factory=uuid4)
    category: ApprovalCategory
    requesting_agent: AgentDomain
    command_id: str
    summary: str
    exact_action_preview: dict[str, Any]
    idempotency_key: str
    status: ApprovalStatus = ApprovalStatus.PENDING
    requested_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    decided_at: datetime | None = None
    expires_at: datetime | None = None
    decision_note: str | None = None


class PromptInjectionVerdict(BaseModel):
    source_origin: str
    is_suspicious: bool = False
    risk_score: float = Field(default=0.0, ge=0.0, le=1.0)
    matched_patterns: list[str] = Field(default_factory=list)
    sanitized_content: str


class SecurityLockdownState(BaseModel):
    active: bool = False
    reason: str | None = None
    outbound_integrations_frozen: bool = False
    elevated_approvals_blocked: bool = False
    activated_at: datetime | None = None


class AuditEvent(BaseModel):
    """Append-only immutable audit entry persisted by Layer 1."""

    event_id: UUID = Field(default_factory=uuid4)
    actor: str
    agent_id: AgentDomain | None = None
    action: str
    resource: str
    outcome: str  # "allowed" | "denied" | "executed" | "failed" | "rolled_back"
    approval_id: UUID | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
