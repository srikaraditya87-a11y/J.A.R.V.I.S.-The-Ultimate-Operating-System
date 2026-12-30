from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ApprovalCategory,
    ApprovalRequest,
    AuditEvent,
    SubagentDescriptor,
    TaskRecord,
)

from backend.orchestrator import DynamicModelRouter
from backend.security import SecurityRuntime
from backend.storage import StorageContainer

ToolHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


class ToolAuthorizationError(PermissionError):
    """Raised when an agent attempts to invoke an undeclared or RBAC-denied tool."""


class ApprovalRequiredError(RuntimeError):
    """Raised when a sensitive tool pauses execution until owner approval is granted."""

    def __init__(self, approval: ApprovalRequest) -> None:
        super().__init__(
            f"Approval required ({approval.category.value}) for '{approval.command_id}': {approval.summary}"
        )
        self.approval = approval


@dataclass(frozen=True)
class RegisteredTool:
    name: str
    description: str
    handler: ToolHandler
    approval_category: ApprovalCategory | None = None
    requires_network: bool = False


class AgentTaskResult(BaseModel):
    """Structured output returned by every executable Principal Agent."""

    succeeded: bool = True
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    subagent_outputs: dict[str, Any] = Field(default_factory=dict)
    model_used: str | None = None
    requires_approval: bool = False
    approval_id: UUID | None = None
    error: str | None = None
    completed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class SubagentResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    subagent_id: str
    succeeded: bool = True
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class AgentToolRegistry:
    """Central tool executor enforcing allowlists, RBAC, lockdown, and 9-category approvals."""

    def __init__(self, storage: StorageContainer, security: SecurityRuntime) -> None:
        self._storage = storage
        self._security = security
        self._tools: dict[str, RegisteredTool] = {}

    def register_tool(
        self,
        name: str,
        handler: ToolHandler,
        *,
        description: str = "",
        approval_category: ApprovalCategory | None = None,
        requires_network: bool = False,
    ) -> None:
        if not name or "." not in name:
            raise ValueError(f"Tool name '{name}' must follow '<domain>.<action>' format.")
        if name in self._tools:
            raise ValueError(f"Tool '{name}' is already registered.")
        self._tools[name] = RegisteredTool(
            name=name,
            description=description,
            handler=handler,
            approval_category=approval_category,
            requires_network=requires_network,
        )

    def get_tool(self, name: str) -> RegisteredTool | None:
        return self._tools.get(name)

    def list_tools(self) -> list[str]:
        return sorted(self._tools.keys())

    async def invoke(
        self,
        *,
        agent_descriptor: AgentDescriptor,
        tool_name: str,
        arguments: dict[str, Any],
        resource: str = "local",
        subagent_descriptor: SubagentDescriptor | None = None,
        idempotency_key: str | None = None,
        approval_id: UUID | None = None,
        approval_token: str | None = None,
    ) -> dict[str, Any]:
        tool = self._tools.get(tool_name)
        if tool is None:
            raise KeyError(f"Tool '{tool_name}' is not registered.")

        if tool_name not in agent_descriptor.allowed_tools:
            await self._storage.audit.append(
                AuditEvent(
                    actor=agent_descriptor.agent_id.value,
                    agent_id=agent_descriptor.agent_id,
                    action=f"tool.{tool_name}",
                    resource=resource,
                    outcome="denied",
                    details={"reason": "Tool not in agent allowed_tools."},
                )
            )
            raise ToolAuthorizationError(
                f"Agent '{agent_descriptor.agent_id.value}' is not declared to use tool '{tool_name}'."
            )

        if subagent_descriptor is not None and tool_name not in subagent_descriptor.allowed_tools:
            await self._storage.audit.append(
                AuditEvent(
                    actor=subagent_descriptor.subagent_id,
                    agent_id=agent_descriptor.agent_id,
                    action=f"tool.{tool_name}",
                    resource=resource,
                    outcome="denied",
                    details={"reason": "Tool not in subagent allowed_tools."},
                )
            )
            raise ToolAuthorizationError(
                f"Subagent '{subagent_descriptor.subagent_id}' is not allowed to use tool '{tool_name}'."
            )

        if tool.requires_network and self._security.lockdown.state.outbound_integrations_frozen:
            await self._storage.audit.append(
                AuditEvent(
                    actor=agent_descriptor.agent_id.value,
                    agent_id=agent_descriptor.agent_id,
                    action=f"tool.{tool_name}",
                    resource=resource,
                    outcome="denied",
                    details={"reason": "Blocked by active emergency lockdown."},
                )
            )
            raise ToolAuthorizationError(
                f"Network tool '{tool_name}' is frozen during active emergency lockdown."
            )

        decision = await self._security.policy.evaluate(
            principal=agent_descriptor.agent_id,
            capability=f"tool.{tool_name}",
            resource=resource,
        )
        if not decision.allowed:
            raise ToolAuthorizationError(decision.reason)

        if tool.approval_category is not None:
            idem = idempotency_key or f"tool:{agent_descriptor.agent_id.value}:{tool_name}:{resource}"
            token_valid = False
            if approval_id is not None and approval_token is not None:
                token_valid = await self._security.approvals.verify_and_consume_token(
                    approval_id=approval_id,
                    token=approval_token,
                    command_id=tool_name,
                    idempotency_key=idem,
                )

            if not token_valid:
                req = await self._security.approvals.request_approval(
                    category=tool.approval_category,
                    requesting_agent=agent_descriptor.agent_id,
                    command_id=tool_name,
                    summary=f"{agent_descriptor.display_name} requests '{tool_name}' on '{resource}'",
                    exact_action_preview={"tool": tool_name, "resource": resource, "arguments": arguments},
                    idempotency_key=idem,
                    lockdown_blocks_elevated=self._security.lockdown.state.elevated_approvals_blocked,
                )
                raise ApprovalRequiredError(req)

        output = await tool.handler(dict(arguments))
        await self._storage.audit.append(
            AuditEvent(
                actor=agent_descriptor.agent_id.value,
                agent_id=agent_descriptor.agent_id,
                action=f"tool.{tool_name}",
                resource=resource,
                outcome="executed",
                approval_id=approval_id,
            )
        )
        return output


DelegateFn = Callable[
    [AgentDomain, str, dict[str, Any], int],
    Awaitable[AgentTaskResult],
]
ProgressFn = Callable[[float, list[str] | None], Awaitable[None]]


@dataclass
class AgentExecutionContext:
    """Scoped runtime context injected into every agent and subagent execution."""

    task: TaskRecord
    agent_descriptor: AgentDescriptor
    storage: StorageContainer
    tool_registry: AgentToolRegistry
    router: DynamicModelRouter | None
    cancel_event: asyncio.Event
    report_progress: ProgressFn
    delegate_to_agent: DelegateFn
    delegation_chain: tuple[AgentDomain, ...] = field(default_factory=tuple)

    def check_cancelled(self) -> None:
        if self.cancel_event.is_set():
            raise asyncio.CancelledError(f"Task '{self.task.task_id}' was cancelled.")

    async def invoke_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        *,
        resource: str = "local",
        subagent: SubagentDescriptor | None = None,
        idempotency_key: str | None = None,
        approval_id: UUID | None = None,
        approval_token: str | None = None,
    ) -> dict[str, Any]:
        self.check_cancelled()
        eff_apv_id = approval_id
        if eff_apv_id is None and self.task.payload.get("approval_id"):
            eff_apv_id = UUID(str(self.task.payload["approval_id"]))
        eff_token = approval_token or self.task.payload.get("approval_token")
        eff_idem = idempotency_key or self.task.payload.get("approval_idempotency_key")

        return await self.tool_registry.invoke(
            agent_descriptor=self.agent_descriptor,
            tool_name=tool_name,
            arguments=arguments or {},
            resource=resource,
            subagent_descriptor=subagent,
            idempotency_key=eff_idem,
            approval_id=eff_apv_id,
            approval_token=str(eff_token) if eff_token is not None else None,
        )

    async def collaborate(
        self,
        target_agent: AgentDomain,
        request_text: str,
        *,
        payload: dict[str, Any] | None = None,
        priority: int | None = None,
    ) -> AgentTaskResult:
        self.check_cancelled()
        return await self.delegate_to_agent(
            target_agent,
            request_text,
            dict(payload or {}),
            priority if priority is not None else self.task.priority,
        )


class BaseSubagent(ABC):
    """Executable specialist subagent belonging to a Principal Agent."""

    descriptor: SubagentDescriptor

    def validate_input(self, payload: dict[str, Any]) -> None:
        if not isinstance(payload, dict):
            raise ValueError("Subagent payload must be a dictionary.")

    @abstractmethod
    async def run(
        self, ctx: AgentExecutionContext, payload: dict[str, Any]
    ) -> SubagentResult:
        """Executes this subagent's real work and returns structured output."""


class BaseAgent(ABC):
    """Executable Principal Agent with typed subagents, validation, and structured output."""

    def __init__(
        self,
        descriptor: AgentDescriptor,
        subagents: list[BaseSubagent] | None = None,
    ) -> None:
        self.descriptor = descriptor
        self._subagents: dict[str, BaseSubagent] = {}
        for sub in subagents or ():
            self.attach_subagent(sub)

    def attach_subagent(self, subagent: BaseSubagent) -> None:
        if subagent.descriptor.parent_domain != self.descriptor.agent_id:
            raise ValueError(
                f"Subagent '{subagent.descriptor.subagent_id}' belongs to "
                f"'{subagent.descriptor.parent_domain.value}', not '{self.descriptor.agent_id.value}'."
            )
        self._subagents[subagent.descriptor.subagent_id] = subagent

    def get_subagent(self, subagent_id: str) -> BaseSubagent:
        if subagent_id not in self._subagents:
            raise KeyError(
                f"Subagent '{subagent_id}' is not attached to '{self.descriptor.agent_id.value}'."
            )
        return self._subagents[subagent_id]

    def list_subagents(self) -> list[BaseSubagent]:
        return list(self._subagents.values())

    async def run_subagent(
        self,
        ctx: AgentExecutionContext,
        subagent_id: str,
        payload: dict[str, Any] | None = None,
    ) -> SubagentResult:
        ctx.check_cancelled()
        sub = self.get_subagent(subagent_id)
        data = dict(payload or {})
        sub.validate_input(data)
        return await sub.run(ctx, data)

    def validate_input(self, task: TaskRecord) -> None:
        if not task.request_text.strip():
            raise ValueError("Task request_text must be non-empty.")

    @abstractmethod
    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        """Performs real execution for the assigned task and returns AgentTaskResult."""
