from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import UTC, datetime
import fnmatch
import time
from uuid import uuid4

from jarvis_contracts import AgentDomain, AuditEvent

from backend.storage import AuditRepository, DatabaseManager

PRIVILEGED_GRANTORS = frozenset({"local_owner", "security_admin"})


@dataclass(frozen=True)
class PermissionRule:
    permission_id: str
    principal: str
    capability: str
    resource_pattern: str
    effect: str  # "allow" | "deny"
    granted_by: str
    created_at: str


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    reason: str
    matched_rule_id: str | None = None
    rate_limited: bool = False


class PolicyEngine:
    """Default-deny RBAC and capability-based tool permission evaluator."""

    def __init__(
        self,
        db: DatabaseManager,
        audit: AuditRepository,
        *,
        rate_limit_max_calls: int = 60,
        rate_limit_window_sec: float = 60.0,
    ) -> None:
        self._db = db
        self._audit = audit
        self._rate_limit_max_calls = rate_limit_max_calls
        self._rate_limit_window_sec = rate_limit_window_sec
        self._call_windows: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    async def grant_permission(
        self,
        *,
        granted_by: str,
        principal: str,
        capability: str,
        resource_pattern: str = "*",
        effect: str = "allow",
    ) -> PermissionRule:
        """Persists a permission rule. Strictly forbids agents from self-granting."""
        if effect not in {"allow", "deny"}:
            raise ValueError("Permission effect must be 'allow' or 'deny'.")

        if granted_by not in PRIVILEGED_GRANTORS or granted_by == principal:
            await self._audit.append(
                AuditEvent(
                    actor=granted_by,
                    action="security.grant_permission",
                    resource=f"{principal}:{capability}:{resource_pattern}",
                    outcome="denied",
                    details={"reason": "Unauthorized privilege escalation attempt"},
                )
            )
            raise PermissionError(
                f"Principal '{granted_by}' is not authorised to grant permissions."
            )

        rule = PermissionRule(
            permission_id=f"perm_{uuid4().hex}",
            principal=principal,
            capability=capability,
            resource_pattern=resource_pattern,
            effect=effect,
            granted_by=granted_by,
            created_at=datetime.now(UTC).isoformat(),
        )
        await self._db.execute(
            """
            INSERT INTO permissions (
                permission_id, principal, capability, resource_pattern, effect, granted_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                rule.permission_id,
                rule.principal,
                rule.capability,
                rule.resource_pattern,
                rule.effect,
                rule.granted_by,
                rule.created_at,
            ),
        )
        await self._audit.append(
            AuditEvent(
                actor=granted_by,
                action="security.grant_permission",
                resource=f"{principal}:{capability}:{resource_pattern}",
                outcome="allowed",
                details={"effect": effect, "permission_id": rule.permission_id},
            )
        )
        return rule

    async def revoke_permission(self, *, revoked_by: str, permission_id: str) -> bool:
        if revoked_by not in PRIVILEGED_GRANTORS:
            raise PermissionError(f"Principal '{revoked_by}' cannot revoke permissions.")
        deleted = await self._db.execute(
            "DELETE FROM permissions WHERE permission_id = ?;", (permission_id,)
        )
        await self._audit.append(
            AuditEvent(
                actor=revoked_by,
                action="security.revoke_permission",
                resource=permission_id,
                outcome="executed" if deleted > 0 else "failed",
            )
        )
        return deleted > 0

    async def list_permissions(self, principal: str | None = None) -> list[PermissionRule]:
        if principal is not None:
            rows = await self._db.fetchall(
                "SELECT * FROM permissions WHERE principal = ? ORDER BY created_at ASC;",
                (principal,),
            )
        else:
            rows = await self._db.fetchall("SELECT * FROM permissions ORDER BY created_at ASC;")
        return [
            PermissionRule(
                permission_id=str(r["permission_id"]),
                principal=str(r["principal"]),
                capability=str(r["capability"]),
                resource_pattern=str(r["resource_pattern"]),
                effect=str(r["effect"]),
                granted_by=str(r["granted_by"]),
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]

    def _check_rate_limit(self, principal: str, capability: str) -> bool:
        now = time.monotonic()
        bucket = self._call_windows[(principal, capability)]
        cutoff = now - self._rate_limit_window_sec
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self._rate_limit_max_calls:
            return False
        bucket.append(now)
        return True

    async def evaluate(
        self,
        *,
        principal: str | AgentDomain,
        capability: str,
        resource: str,
    ) -> PolicyDecision:
        principal_str = principal.value if isinstance(principal, AgentDomain) else principal
        agent_enum = principal if isinstance(principal, AgentDomain) else None

        if not self._check_rate_limit(principal_str, capability):
            decision = PolicyDecision(
                allowed=False,
                reason=f"Rate limit exceeded for '{principal_str}' on '{capability}'.",
                rate_limited=True,
            )
            await self._audit.append(
                AuditEvent(
                    actor=principal_str,
                    agent_id=agent_enum,
                    action=capability,
                    resource=resource,
                    outcome="denied",
                    details={"reason": decision.reason, "rate_limited": True},
                )
            )
            return decision

        rules = await self.list_permissions(principal=principal_str)
        matched_allow: PermissionRule | None = None

        for rule in rules:
            if not fnmatch.fnmatch(capability, rule.capability):
                continue
            if not fnmatch.fnmatch(resource, rule.resource_pattern):
                continue
            if rule.effect == "deny":
                decision = PolicyDecision(
                    allowed=False,
                    reason=f"Explicitly denied by rule '{rule.permission_id}'.",
                    matched_rule_id=rule.permission_id,
                )
                await self._audit.append(
                    AuditEvent(
                        actor=principal_str,
                        agent_id=agent_enum,
                        action=capability,
                        resource=resource,
                        outcome="denied",
                        details={"matched_rule_id": rule.permission_id},
                    )
                )
                return decision
            if rule.effect == "allow" and matched_allow is None:
                matched_allow = rule

        if matched_allow is not None:
            decision = PolicyDecision(
                allowed=True,
                reason=f"Allowed by rule '{matched_allow.permission_id}'.",
                matched_rule_id=matched_allow.permission_id,
            )
            await self._audit.append(
                AuditEvent(
                    actor=principal_str,
                    agent_id=agent_enum,
                    action=capability,
                    resource=resource,
                    outcome="allowed",
                    details={"matched_rule_id": matched_allow.permission_id},
                )
            )
            return decision

        decision = PolicyDecision(
            allowed=False,
            reason=f"Default-deny: no permission grants '{principal_str}' '{capability}' on '{resource}'.",
        )
        await self._audit.append(
            AuditEvent(
                actor=principal_str,
                agent_id=agent_enum,
                action=capability,
                resource=resource,
                outcome="denied",
                details={"reason": decision.reason},
            )
        )
        return decision
