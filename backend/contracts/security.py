"""Layer 0 contracts for RBAC, 9-category Approvals, Prompt Guard, and Audit Log."""

from __future__ import annotations

from datetime import datetime
from typing import Dict, Optional

from pydantic import BaseModel, Field

from .enums import AgentId, ApprovalCategory, ApprovalStatus


class PermissionGrant(BaseModel):
    """Capability grant scoped to a user/device/agent."""

    permission_id: str = Field(..., min_length=4, max_length=64)
    principal_id: str = Field(..., min_length=2, max_length=64)
    agent_id: Optional[AgentId] = None
    category: ApprovalCategory
    allow: bool = False
    expires_at: Optional[datetime] = None

    class Config:
        extra = "forbid"


class ApprovalRecord(BaseModel):
    """Persisted approval record required before any non-idempotent action."""

    approval_id: str = Field(..., min_length=4, max_length=64)
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    category: ApprovalCategory
    requested_by_agent: AgentId
    action_summary: str = Field(..., min_length=4, max_length=500)
    target_resource: str = Field(..., min_length=1, max_length=500)
    status: ApprovalStatus = ApprovalStatus.PENDING
    decided_by: Optional[str] = None
    created_at: datetime
    decided_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None

    class Config:
        extra = "forbid"


class PromptGuardVerdict(BaseModel):
    """Result from Layer 2 prompt-injection sanitizer."""

    allowed: bool
    risk_score: float = Field(..., ge=0.0, le=1.0)
    reason: str = Field(default="ok", max_length=300)
    matched_rule: Optional[str] = None
    sanitized_text: str = Field(default="")

    class Config:
        extra = "forbid"


class AuditEvent(BaseModel):
    """Append-only security audit event persisted to `audit_events`."""

    event_id: str = Field(..., min_length=4, max_length=64)
    actor: str = Field(..., min_length=2, max_length=120)
    action: str = Field(..., min_length=2, max_length=120)
    category: Optional[ApprovalCategory] = None
    outcome: str = Field(..., min_length=2, max_length=40)
    idempotency_key: Optional[str] = None
    details: Dict[str, str] = Field(default_factory=dict)
    occurred_at: datetime

    class Config:
        extra = "forbid"
