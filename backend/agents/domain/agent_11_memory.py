from __future__ import annotations

from typing import Any
from uuid import UUID

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    IdeaCaptureEntry,
    MemoryLayer,
    MemoryRecord,
    ModelRoutingProfile,
    ProvenanceKind,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult

QUERY_HABITS_SETTING_KEY = "memory.adaptive_query_habits"


class ShortTermMemorySubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="mem_short_term",
            name="Short-Term Memory & Query Habit Learner",
            parent_domain=AgentDomain.MEMORY,
            role="Tracks session notes and recurring user query patterns over time.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        habits: dict[str, int] = dict(
            await ctx.storage.settings.get_setting(QUERY_HABITS_SETTING_KEY, default={})
        )
        query_key = str(payload.get("record_query_habit", "")).strip().lower()
        if query_key:
            habits[query_key] = habits.get(query_key, 0) + 1
            await ctx.storage.settings.set_setting(QUERY_HABITS_SETTING_KEY, habits)

        top_habits = sorted(habits.items(), key=lambda kv: kv[1], reverse=True)[:10]
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Tracked {len(habits)} recurring query pattern(s).",
            data={"top_habits": [{"query": k, "count": v} for k, v in top_habits]},
        )


class LongTermKnowledgeSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="mem_long_term",
            name="Long-Term Knowledge & Idea Bank",
            parent_domain=AgentDomain.MEMORY,
            role="Persists explicit memories (with vault encryption if sensitive) and Idea Capture Bank entries.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        action = str(payload.get("action", "store_memory"))

        if action == "capture_idea":
            idea = IdeaCaptureEntry(
                title=str(payload["title"]).strip(),
                body=str(payload.get("body", "")).strip(),
                domain_tags=list(payload.get("domain_tags", [])),
                related_project=payload.get("related_project"),
                priority=int(payload.get("priority", 3)),
            )
            await ctx.storage.memories.save_idea(idea)
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Idea captured: '{idea.title}'.",
                data={"idea": idea.model_dump(mode="json")},
            )

        if action == "list_ideas":
            ideas = await ctx.storage.memories.list_ideas(
                include_archived=bool(payload.get("include_archived", False))
            )
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Retrieved {len(ideas)} idea(s) from Idea Capture Bank.",
                data={"ideas": [i.model_dump(mode="json") for i in ideas]},
            )

        record = MemoryRecord(
            layer=MemoryLayer(str(payload.get("layer", MemoryLayer.KNOWLEDGE.value))),
            provenance=ProvenanceKind(
                str(payload.get("provenance", ProvenanceKind.RAW_USER_INPUT.value))
            ),
            title=str(payload.get("title", "Saved Note")).strip(),
            content=str(payload.get("content", ctx.task.request_text)).strip(),
            project_id=payload.get("project_id"),
            source_ref=payload.get("source_ref"),
            tags=list(payload.get("tags", [])),
            user_approved=bool(payload.get("user_approved", False)),
            is_sensitive=bool(payload.get("is_sensitive", False)),
        )
        await ctx.storage.memories.save_memory(record)
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Stored '{record.title}' in {record.layer.value} memory (sensitive={record.is_sensitive}).",
            data={"memory_id": str(record.memory_id), "layer": record.layer.value},
        )


class SemanticRetrievalSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="mem_semantic_retrieval",
            name="Semantic Retrieval",
            parent_domain=AgentDomain.MEMORY,
            role="Searches persisted memory layers with provenance visibility.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        query = str(payload.get("query", "")).strip()
        raw_layers = payload.get("layers")
        layers = tuple(MemoryLayer(x) for x in raw_layers) if raw_layers else None
        hits = await ctx.storage.context_queries.query_memories(
            layers=layers,
            project_id=payload.get("project_id"),
            title_or_content_like=query or None,
            decrypt_sensitive=bool(payload.get("decrypt_sensitive", False)),
            limit=int(payload.get("limit", 10)),
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Retrieved {len(hits)} matching memory record(s).",
            data={"records": [h.model_dump(mode="json") for h in hits]},
        )


class ProjectMemorySubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="mem_project_memory",
            name="Project Memory",
            parent_domain=AgentDomain.MEMORY,
            role="Archives versioned project snapshots and retrieves project context.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        project_id = str(payload.get("project_id", "default_project"))
        snapshot_rec = MemoryRecord(
            layer=MemoryLayer.PROJECT,
            provenance=ProvenanceKind.VERIFIED_EXECUTION,
            title=str(payload.get("title", f"Snapshot — {project_id}")),
            content=str(payload.get("summary", ctx.task.request_text)),
            project_id=project_id,
            tags=["snapshot", *list(payload.get("tags", []))],
            user_approved=True,
        )
        await ctx.storage.memories.save_memory(snapshot_rec)
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Archived project snapshot for '{project_id}'.",
            data={"memory_id": str(snapshot_rec.memory_id), "project_id": project_id},
        )


class MemoryIntegritySubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="mem_integrity",
            name="Memory Integrity",
            parent_domain=AgentDomain.MEMORY,
            role="Verifies strict provenance separation (raw sources vs. AI summaries) and inspects stored memories.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        if payload.get("memory_id"):
            rec = await ctx.storage.memories.get_memory(
                UUID(str(payload["memory_id"])),
                decrypt_sensitive=bool(payload.get("decrypt_sensitive", False)),
            )
            if rec is None:
                return SubagentResult(
                    subagent_id=self.descriptor.subagent_id,
                    succeeded=False,
                    summary="Memory record not found.",
                    error="memory_not_found",
                )
            is_raw = rec.provenance in {
                ProvenanceKind.RAW_USER_INPUT,
                ProvenanceKind.ORIGINAL_DOCUMENT,
                ProvenanceKind.VERIFIED_EXECUTION,
            }
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Verified provenance '{rec.provenance.value}' (is_original_source={is_raw}).",
                data={
                    "memory_id": str(rec.memory_id),
                    "provenance": rec.provenance.value,
                    "is_original_source": is_raw,
                    "is_sensitive": rec.is_sensitive,
                },
            )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary="Provenance integrity policy active.",
            data={"policy": "strict_raw_vs_ai_summary_separation"},
        )


class MemoryKnowledgeAgent(BaseAgent):
    """AGENT 11 — Memory and Knowledge (5 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            ShortTermMemorySubagent(),
            LongTermKnowledgeSubagent(),
            SemanticRetrievalSubagent(),
            ProjectMemorySubagent(),
            MemoryIntegritySubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.MEMORY,
            display_name="Memory and Knowledge Agent",
            role="Manages 5-layer memory, Idea Capture Bank, Adaptive Query Habits, and provenance integrity.",
            default_routing=ModelRoutingProfile.FAST,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session", "project", "preference", "knowledge", "execution"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        action = str(ctx.task.payload.get("action", "store_memory"))
        if action in {"capture_idea", "list_ideas", "store_memory"}:
            res = await self.run_subagent(ctx, "mem_long_term", {**ctx.task.payload, "action": action})
        elif action == "search":
            res = await self.run_subagent(ctx, "mem_semantic_retrieval", ctx.task.payload)
        elif action == "archive_project":
            res = await self.run_subagent(ctx, "mem_project_memory", ctx.task.payload)
        elif action == "verify_integrity":
            res = await self.run_subagent(ctx, "mem_integrity", ctx.task.payload)
        elif action == "query_habits":
            res = await self.run_subagent(ctx, "mem_short_term", ctx.task.payload)
        else:
            res = await self.run_subagent(ctx, "mem_semantic_retrieval", ctx.task.payload)

        return AgentTaskResult(
            succeeded=res.succeeded,
            summary=res.summary,
            data=res.data,
            subagent_outputs={res.subagent_id: res.data},
            error=res.error,
        )
