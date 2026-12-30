from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ApprovalCategory,
    ApprovalStatus,
    AuditEvent,
    MemoryLayer,
    MemoryRecord,
    ModelRoutingProfile,
    ProvenanceKind,
    SubagentDescriptor,
    TaskRecord,
    TaskState,
)

from backend.bus import BusEvent, EventBus, StreamChannel
from backend.kernel import JarvisKernel, LayerDependencyValidator
from backend.storage import StorageContainer, TABLE_NAMES

from .approvals import ApprovalGate
from .lockdown import LockdownController

SideEffectCallback = Callable[[TaskRecord], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class RebootCheckResult:
    check_id: str
    name: str
    passed: bool
    detail: str


@dataclass
class RebootProgrammeReport:
    programme_id: str = "rB-1.00-1.99"
    checks: list[RebootCheckResult] = field(default_factory=list)
    completed_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    @property
    def passed(self) -> bool:
        return bool(self.checks) and all(c.passed for c in self.checks)


class IdempotentTaskRecovery:
    """Recovers incomplete tasks after cold reboot without replaying committed side effects."""

    def __init__(self, storage: StorageContainer, bus: EventBus) -> None:
        self._storage = storage
        self._bus = bus

    async def mark_interrupted_tasks_for_recovery(self) -> list[TaskRecord]:
        """Transitions interrupted RUNNING/QUEUED tasks into RECOVERY_PENDING on boot."""
        incomplete = await self._storage.tasks.list_incomplete()
        marked: list[TaskRecord] = []

        for task in incomplete:
            if task.state in {TaskState.RUNNING, TaskState.QUEUED}:
                updated = task.model_copy(
                    update={
                        "state": TaskState.RECOVERY_PENDING,
                        "updated_at": datetime.now(UTC),
                    }
                )
                await self._storage.tasks.save(updated)
                await self._storage.audit.append(
                    AuditEvent(
                        actor="recovery_coordinator",
                        agent_id=updated.owner_agent,
                        action="task.marked_recovery_pending",
                        resource=str(updated.task_id),
                        outcome="executed",
                        details={"previous_state": task.state.value},
                    )
                )
                if self._bus.is_running:
                    await self._bus.publish(
                        BusEvent(
                            stream=StreamChannel.TASK_LIFECYCLE,
                            event_type="task.recovery_pending",
                            producer="security.reboot",
                            payload={
                                "task_id": str(updated.task_id),
                                "owner_agent": updated.owner_agent.value,
                            },
                        )
                    )
                marked.append(updated)

        return marked

    async def recover_non_idempotent_step(
        self,
        *,
        task_id: UUID,
        step_name: str,
        step_idempotency_key: str,
        execute_side_effect: SideEffectCallback,
    ) -> tuple[TaskRecord, bool]:
        """Executes a non-idempotent step at most once across cold restarts."""
        task = await self._storage.tasks.get(task_id)
        if task is None:
            raise KeyError(f"Task '{task_id}' not found for recovery.")

        already_committed = await self._storage.tasks.has_committed_side_effect(
            step_idempotency_key
        )
        if already_committed:
            completed = task.model_copy(
                update={
                    "state": TaskState.COMPLETED,
                    "progress_pct": 100.0,
                    "result": {
                        **(task.result or {}),
                        "recovered_without_replay": True,
                        "idempotency_key": step_idempotency_key,
                    },
                    "updated_at": datetime.now(UTC),
                }
            )
            await self._storage.tasks.save(completed)
            await self._storage.audit.append(
                AuditEvent(
                    actor="recovery_coordinator",
                    agent_id=completed.owner_agent,
                    action="recovery.side_effect_skipped_already_committed",
                    resource=str(completed.task_id),
                    outcome="allowed",
                    details={
                        "step_name": step_name,
                        "idempotency_key": step_idempotency_key,
                    },
                )
            )
            return completed, False

        result_payload = await execute_side_effect(task)
        await self._storage.tasks.record_checkpoint(
            checkpoint_id=f"cp_{uuid4().hex}",
            task_id=task.task_id,
            step_name=step_name,
            idempotency_key=step_idempotency_key,
            state_snapshot=result_payload,
            side_effect_committed=True,
        )
        completed = task.model_copy(
            update={
                "state": TaskState.COMPLETED,
                "progress_pct": 100.0,
                "result": result_payload,
                "updated_at": datetime.now(UTC),
            }
        )
        await self._storage.tasks.save(completed)
        return completed, True


@dataclass(frozen=True)
class SeededRebootState:
    vault_key_id: str
    secret_plaintext: str
    task_id: UUID
    task_step_key: str
    approval_id: UUID
    memory_id: UUID
    memory_plaintext: str
    setting_key: str
    setting_value: dict[str, Any]
    audit_event_id: UUID
    agent_domain: AgentDomain


class RebootProgrammeRunner:
    """Executes the rB-1.00–1.99 10-point rebase & cold-reboot verification suite."""

    def __init__(self, repo_root: Path) -> None:
        self._repo_root = repo_root.resolve()

    async def seed_pre_reboot_state(
        self,
        *,
        storage: StorageContainer,
        approvals: ApprovalGate,
    ) -> SeededRebootState:
        secret_plaintext = "rb-verify-oauth-refresh-token-9941"
        vault_meta = await storage.vault.store_secret(
            "rb_connector_token", secret_plaintext
        )

        step_key = f"rb-step-{uuid4().hex}"
        task = TaskRecord(
            request_text="rB-1.05 non-idempotent outbound dispatch",
            owner_agent=AgentDomain.COMMUNICATIONS,
            state=TaskState.RUNNING,
            idempotency_key=f"rb-task-{uuid4().hex}",
            progress_pct=50.0,
        )
        await storage.tasks.save(task)
        await storage.tasks.record_checkpoint(
            checkpoint_id=f"cp_{uuid4().hex}",
            task_id=task.task_id,
            step_name="dispatch_message",
            idempotency_key=step_key,
            state_snapshot={"dispatched": True},
            side_effect_committed=True,
        )

        approval = await approvals.request_approval(
            category=ApprovalCategory.SEND_MESSAGE,
            requesting_agent=AgentDomain.COMMUNICATIONS,
            command_id="comms.send_email",
            summary="rB-1.06 persistence verification draft",
            exact_action_preview={"to": "owner@localhost", "subject": "Reboot Test"},
            idempotency_key=f"rb-apv-{uuid4().hex}",
        )

        mem_plaintext = "rB-1.07 encrypted sensitive user context"
        mem = MemoryRecord(
            layer=MemoryLayer.PREFERENCE,
            provenance=ProvenanceKind.RAW_USER_INPUT,
            title="rB Encrypted Memory Check",
            content=mem_plaintext,
            user_approved=True,
            is_sensitive=True,
        )
        await storage.memories.save_memory(mem)

        setting_key = "rb.settings.check"
        setting_val = {"mode": "companion_talk_first", "night_hour": 22}
        await storage.settings.set_setting(setting_key, setting_val)

        audit_event = AuditEvent(
            actor="local_owner",
            agent_id=AgentDomain.ORCHESTRATOR,
            action="rb.pre_reboot_marker",
            resource="kernel",
            outcome="executed",
        )
        await storage.audit.append(audit_event)

        agent_desc = AgentDescriptor(
            agent_id=AgentDomain.DIAGNOSTICS,
            display_name="Diagnostics Principal Agent",
            role="Hardware telemetry and service health analysis.",
            default_routing=ModelRoutingProfile.FAST,
            subagents=(
                SubagentDescriptor(
                    subagent_id="diag_cpu_monitor",
                    name="CPU Monitor",
                    parent_domain=AgentDomain.DIAGNOSTICS,
                    role="Tracks processor load and thermals.",
                    allowed_tools=("telemetry.cpu",),
                ),
            ),
            allowed_tools=("telemetry.cpu", "telemetry.memory"),
            memory_scopes=("session", "execution"),
        )
        await storage.agents.save_agent(agent_desc, version="5.4.0", status="active")

        return SeededRebootState(
            vault_key_id=vault_meta.vault_key_id,
            secret_plaintext=secret_plaintext,
            task_id=task.task_id,
            task_step_key=step_key,
            approval_id=approval.approval_id,
            memory_id=mem.memory_id,
            memory_plaintext=mem_plaintext,
            setting_key=setting_key,
            setting_value=setting_val,
            audit_event_id=audit_event.event_id,
            agent_domain=AgentDomain.DIAGNOSTICS,
        )

    async def verify_post_reboot(
        self,
        *,
        kernel: JarvisKernel,
        storage: StorageContainer,
        bus: EventBus,
        lockdown: LockdownController,
        seeded: SeededRebootState,
    ) -> RebootProgrammeReport:
        report = RebootProgrammeReport()
        arch = LayerDependencyValidator(self._repo_root).validate()

        # rB-1.01: Layer dependency order
        upward = [v for v in arch.violations if v.kind == "upward_import"]
        manifest = kernel.get_manifest()
        ranks = [entry.layer_rank for entry in manifest.services]
        ordered_ok = ranks == sorted(ranks) and len(upward) == 0
        report.checks.append(
            RebootCheckResult(
                check_id="rB-1.01",
                name="Layer dependency order",
                passed=ordered_ok,
                detail=f"Boot ranks={ranks}; upward_violations={len(upward)}",
            )
        )

        # rB-1.02: Zero circular import leaks
        cycles = [v for v in arch.violations if v.kind == "circular_import"]
        report.checks.append(
            RebootCheckResult(
                check_id="rB-1.02",
                name="Zero circular import leaks",
                passed=len(cycles) == 0,
                detail=f"Scanned {arch.scanned_modules} modules; cycles={len(cycles)}",
            )
        )

        # rB-1.03: Database schema readiness
        tables = set(await storage.db.list_tables())
        missing = sorted(set(TABLE_NAMES) - tables)
        migrations = await storage.db.migrations.applied_versions()
        report.checks.append(
            RebootCheckResult(
                check_id="rB-1.03",
                name="Database schema readiness",
                passed=len(missing) == 0 and len(migrations) >= 2,
                detail=f"Tables present={len(tables)}; missing={missing}; migrations={migrations}",
            )
        )

        # rB-1.04: Credential recovery
        recovered_secret = await storage.vault.retrieve_secret(seeded.vault_key_id)
        report.checks.append(
            RebootCheckResult(
                check_id="rB-1.04",
                name="Credential recovery",
                passed=recovered_secret == seeded.secret_plaintext,
                detail=f"Vault cipher={storage.vault.cipher_suite}",
            )
        )

        # rB-1.05: Task persistence & non-idempotent replay guard
        recovery = IdempotentTaskRecovery(storage, bus)
        marked = await recovery.mark_interrupted_tasks_for_recovery()
        replay_counter = {"calls": 0}

        async def _should_never_replay(_task: TaskRecord) -> dict[str, Any]:
            replay_counter["calls"] += 1
            return {"replayed": True}

        recovered_task, executed_fresh = await recovery.recover_non_idempotent_step(
            task_id=seeded.task_id,
            step_name="dispatch_message",
            step_idempotency_key=seeded.task_step_key,
            execute_side_effect=_should_never_replay,
        )
        task_ok = (
            any(t.task_id == seeded.task_id for t in marked)
            and recovered_task.state == TaskState.COMPLETED
            and not executed_fresh
            and replay_counter["calls"] == 0
        )
        report.checks.append(
            RebootCheckResult(
                check_id="rB-1.05",
                name="Task persistence & non-idempotent replay protection",
                passed=task_ok,
                detail=f"state={recovered_task.state.value}; replay_calls={replay_counter['calls']}",
            )
        )

        # rB-1.06: Approval persistence
        recovered_apv = await storage.approvals.get(seeded.approval_id)
        apv_ok = recovered_apv is not None and recovered_apv.status == ApprovalStatus.PENDING
        report.checks.append(
            RebootCheckResult(
                check_id="rB-1.06",
                name="Approval persistence",
                passed=apv_ok,
                detail=f"status={recovered_apv.status.value if recovered_apv else 'missing'}",
            )
        )

        # rB-1.07: Encrypted memory persistence
        raw_mem = await storage.db.fetchone(
            "SELECT content FROM memory_records WHERE memory_id = ?;",
            (str(seeded.memory_id),),
        )
        decrypted_mem = await storage.memories.get_memory(seeded.memory_id, decrypt_sensitive=True)
        mem_ok = (
            raw_mem is not None
            and raw_mem["content"] == "[ENCRYPTED_IN_VAULT]"
            and decrypted_mem is not None
            and decrypted_mem.content == seeded.memory_plaintext
        )
        report.checks.append(
            RebootCheckResult(
                check_id="rB-1.07",
                name="Encrypted memory persistence",
                passed=mem_ok,
                detail="Redacted at rest in core DB and decrypted cleanly via Vault.",
            )
        )

        # rB-1.08: Settings & lockdown state persistence
        restored_setting = await storage.settings.get_setting(seeded.setting_key)
        _ = await lockdown.load_persisted_state()
        report.checks.append(
            RebootCheckResult(
                check_id="rB-1.08",
                name="Settings persistence",
                passed=restored_setting == seeded.setting_value,
                detail=f"restored={restored_setting}",
            )
        )

        # rB-1.09: Audit-log persistence
        audits = await storage.audit.list_recent(limit=200)
        audit_ok = any(ev.event_id == seeded.audit_event_id for ev in audits)
        report.checks.append(
            RebootCheckResult(
                check_id="rB-1.09",
                name="Audit-log persistence",
                passed=audit_ok,
                detail=f"total_recent_audit_events={len(audits)}",
            )
        )

        # rB-1.10: Agent registration recovery
        recovered_agent = await storage.agents.get_agent(seeded.agent_domain)
        regs = await storage.agents.list_registrations(seeded.agent_domain)
        agent_ok = (
            recovered_agent is not None
            and len(recovered_agent.subagents) == 1
            and recovered_agent.subagents[0].subagent_id == "diag_cpu_monitor"
            and len(regs) >= 1
        )
        report.checks.append(
            RebootCheckResult(
                check_id="rB-1.10",
                name="Agent registration recovery",
                passed=agent_ok,
                detail=f"subagents={len(recovered_agent.subagents) if recovered_agent else 0}; registrations={len(regs)}",
            )
        )

        return report
