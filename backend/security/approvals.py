from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import secrets
from typing import Any
from uuid import UUID

from jarvis_contracts import (
    AgentDomain,
    ApprovalCategory,
    ApprovalRequest,
    ApprovalStatus,
    AuditEvent,
)

from backend.bus import BusEvent, EventBus, StreamChannel
from backend.storage import ApprovalRepository, AuditRepository

DEFAULT_APPROVAL_TTL_SECONDS = 600


@dataclass(frozen=True)
class ApprovalDecisionResult:
    approval: ApprovalRequest
    single_use_token: str | None = None


class ApprovalGate:
    """Enforces explicit owner confirmation across all 9 sensitive approval categories."""

    def __init__(
        self,
        repo: ApprovalRepository,
        audit: AuditRepository,
        bus: EventBus,
        *,
        signing_secret: str | None = None,
        default_ttl_seconds: int = DEFAULT_APPROVAL_TTL_SECONDS,
    ) -> None:
        self._repo = repo
        self._audit = audit
        self._bus = bus
        self._secret = (signing_secret or secrets.token_hex(32)).encode("utf-8")
        self._default_ttl = default_ttl_seconds
        self._consumed_tokens: set[str] = set()

    def _mint_token(self, approval: ApprovalRequest) -> str:
        msg = f"{approval.approval_id}:{approval.command_id}:{approval.idempotency_key}:{approval.category.value}".encode(
            "utf-8"
        )
        digest = hmac.new(self._secret, msg, hashlib.sha256).hexdigest()
        return f"apv_{approval.approval_id.hex}_{digest}"

    async def request_approval(
        self,
        *,
        category: ApprovalCategory,
        requesting_agent: AgentDomain,
        command_id: str,
        summary: str,
        exact_action_preview: dict[str, Any],
        idempotency_key: str,
        ttl_seconds: int | None = None,
        lockdown_blocks_elevated: bool = False,
        autonomous_execution_requested: bool = False,
    ) -> ApprovalRequest:
        if category == ApprovalCategory.FINANCIAL_ACTION and autonomous_execution_requested:
            await self._audit.append(
                AuditEvent(
                    actor=requesting_agent.value,
                    agent_id=requesting_agent,
                    action="approval.blocked_autonomous_financial",
                    resource=command_id,
                    outcome="denied",
                    details={"summary": summary},
                )
            )
            raise PermissionError("Autonomous financial transactions are permanently prohibited.")

        if lockdown_blocks_elevated:
            await self._audit.append(
                AuditEvent(
                    actor=requesting_agent.value,
                    agent_id=requesting_agent,
                    action="approval.blocked_by_lockdown",
                    resource=command_id,
                    outcome="denied",
                    details={"category": category.value},
                )
            )
            raise PermissionError(
                f"Security lockdown is active: approval requests for '{category.value}' are blocked."
            )

        now = datetime.now(UTC)
        ttl = ttl_seconds if ttl_seconds is not None else self._default_ttl
        approval = ApprovalRequest(
            category=category,
            requesting_agent=requesting_agent,
            command_id=command_id,
            summary=summary,
            exact_action_preview=exact_action_preview,
            idempotency_key=idempotency_key,
            status=ApprovalStatus.PENDING,
            requested_at=now,
            expires_at=now + timedelta(seconds=ttl),
        )
        await self._repo.save(approval)
        await self._audit.append(
            AuditEvent(
                actor=requesting_agent.value,
                agent_id=requesting_agent,
                action="approval.requested",
                resource=command_id,
                outcome="allowed",
                approval_id=approval.approval_id,
                details={"category": category.value, "summary": summary},
            )
        )
        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.SECURITY_AUDIT,
                    event_type="approval.requested",
                    producer="security.approvals",
                    payload={
                        "approval_id": str(approval.approval_id),
                        "category": category.value,
                        "command_id": command_id,
                        "summary": summary,
                    },
                )
            )
        return approval

    async def decide(
        self,
        *,
        approval_id: UUID,
        actor: str,
        approve: bool,
        note: str | None = None,
    ) -> ApprovalDecisionResult:
        if actor != "local_owner":
            await self._audit.append(
                AuditEvent(
                    actor=actor,
                    action="approval.decide",
                    resource=str(approval_id),
                    outcome="denied",
                    approval_id=approval_id,
                    details={"reason": "Only local_owner may decide approval requests."},
                )
            )
            raise PermissionError("Only 'local_owner' may approve or deny action requests.")

        record = await self._repo.get(approval_id)
        if record is None:
            raise KeyError(f"Approval '{approval_id}' not found.")
        if record.status != ApprovalStatus.PENDING:
            raise ValueError(f"Approval '{approval_id}' is already '{record.status.value}'.")

        now = datetime.now(UTC)
        if record.expires_at is not None and now > record.expires_at:
            expired = record.model_copy(
                update={
                    "status": ApprovalStatus.EXPIRED,
                    "decided_at": now,
                    "decision_note": "Approval window expired.",
                }
            )
            await self._repo.save(expired)
            await self._audit.append(
                AuditEvent(
                    actor=actor,
                    action="approval.expired",
                    resource=record.command_id,
                    outcome="denied",
                    approval_id=approval_id,
                )
            )
            return ApprovalDecisionResult(approval=expired, single_use_token=None)

        new_status = ApprovalStatus.APPROVED if approve else ApprovalStatus.DENIED
        updated = record.model_copy(
            update={
                "status": new_status,
                "decided_at": now,
                "decision_note": note,
            }
        )
        await self._repo.save(updated)

        token = self._mint_token(updated) if approve else None
        await self._audit.append(
            AuditEvent(
                actor=actor,
                action=f"approval.{new_status.value}",
                resource=updated.command_id,
                outcome="allowed" if approve else "denied",
                approval_id=approval_id,
                details={"note": note},
            )
        )
        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.SECURITY_AUDIT,
                    event_type=f"approval.{new_status.value}",
                    producer="security.approvals",
                    payload={
                        "approval_id": str(approval_id),
                        "command_id": updated.command_id,
                        "status": new_status.value,
                    },
                )
            )
        return ApprovalDecisionResult(approval=updated, single_use_token=token)

    async def verify_and_consume_token(
        self,
        *,
        approval_id: UUID,
        token: str,
        command_id: str,
        idempotency_key: str,
    ) -> bool:
        """Validates a single-use approval token and marks it consumed to prevent replay."""
        if token in self._consumed_tokens:
            return False

        record = await self._repo.get(approval_id)
        if record is None or record.status != ApprovalStatus.APPROVED:
            return False
        if record.command_id != command_id or record.idempotency_key != idempotency_key:
            return False
        if record.expires_at is not None and datetime.now(UTC) > record.expires_at:
            return False

        expected = self._mint_token(record)
        if not hmac.compare_digest(expected, token):
            return False

        self._consumed_tokens.add(token)
        await self._audit.append(
            AuditEvent(
                actor="security_runtime",
                agent_id=record.requesting_agent,
                action="approval.token_consumed",
                resource=command_id,
                outcome="executed",
                approval_id=approval_id,
                details={"idempotency_key": idempotency_key},
            )
        )
        return True
