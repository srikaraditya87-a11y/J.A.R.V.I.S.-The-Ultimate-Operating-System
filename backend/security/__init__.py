"""Layer 2: Centralised Security Runtime (RBAC, 9-Category Approvals, Prompt Guard, Lockdown, Reboot Programme).

Dependency rule: May ONLY import stdlib, third-party crypto/auth libs,
jarvis_contracts (Layer 0), backend.kernel (Layer 0), backend.storage (Layer 1),
backend.bus (Layer 2), and backend.security.*
"""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_contracts import KernelLayer

from backend.bus import EventBus
from backend.kernel import JarvisKernel, ServiceDescriptor
from backend.storage import StorageContainer

from .approvals import ApprovalDecisionResult, ApprovalGate
from .injection_guard import PromptInjectionGuard
from .lockdown import LockdownController
from .policy import PermissionRule, PolicyDecision, PolicyEngine
from .reboot import (
    IdempotentTaskRecovery,
    RebootCheckResult,
    RebootProgrammeReport,
    RebootProgrammeRunner,
    SeededRebootState,
)


@dataclass
class SecurityRuntime:
    policy: PolicyEngine
    approvals: ApprovalGate
    injection_guard: PromptInjectionGuard
    lockdown: LockdownController
    _started: bool = False

    async def start(self) -> None:
        await self.lockdown.load_persisted_state()
        self._started = True

    async def stop(self) -> None:
        self._started = False

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "SecurityRuntime is stopped."
        mode = "LOCKDOWN_ACTIVE" if self.lockdown.is_active else "normal"
        return True, f"SecurityRuntime active (mode={mode})."


def register_security_services(
    kernel: JarvisKernel,
    storage: StorageContainer,
    bus: EventBus,
    *,
    approval_signing_secret: str | None = None,
) -> SecurityRuntime:
    runtime = SecurityRuntime(
        policy=PolicyEngine(storage.db, storage.audit),
        approvals=ApprovalGate(
            storage.approvals,
            storage.audit,
            bus,
            signing_secret=approval_signing_secret,
        ),
        injection_guard=PromptInjectionGuard(),
        lockdown=LockdownController(
            storage.settings,
            storage.vault,
            storage.audit,
            bus,
        ),
    )

    kernel.register_service(
        ServiceDescriptor(
            name="security_runtime",
            layer=KernelLayer.SECURITY_BUS,
            dependencies=("storage_database", "storage_crypto_vault", "event_bus"),
            required=True,
            description="Central RBAC, 9-category approval gate, prompt-injection guard, and lockdown.",
            startup=runtime.start,
            shutdown=runtime.stop,
            health_check=runtime.health_check,
        )
    )
    return runtime


__all__ = [
    "ApprovalDecisionResult",
    "ApprovalGate",
    "IdempotentTaskRecovery",
    "LockdownController",
    "PermissionRule",
    "PolicyDecision",
    "PolicyEngine",
    "PromptInjectionGuard",
    "RebootCheckResult",
    "RebootProgrammeReport",
    "RebootProgrammeRunner",
    "SecurityRuntime",
    "SeededRebootState",
    "register_security_services",
]
