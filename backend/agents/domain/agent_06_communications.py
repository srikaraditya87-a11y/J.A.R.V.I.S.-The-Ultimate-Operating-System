from __future__ import annotations

from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult


class EmailAssistantSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="comm_email_assistant",
            name="Email Assistant",
            parent_domain=AgentDomain.COMMUNICATIONS,
            role="Composes email drafts and submits approval-gated outbound dispatch.",
            allowed_tools=("comms.dispatch_message",),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        recipient = str(payload.get("to", "")).strip()
        subject = str(payload.get("subject", "(No Subject)")).strip()
        body = str(payload.get("body", "")).strip()
        if not recipient:
            raise ValueError("Recipient 'to' is required for email operations.")

        draft = {"channel": "email", "to": recipient, "subject": subject, "body": body}
        if not bool(payload.get("send", False)):
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Email draft prepared for {recipient} (not sent).",
                data={"draft": draft, "dispatched": False},
            )

        out = await ctx.invoke_tool(
            "comms.dispatch_message",
            draft,
            resource=f"email:{recipient}",
            subagent=self.descriptor,
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Approved email dispatched to {recipient}.",
            data={"draft": draft, "dispatched": True, "provider_result": out},
        )


class MessagingAssistantSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="comm_messaging_assistant",
            name="Messaging Assistant",
            parent_domain=AgentDomain.COMMUNICATIONS,
            role="Prepares direct message drafts and enforces approval before sending.",
            allowed_tools=("comms.dispatch_message",),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        recipient = str(payload.get("to", "")).strip()
        body = str(payload.get("body", "")).strip()
        if not recipient or not body:
            raise ValueError("Both 'to' and 'body' are required for messaging.")
        msg = {"channel": "message", "to": recipient, "body": body}
        if not bool(payload.get("send", False)):
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Message draft prepared for {recipient}.",
                data={"draft": msg, "dispatched": False},
            )
        out = await ctx.invoke_tool(
            "comms.dispatch_message",
            msg,
            resource=f"msg:{recipient}",
            subagent=self.descriptor,
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Approved message sent to {recipient}.",
            data={"draft": msg, "dispatched": True, "provider_result": out},
        )


class ContactManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="comm_contact_manager",
            name="Contact Manager",
            parent_domain=AgentDomain.COMMUNICATIONS,
            role="Resolves locally saved contact references from settings.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        contacts = await ctx.storage.settings.get_setting("comms.contacts", default={})
        query = str(payload.get("query", "")).strip().lower()
        if query:
            matched = {k: v for k, v in contacts.items() if query in k.lower()}
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Matched {len(matched)} contact(s) for '{query}'.",
                data={"contacts": matched},
            )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Loaded {len(contacts)} saved contact(s).",
            data={"contacts": contacts},
        )


class NotificationManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="comm_notification_manager",
            name="Notification Manager",
            parent_domain=AgentDomain.COMMUNICATIONS,
            role="Summarises communication alert state.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary="Notification queue inspected.",
            data={"unread_count": int(payload.get("unread_count", 0))},
        )


class CommunicationsAgent(BaseAgent):
    """AGENT 06 — Communications (4 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            EmailAssistantSubagent(),
            MessagingAssistantSubagent(),
            ContactManagerSubagent(),
            NotificationManagerSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.COMMUNICATIONS,
            display_name="Communications Agent",
            role="Prepares email/message drafts, resolves contacts, and enforces approval-gated sending.",
            default_routing=ModelRoutingProfile.BALANCED,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=("comms.dispatch_message",),
            memory_scopes=("session", "preference"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        channel = str(ctx.task.payload.get("channel", "email"))
        if channel == "email":
            res = await self.run_subagent(ctx, "comm_email_assistant", ctx.task.payload)
        elif channel == "message":
            res = await self.run_subagent(ctx, "comm_messaging_assistant", ctx.task.payload)
        elif channel == "contacts":
            res = await self.run_subagent(ctx, "comm_contact_manager", ctx.task.payload)
        else:
            res = await self.run_subagent(ctx, "comm_notification_manager", ctx.task.payload)

        return AgentTaskResult(
            succeeded=res.succeeded,
            summary=res.summary,
            data=res.data,
            subagent_outputs={res.subagent_id: res.data},
            error=res.error,
        )
