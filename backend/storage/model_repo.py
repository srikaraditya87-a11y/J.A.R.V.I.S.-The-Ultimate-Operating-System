from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from jarvis_contracts import AgentDomain, ModelRoutingProfile

from .database import DatabaseManager


class ModelExecutionEntry(BaseModel):
    """Persistent execution record stored in the `model_executions` table."""

    execution_id: UUID = Field(default_factory=uuid4)
    task_id: UUID | None = None
    agent_id: AgentDomain
    provider: str
    model_name: str
    routing_profile: ModelRoutingProfile
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    latency_ms: float = Field(default=0.0, ge=0.0)
    succeeded: bool
    error_detail: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ModelExecutionRepository:
    """Layer 1 persistence for verified LLM routing & execution telemetry."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    async def record(self, entry: ModelExecutionEntry) -> None:
        await self._db.execute(
            """
            INSERT INTO model_executions (
                execution_id, task_id, agent_id, provider, model_name,
                routing_profile, prompt_tokens, completion_tokens,
                latency_ms, succeeded, error_detail, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                str(entry.execution_id),
                str(entry.task_id) if entry.task_id else None,
                entry.agent_id.value,
                entry.provider,
                entry.model_name,
                entry.routing_profile.value,
                entry.prompt_tokens,
                entry.completion_tokens,
                entry.latency_ms,
                int(entry.succeeded),
                entry.error_detail,
                entry.created_at.isoformat(),
            ),
        )

    async def list_recent(
        self,
        *,
        limit: int = 50,
        agent_id: AgentDomain | None = None,
        provider: str | None = None,
    ) -> list[ModelExecutionEntry]:
        clauses: list[str] = []
        params: list[object] = []
        if agent_id is not None:
            clauses.append("agent_id = ?")
            params.append(agent_id.value)
        if provider is not None:
            clauses.append("provider = ?")
            params.append(provider)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        rows = await self._db.fetchall(
            f"SELECT * FROM model_executions {where} ORDER BY created_at DESC LIMIT ?;",
            tuple(params),
        )
        return [
            ModelExecutionEntry(
                execution_id=UUID(str(r["execution_id"])),
                task_id=UUID(str(r["task_id"])) if r["task_id"] else None,
                agent_id=AgentDomain(str(r["agent_id"])),
                provider=str(r["provider"]),
                model_name=str(r["model_name"]),
                routing_profile=ModelRoutingProfile(str(r["routing_profile"])),
                prompt_tokens=int(r["prompt_tokens"]),
                completion_tokens=int(r["completion_tokens"]),
                latency_ms=float(r["latency_ms"]),
                succeeded=bool(r["succeeded"]),
                error_detail=r["error_detail"],
                created_at=datetime.fromisoformat(str(r["created_at"])),
            )
            for r in rows
        ]
