from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from jarvis_contracts import AgentDomain, AuditEvent, TaskRecord, TaskState

from backend.bus import BusEvent, EventBus, StreamChannel
from backend.storage import StorageContainer


class InvalidTaskTransitionError(ValueError):
    """Raised when a caller attempts an illegal TaskState transition."""


ALLOWED_TRANSITIONS: dict[TaskState, frozenset[TaskState]] = {
    TaskState.CREATED: frozenset(
        {TaskState.QUEUED, TaskState.RUNNING, TaskState.CANCELLED, TaskState.FAILED}
    ),
    TaskState.QUEUED: frozenset(
        {
            TaskState.RUNNING,
            TaskState.PAUSED,
            TaskState.CANCELLED,
            TaskState.FAILED,
            TaskState.RECOVERY_PENDING,
        }
    ),
    TaskState.RUNNING: frozenset(
        {
            TaskState.WAITING_FOR_APPROVAL,
            TaskState.PAUSED,
            TaskState.COMPLETED,
            TaskState.FAILED,
            TaskState.CANCELLED,
            TaskState.RECOVERY_PENDING,
        }
    ),
    TaskState.WAITING_FOR_APPROVAL: frozenset(
        {TaskState.QUEUED, TaskState.RUNNING, TaskState.CANCELLED, TaskState.FAILED}
    ),
    TaskState.PAUSED: frozenset(
        {TaskState.QUEUED, TaskState.RUNNING, TaskState.CANCELLED}
    ),
    TaskState.RECOVERY_PENDING: frozenset(
        {TaskState.QUEUED, TaskState.RUNNING, TaskState.COMPLETED, TaskState.FAILED, TaskState.CANCELLED}
    ),
    TaskState.FAILED: frozenset({TaskState.QUEUED}),
    TaskState.CANCELLED: frozenset({TaskState.QUEUED}),
    TaskState.COMPLETED: frozenset(),
}


class TaskStateMachine:
    """Durable 9-state task lifecycle manager backed by Layer 1 storage and Layer 2 EventBus."""

    def __init__(self, storage: StorageContainer, bus: EventBus) -> None:
        self._storage = storage
        self._bus = bus

    async def create_task(
        self,
        *,
        request_text: str,
        owner_agent: AgentDomain,
        parent_task_id: UUID | None = None,
        assigned_subagents: list[str] | None = None,
        priority: int = 5,
        idempotency_key: str | None = None,
        is_overnight_job: bool = False,
        payload: dict[str, Any] | None = None,
    ) -> TaskRecord:
        if idempotency_key is not None:
            existing = await self._storage.tasks.get_by_idempotency_key(idempotency_key)
            if existing is not None:
                return existing

        task = TaskRecord(
            parent_task_id=parent_task_id,
            request_text=request_text,
            owner_agent=owner_agent,
            assigned_subagents=list(assigned_subagents or []),
            state=TaskState.CREATED,
            priority=priority,
            progress_pct=0.0,
            idempotency_key=idempotency_key,
            is_overnight_job=is_overnight_job,
            payload=dict(payload or {}),
        )
        await self._storage.tasks.save(task)
        await self._emit_transition(task, previous_state=None, reason="task_created")
        return task

    async def inspect(self, task_id: UUID) -> TaskRecord | None:
        return await self._storage.tasks.get(task_id)

    async def list_incomplete(self) -> list[TaskRecord]:
        return await self._storage.tasks.list_incomplete()

    async def transition(
        self,
        task_id: UUID,
        new_state: TaskState,
        *,
        progress_pct: float | None = None,
        result: dict[str, Any] | None = None,
        error_message: str | None = None,
        assigned_subagents: list[str] | None = None,
        reason: str | None = None,
    ) -> TaskRecord:
        task = await self._storage.tasks.get(task_id)
        if task is None:
            raise KeyError(f"Task '{task_id}' not found.")

        allowed = ALLOWED_TRANSITIONS.get(task.state, frozenset())
        if new_state not in allowed:
            raise InvalidTaskTransitionError(
                f"Illegal transition for task '{task_id}': {task.state.value} -> {new_state.value}."
            )

        updates: dict[str, Any] = {
            "state": new_state,
            "updated_at": datetime.now(UTC),
        }
        if progress_pct is not None:
            updates["progress_pct"] = max(0.0, min(100.0, float(progress_pct)))
        elif new_state == TaskState.COMPLETED:
            updates["progress_pct"] = 100.0

        if result is not None:
            updates["result"] = result
        if error_message is not None:
            updates["error_message"] = error_message
        elif new_state in {TaskState.QUEUED, TaskState.RUNNING, TaskState.COMPLETED}:
            updates["error_message"] = None
        if assigned_subagents is not None:
            updates["assigned_subagents"] = list(assigned_subagents)

        updated = task.model_copy(update=updates)
        await self._storage.tasks.save(updated)
        await self._emit_transition(updated, previous_state=task.state, reason=reason)
        return updated

    async def update_progress(
        self,
        task_id: UUID,
        progress_pct: float,
        *,
        assigned_subagents: list[str] | None = None,
    ) -> TaskRecord:
        task = await self._storage.tasks.get(task_id)
        if task is None:
            raise KeyError(f"Task '{task_id}' not found.")
        if task.state not in {TaskState.RUNNING, TaskState.WAITING_FOR_APPROVAL, TaskState.PAUSED}:
            raise InvalidTaskTransitionError(
                f"Cannot update progress while task is in state '{task.state.value}'."
            )

        updates: dict[str, Any] = {
            "progress_pct": max(0.0, min(100.0, float(progress_pct))),
            "updated_at": datetime.now(UTC),
        }
        if assigned_subagents is not None:
            updates["assigned_subagents"] = list(assigned_subagents)

        updated = task.model_copy(update=updates)
        await self._storage.tasks.save(updated)
        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.TASK_LIFECYCLE,
                    event_type="task.progress",
                    producer="agents.task_machine",
                    payload={
                        "task_id": str(updated.task_id),
                        "owner_agent": updated.owner_agent.value,
                        "state": updated.state.value,
                        "progress_pct": updated.progress_pct,
                    },
                )
            )
        return updated

    async def enqueue(self, task_id: UUID, *, reason: str = "enqueued") -> TaskRecord:
        return await self.transition(task_id, TaskState.QUEUED, reason=reason)

    async def start(self, task_id: UUID) -> TaskRecord:
        return await self.transition(task_id, TaskState.RUNNING, reason="execution_started")

    async def wait_for_approval(
        self, task_id: UUID, *, approval_id: UUID, summary: str
    ) -> TaskRecord:
        return await self.transition(
            task_id,
            TaskState.WAITING_FOR_APPROVAL,
            result={"pending_approval_id": str(approval_id), "approval_summary": summary},
            reason="awaiting_owner_approval",
        )

    async def pause(self, task_id: UUID, *, reason: str = "paused_by_user") -> TaskRecord:
        return await self.transition(task_id, TaskState.PAUSED, reason=reason)

    async def resume(self, task_id: UUID) -> TaskRecord:
        return await self.transition(task_id, TaskState.QUEUED, reason="resumed_to_queue")

    async def complete(self, task_id: UUID, *, result: dict[str, Any]) -> TaskRecord:
        return await self.transition(
            task_id,
            TaskState.COMPLETED,
            progress_pct=100.0,
            result=result,
            reason="execution_completed",
        )

    async def fail(self, task_id: UUID, *, error_message: str) -> TaskRecord:
        return await self.transition(
            task_id,
            TaskState.FAILED,
            error_message=error_message,
            reason="execution_failed",
        )

    async def cancel(self, task_id: UUID, *, reason: str = "cancelled_by_user") -> TaskRecord:
        return await self.transition(
            task_id,
            TaskState.CANCELLED,
            error_message=reason,
            reason=reason,
        )

    async def retry(self, task_id: UUID) -> TaskRecord:
        return await self.transition(
            task_id,
            TaskState.QUEUED,
            progress_pct=0.0,
            reason="retried",
        )

    async def restore_interrupted(self) -> list[TaskRecord]:
        incomplete = await self.list_incomplete()
        restored: list[TaskRecord] = []
        for task in incomplete:
            if task.state in {TaskState.RUNNING, TaskState.QUEUED}:
                updated = await self.transition(
                    task.task_id,
                    TaskState.RECOVERY_PENDING,
                    reason="cold_restart_recovery_detected",
                )
                restored.append(updated)
        return restored

    async def _emit_transition(
        self,
        task: TaskRecord,
        *,
        previous_state: TaskState | None,
        reason: str | None,
    ) -> None:
        await self._storage.audit.append(
            AuditEvent(
                actor="task_state_machine",
                agent_id=task.owner_agent,
                action=f"task.{task.state.value}",
                resource=str(task.task_id),
                outcome="failed" if task.state == TaskState.FAILED else "executed",
                details={
                    "previous_state": previous_state.value if previous_state else None,
                    "new_state": task.state.value,
                    "progress_pct": task.progress_pct,
                    "reason": reason,
                },
            )
        )
        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.TASK_LIFECYCLE,
                    event_type=f"task.{task.state.value}",
                    producer="agents.task_machine",
                    payload={
                        "task_id": str(task.task_id),
                        "parent_task_id": str(task.parent_task_id) if task.parent_task_id else None,
                        "owner_agent": task.owner_agent.value,
                        "previous_state": previous_state.value if previous_state else None,
                        "state": task.state.value,
                        "progress_pct": task.progress_pct,
                        "reason": reason,
                    },
                )
            )
