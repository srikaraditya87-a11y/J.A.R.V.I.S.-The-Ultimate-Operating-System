from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel, Field

from jarvis_contracts import AgentDomain, ModelRoutingProfile

from backend.bus import BusEvent, EventBus, StreamChannel
from backend.storage import ConversationRecord, MessageRecord, StorageContainer

from .context import ContextBundle, ContextManager, ExternalContextInput
from .models import ModelMessage, ModelRequest, ModelResponse
from .router import DynamicModelRouter


class ConversationTurnResult(BaseModel):
    conversation_id: UUID
    user_message: MessageRecord
    assistant_message: MessageRecord
    context_bundle: ContextBundle
    model_response: ModelResponse | None = None
    grounded_clarification_triggered: bool = False
    completed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ConversationEngine:
    """Manages persistent multi-turn conversations with 6-layer grounded context."""

    def __init__(
        self,
        storage: StorageContainer,
        bus: EventBus,
        context_manager: ContextManager,
        router: DynamicModelRouter,
        *,
        base_system_prompt: str | None = None,
    ) -> None:
        self._storage = storage
        self._bus = bus
        self._context = context_manager
        self._router = router
        self._base_system_prompt = base_system_prompt or (
            "You are J.A.R.V.I.S., a composed, articulate British-English local AI "
            "computing environment. Be accurate, concise, and strictly grounded in "
            "verified local context."
        )
        self._started = False

    async def start(self) -> None:
        self._started = True

    async def stop(self) -> None:
        self._started = False

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "ConversationEngine is stopped."
        return True, "ConversationEngine active."

    async def start_conversation(
        self,
        *,
        title: str = "Command Deck Session",
        project_id: str | None = None,
        user_id: str = "local_owner",
    ) -> ConversationRecord:
        conv = ConversationRecord(user_id=user_id, project_id=project_id, title=title)
        await self._storage.conversations.save_conversation(conv)
        return conv

    async def process_turn(
        self,
        *,
        conversation_id: UUID,
        user_text: str,
        profile: ModelRoutingProfile = ModelRoutingProfile.BALANCED,
        agent_id: AgentDomain = AgentDomain.ORCHESTRATOR,
        active_project_id: str | None = None,
        external_inputs: list[ExternalContextInput] | None = None,
        allow_sensitive_decryption: bool = False,
        require_local_only: bool = False,
        strict_reference_grounding: bool = True,
        system_persona_override: str | None = None,
    ) -> ConversationTurnResult:
        existing = await self._storage.conversations.get_conversation(conversation_id)
        if existing is None:
            existing = ConversationRecord(
                conversation_id=conversation_id,
                project_id=active_project_id,
                title=user_text[:60] or "Command Deck Session",
            )
            await self._storage.conversations.save_conversation(existing)

        bundle = await self._context.assemble(
            conversation_id=conversation_id,
            user_text=user_text,
            active_project_id=active_project_id,
            external_inputs=external_inputs,
            allow_sensitive_decryption=allow_sensitive_decryption,
        )

        user_msg = MessageRecord(
            conversation_id=conversation_id,
            role="user",
            content=user_text,
            metadata={
                "active_project_id": bundle.active_project_id,
                "resolved_refs": [r.model_dump(mode="json") for r in bundle.resolved_references],
            },
        )
        await self._storage.conversations.append_message(user_msg)

        if strict_reference_grounding and bundle.unresolved_references:
            reasons = "; ".join(
                f"{r.kind.value} ('{r.matched_phrase}'): {r.missing_reason}"
                for r in bundle.unresolved_references
            )
            clarification = (
                "I checked your stored records rather than guessing, sir, and could not locate "
                f"the referenced item — {reasons} Which specific item would you like me to load?"
            )
            assistant_msg = MessageRecord(
                conversation_id=conversation_id,
                role="assistant",
                content=clarification,
                metadata={"grounded_clarification": True},
            )
            await self._storage.conversations.append_message(assistant_msg)
            return ConversationTurnResult(
                conversation_id=conversation_id,
                user_message=user_msg,
                assistant_message=assistant_msg,
                context_bundle=bundle,
                model_response=None,
                grounded_clarification_triggered=True,
            )

        persona = system_persona_override or self._base_system_prompt
        system_content = f"{persona}\n\n{bundle.render_system_context_block()}"

        messages: list[ModelMessage] = [ModelMessage(role="system", content=system_content)]
        for hist in bundle.recent_messages:
            if hist.role in {"user", "assistant"}:
                messages.append(ModelMessage(role=hist.role, content=hist.content))
        messages.append(ModelMessage(role="user", content=user_text))

        enforce_local = require_local_only or bundle.contains_decrypted_sensitive_memory

        model_response = await self._router.route_and_generate(
            ModelRequest(
                agent_id=agent_id,
                profile=profile,
                messages=messages,
                require_local_only=enforce_local,
            )
        )

        assistant_msg = MessageRecord(
            conversation_id=conversation_id,
            role="assistant",
            content=model_response.content,
            metadata={
                "provider": model_response.provider,
                "model_name": model_response.model_name,
                "execution_id": str(model_response.execution_id),
                "fallback_used": model_response.fallback_used,
            },
        )
        await self._storage.conversations.append_message(assistant_msg)

        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.TASK_LIFECYCLE,
                    event_type="conversation.turn_completed",
                    producer="orchestrator.conversation",
                    payload={
                        "conversation_id": str(conversation_id),
                        "provider": model_response.provider,
                        "model_name": model_response.model_name,
                        "local_only_enforced": enforce_local,
                    },
                )
            )

        return ConversationTurnResult(
            conversation_id=conversation_id,
            user_message=user_msg,
            assistant_message=assistant_msg,
            context_bundle=bundle,
            model_response=model_response,
            grounded_clarification_triggered=False,
        )
