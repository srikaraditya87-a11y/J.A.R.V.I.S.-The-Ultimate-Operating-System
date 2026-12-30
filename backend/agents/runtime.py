from __future__ import annotations

import asyncio
from datetime import UTC, datetime
import time
from typing import Any
from uuid import UUID

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    AgentExecutionRecord,
    AuditEvent,
    TaskRecord,
    TaskState,
)

from backend.bus import EventBus
from backend.orchestrator import DynamicModelRouter
from backend.security import SecurityRuntime
from backend.storage import StorageContainer

from .base import (
    AgentExecutionContext,
    AgentTaskResult,
    AgentToolRegistry,
    ApprovalRequiredError,
    BaseAgent,
)
from .task_machine import TaskStateMachine


class AgentRegistrationError(ValueError):
    """Raised when an agent or dynamic specialist fails registration validation."""


class AgentCollaborationError(RuntimeError):
    """Raised on circular delegation or exceeded collaboration depth."""


class AgentRuntime:
    """Layer 4 execution engine for all Principal Agents, Subagents, and dynamic specialists."""

    def __init__(
        self,
        storage: StorageContainer,
        bus: EventBus,
        security: SecurityRuntime,
        *,
        router: DynamicModelRouter | None = None,
        default_timeout_seconds: float = 60.0,
        max_delegation_depth: int = 4,
    ) -> None:
        self._storage = storage
        self._bus = bus
        self._security = security
        self._router = router
        self._default_timeout = default_timeout_seconds
        self._max_delegation_depth = max_delegation_depth

        self.tasks = TaskStateMachine(storage, bus)
        self.tools = AgentToolRegistry(storage, security)

        self._agents: dict[AgentDomain, BaseAgent] = {}
        self._dynamic_agents: dict[str, BaseAgent] = {}
        self._active_runs: dict[UUID, asyncio.Task[AgentTaskResult]] = {}
        self._cancel_events: dict[UUID, asyncio.Event] = {}
        self._execution_records: list[AgentExecutionRecord] = []
        self._started = False

    @property
    def is_started(self) -> bool:
        return self._started

    async def start(self) -> None:
        for agent in self._agents.values():
            await self._storage.agents.save_agent(agent.descriptor, status="active")
        await self.tasks.restore_interrupted()
        self._started = True

    async def stop(self) -> None:
        for task_id in list(self._active_runs):
            await self.cancel_task(task_id, reason="runtime_shutdown")
        self._started = False

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "AgentRuntime is stopped."
        return (
            True,
            f"AgentRuntime active ({len(self._agents)} principal, "
            f"{len(self._dynamic_agents)} dynamic, {len(self._active_runs)} running).",
        )

    @staticmethod
    def validate_agent(agent: BaseAgent) -> None:
        desc = agent.descriptor
        if not desc.display_name.strip():
            raise AgentRegistrationError("Agent display_name must be non-empty.")
        if not desc.role.strip():
            raise AgentRegistrationError("Agent role must be non-empty.")

        parent_tools = set(desc.allowed_tools)
        seen_sub_ids: set[str] = set()
        for sub in desc.subagents:
            if sub.subagent_id in seen_sub_ids:
                raise AgentRegistrationError(
                    f"Duplicate subagent_id '{sub.subagent_id}' on '{desc.agent_id.value}'."
                )
            seen_sub_ids.add(sub.subagent_id)
            if sub.parent_domain != desc.agent_id:
                raise AgentRegistrationError(
                    f"Subagent '{sub.subagent_id}' parent_domain mismatch."
                )
            extra_tools = set(sub.allowed_tools) - parent_tools
            if extra_tools:
                raise AgentRegistrationError(
                    f"Least-privilege violation: subagent '{sub.subagent_id}' declares tools "
                    f"not permitted on parent agent: {sorted(extra_tools)}."
                )

    async def register_agent(
        self, agent: BaseAgent, *, dynamic_key: str | None = None
    ) -> AgentDescriptor:
        self.validate_agent(agent)

        if agent.descriptor.is_dynamic:
            key = dynamic_key or f"{agent.descriptor.agent_id.value}:{agent.descriptor.display_name}"
            if key in self._dynamic_agents:
                raise AgentRegistrationError(f"Dynamic agent '{key}' is already registered.")
            self._dynamic_agents[key] = agent
        else:
            if agent.descriptor.agent_id in self._agents:
                raise AgentRegistrationError(
                    f"Principal agent '{agent.descriptor.agent_id.value}' is already registered."
                )
            self._agents[agent.descriptor.agent_id] = agent

        if self._storage.db.is_connected:
            await self._storage.agents.save_agent(agent.descriptor, status="active")
            await self._storage.audit.append(
                AuditEvent(
                    actor="agent_runtime",
                    agent_id=agent.descriptor.agent_id,
                    action="agent.registered",
                    resource=agent.descriptor.display_name,
                    outcome="executed",
                    details={"is_dynamic": agent.descriptor.is_dynamic},
                )
            )
        return agent.descriptor

    def get_agent(self, domain: AgentDomain) -> BaseAgent:
        if domain not in self._agents:
            raise KeyError(f"No principal agent registered for domain '{domain.value}'.")
        return self._agents[domain]

    def list_registered_agents(self) -> list[AgentDescriptor]:
        return [a.descriptor for a in self._agents.values()] + [
            a.descriptor for a in self._dynamic_agents.values()
        ]

    def list_execution_records(self, *, task_id: UUID | None = None) -> list[AgentExecutionRecord]:
        if task_id is None:
            return list(self._execution_records)
        return [rec for rec in self._execution_records if rec.task_id == task_id]

    async def submit_task(
        self,
        *,
        owner_agent: AgentDomain,
        request_text: str,
        payload: dict[str, Any] | None = None,
        priority: int = 5,
        idempotency_key: str | None = None,
        is_overnight_job: bool = False,
        parent_task_id: UUID | None = None,
    ) -> TaskRecord:
        agent = self.get_agent(owner_agent)
        if not agent.descriptor.enabled:
            raise PermissionError(f"Agent '{owner_agent.value}' is currently disabled.")

        task = await self.tasks.create_task(
            request_text=request_text,
            owner_agent=owner_agent,
            parent_task_id=parent_task_id,
            priority=priority,
            idempotency_key=idempotency_key,
            is_overnight_job=is_overnight_job,
            payload=payload,
        )
        if task.state == TaskState.CREATED:
            task = await self.tasks.enqueue(task.task_id)
        return task

    async def execute_task(
        self,
        task_id: UUID,
        *,
        timeout_seconds: float | None = None,
        _delegation_chain: tuple[AgentDomain, ...] = (),
    ) -> AgentTaskResult:
        task = await self.tasks.inspect(task_id)
        if task is None:
            raise KeyError(f"Task '{task_id}' not found.")

        agent = self.get_agent(task.owner_agent)
        if not agent.descriptor.enabled:
            raise PermissionError(f"Agent '{task.owner_agent.value}' is disabled.")

        agent.validate_input(task)

        if task.state == TaskState.CREATED:
            task = await self.tasks.enqueue(task_id)
        task = await self.tasks.start(task_id)

        cancel_event = asyncio.Event()
        self._cancel_events[task_id] = cancel_event
        t0 = time.perf_counter()
        started_at = datetime.now(UTC)

        async def _report_progress(pct: float, subagents: list[str] | None = None) -> None:
            await self.tasks.update_progress(task_id, pct, assigned_subagents=subagents)

        async def _delegate(
            target_domain: AgentDomain,
            req_text: str,
            sub_payload: dict[str, Any],
            sub_priority: int,
        ) -> AgentTaskResult:
            next_chain = (*_delegation_chain, task.owner_agent)
            if len(next_chain) >= self._max_delegation_depth:
                raise AgentCollaborationError(
                    f"Max delegation depth ({self._max_delegation_depth}) exceeded."
                )
            if target_domain in next_chain:
                raise AgentCollaborationError(
                    f"Circular agent delegation detected: "
                    f"{' -> '.join(d.value for d in (*next_chain, target_domain))}"
                )
            child = await self.submit_task(
                owner_agent=target_domain,
                request_text=req_text,
                payload=sub_payload,
                priority=sub_priority,
                parent_task_id=task_id,
            )
            return await self.execute_task(
                child.task_id,
                timeout_seconds=timeout_seconds,
                _delegation_chain=next_chain,
            )

        ctx = AgentExecutionContext(
            task=task,
            agent_descriptor=agent.descriptor,
            storage=self._storage,
            tool_registry=self.tools,
            router=self._router,
            cancel_event=cancel_event,
            report_progress=_report_progress,
            delegate_to_agent=_delegate,
            delegation_chain=(*_delegation_chain, task.owner_agent),
        )

        eff_timeout = timeout_seconds if timeout_seconds is not None else self._default_timeout
        runner = asyncio.create_task(agent.execute(ctx))
        self._active_runs[task_id] = runner

        try:
            result = await asyncio.wait_for(runner, timeout=eff_timeout)
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            if result.succeeded:
                await self.tasks.complete(
                    task_id,
                    result={
                        "summary": result.summary,
                        "data": result.data,
                        "subagent_outputs": result.subagent_outputs,
                    },
                )
            else:
                await self.tasks.fail(
                    task_id,
                    error_message=result.error or result.summary or "Agent returned failure.",
                )

            self._record_execution(
                task_id=task_id,
                agent=agent,
                started_at=started_at,
                succeeded=result.succeeded,
                latency_ms=latency_ms,
                model_used=result.model_used,
                error_detail=result.error,
            )
            return result

        except ApprovalRequiredError as apv_exc:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            await self.tasks.wait_for_approval(
                task_id,
                approval_id=apv_exc.approval.approval_id,
                summary=apv_exc.approval.summary,
            )
            self._record_execution(
                task_id=task_id,
                agent=agent,
                started_at=started_at,
                succeeded=False,
                latency_ms=latency_ms,
                error_detail="Paused waiting for owner approval.",
            )
            return AgentTaskResult(
                succeeded=False,
                summary=apv_exc.approval.summary,
                requires_approval=True,
                approval_id=apv_exc.approval.approval_id,
                error="waiting_for_approval",
            )

        except TimeoutError:
            runner.cancel()
            try:
                await runner
            except BaseException:
                pass
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            msg = f"Execution timed out after {eff_timeout}s."
            await self.tasks.fail(task_id, error_message=msg)
            self._record_execution(
                task_id=task_id,
                agent=agent,
                started_at=started_at,
                succeeded=False,
                latency_ms=latency_ms,
                error_detail=msg,
            )
            return AgentTaskResult(succeeded=False, summary=msg, error=msg)

        except asyncio.CancelledError:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            current = await self.tasks.inspect(task_id)
            if current is not None and current.state != TaskState.CANCELLED:
                await self.tasks.cancel(task_id, reason="cancelled_during_execution")
            self._record_execution(
                task_id=task_id,
                agent=agent,
                started_at=started_at,
                succeeded=False,
                latency_ms=latency_ms,
                error_detail="Cancelled",
            )
            return AgentTaskResult(
                succeeded=False,
                summary="Task was cancelled.",
                error="cancelled",
            )

        except Exception as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            msg = str(exc)
            await self.tasks.fail(task_id, error_message=msg)
            self._record_execution(
                task_id=task_id,
                agent=agent,
                started_at=started_at,
                succeeded=False,
                latency_ms=latency_ms,
                error_detail=msg,
            )
            return AgentTaskResult(succeeded=False, summary=msg, error=msg)

        finally:
            self._active_runs.pop(task_id, None)
            self._cancel_events.pop(task_id, None)

    async def resume_after_approval(
        self,
        task_id: UUID,
        *,
        approval_id: UUID,
        approval_token: str,
        approval_idempotency_key: str,
        timeout_seconds: float | None = None,
    ) -> AgentTaskResult:
        task = await self.tasks.inspect(task_id)
        if task is None:
            raise KeyError(f"Task '{task_id}' not found.")
        if task.state != TaskState.WAITING_FOR_APPROVAL:
            raise ValueError(
                f"Task '{task_id}' is in state '{task.state.value}', not 'waiting_for_approval'."
            )

        updated_payload = {
            **task.payload,
            "approval_id": str(approval_id),
            "approval_token": approval_token,
            "approval_idempotency_key": approval_idempotency_key,
        }
        updated = task.model_copy(
            update={"payload": updated_payload, "updated_at": datetime.now(UTC)}
        )
        await self._storage.tasks.save(updated)
        return await self.execute_task(task_id, timeout_seconds=timeout_seconds)

    async def cancel_task(self, task_id: UUID, *, reason: str = "cancelled_by_user") -> TaskRecord | None:
        ev = self._cancel_events.get(task_id)
        if ev is not None:
            ev.set()

        runner = self._active_runs.get(task_id)
        if runner is not None and not runner.done():
            runner.cancel()
            try:
                await runner
            except BaseException:
                pass

        task = await self.tasks.inspect(task_id)
        if task is None:
            return None
        if task.state not in {TaskState.COMPLETED, TaskState.CANCELLED, TaskState.FAILED}:
            return await self.tasks.cancel(task_id, reason=reason)
        return task

    def _record_execution(
        self,
        *,
        task_id: UUID,
        agent: BaseAgent,
        started_at: datetime,
        succeeded: bool,
        latency_ms: float,
        model_used: str | None = None,
        error_detail: str | None = None,
    ) -> None:
        rec = AgentExecutionRecord(
            task_id=task_id,
            agent_id=agent.descriptor.agent_id,
            model_used=model_used,
            routing_profile=agent.descriptor.default_routing,
            started_at=started_at,
            completed_at=datetime.now(UTC),
            succeeded=succeeded,
            latency_ms=latency_ms,
            error_detail=error_detail,
        )
        self._execution_records.append(rec)
