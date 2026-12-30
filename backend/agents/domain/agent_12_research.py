from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    MemoryLayer,
    MemoryRecord,
    ModelRoutingProfile,
    OvernightResearchJob,
    ProvenanceKind,
    SubagentDescriptor,
    TaskRecord,
    TaskState,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult

_HIGH_CREDIBILITY_DOMAINS = (".gov", ".edu", "arxiv.org", "nature.com", "ieee.org", "bbc.co.uk", "reuters.com")


class AcademicResearcherSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="res_academic",
            name="Academic Researcher",
            parent_domain=AgentDomain.RESEARCH,
            role="Separates peer-reviewed / academic sources from general web material.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        sources = list(payload.get("sources", []))
        academic = [
            s for s in sources if any(d in str(s.get("url", "")).lower() for d in (".edu", "arxiv.org", "doi.org", "nature.com", "pubmed"))
        ]
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Identified {len(academic)} academic source(s).",
            data={"academic_sources": academic},
        )


class TechnicalResearcherSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="res_technical",
            name="Technical Researcher",
            parent_domain=AgentDomain.RESEARCH,
            role="Indexes technical specs, documentation sources, and overnight research jobs.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        if payload.get("overnight"):
            job = OvernightResearchJob(
                topic=str(payload.get("topic") or ctx.task.request_text),
                focus_questions=list(payload.get("focus_questions", [])),
                deliver_in_morning_briefing=True,
                briefing_time_local=str(payload.get("briefing_time_local", "08:00")),
            )
            bg_task = TaskRecord(
                request_text=f"Overnight research: {job.topic}",
                owner_agent=AgentDomain.RESEARCH,
                state=TaskState.QUEUED,
                priority=4,
                is_overnight_job=True,
                payload={"overnight_job": job.model_dump(mode="json")},
            )
            await ctx.storage.tasks.save(bg_task)
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Queued overnight research on '{job.topic}' for {job.briefing_time_local} briefing.",
                data={"overnight_job": job.model_dump(mode="json"), "queued_task_id": str(bg_task.task_id)},
            )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Catalogued {len(payload.get('sources', []))} technical source(s).",
            data={"source_count": len(payload.get("sources", []))},
        )


class SourceEvaluatorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="res_source_evaluator",
            name="Source Evaluator",
            parent_domain=AgentDomain.RESEARCH,
            role="Scores source credibility and detects direct claim contradictions across sources.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        sources = list(payload.get("sources", []))
        evaluated: list[dict[str, Any]] = []
        stances_by_topic: dict[str, set[str]] = {}

        for src in sources:
            url = str(src.get("url", ""))
            host = (urlparse(url).hostname or "").lower()
            tier = "high" if any(host.endswith(d) or d in host for d in _HIGH_CREDIBILITY_DOMAINS) else ("standard" if host else "unverified")
            evaluated.append({**src, "credibility_tier": tier, "host": host or None})
            claim_key = str(src.get("claim_key", "")).strip().lower()
            stance = str(src.get("stance", "")).strip().lower()
            if claim_key and stance:
                stances_by_topic.setdefault(claim_key, set()).add(stance)

        contradictions = [
            {"claim_key": k, "conflicting_stances": sorted(v)}
            for k, v in stances_by_topic.items()
            if len(v) > 1
        ]
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Evaluated {len(evaluated)} source(s); detected {len(contradictions)} contradiction(s).",
            data={"evaluated_sources": evaluated, "contradictions": contradictions},
        )


class CitationVerifierSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="res_citation_verifier",
            name="Citation Verifier",
            parent_domain=AgentDomain.RESEARCH,
            role="Strictly verifies every citation has a real URL; flags uncited claims without inventing links.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        verified_citations: list[dict[str, Any]] = []
        unverified_claims: list[dict[str, Any]] = []

        for src in payload.get("sources", []):
            url = str(src.get("url") or "").strip()
            parsed = urlparse(url)
            if parsed.scheme in {"http", "https"} and parsed.netloc:
                verified_citations.append(
                    {"title": src.get("title", url), "url": url, "claim": src.get("claim")}
                )
            else:
                unverified_claims.append(
                    {"title": src.get("title", "Untitled"), "claim": src.get("claim"), "reason": "missing_or_invalid_url"}
                )

        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Verified {len(verified_citations)} citation(s); flagged {len(unverified_claims)} unverified claim(s).",
            data={
                "verified_citations": verified_citations,
                "unverified_claims": unverified_claims,
            },
        )


class ReportGeneratorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="res_report_generator",
            name="Report Generator",
            parent_domain=AgentDomain.RESEARCH,
            role="Compiles Section 22 structured reports separating facts, estimates, unverified claims, and gaps.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        topic = str(payload.get("topic") or ctx.task.request_text)
        verified = list(payload.get("verified_citations", []))
        unverified = list(payload.get("unverified_claims", []))
        contradictions = list(payload.get("contradictions", []))
        missing = list(payload.get("missing_information", []))

        report = {
            "topic": topic,
            "established_facts": [c["claim"] for c in verified if c.get("claim")],
            "estimates": list(payload.get("estimates", [])),
            "unverified_claims": unverified,
            "contradictions": contradictions,
            "missing_information": missing or (["No verified live sources supplied."] if not verified else []),
            "citations": [{"title": c["title"], "url": c["url"]} for c in verified],
        }

        if bool(payload.get("persist_report", True)):
            mem = MemoryRecord(
                layer=MemoryLayer.KNOWLEDGE,
                provenance=ProvenanceKind.AI_SUMMARY,
                title=f"Research Report: {topic[:80]}",
                content=f"Facts: {len(report['established_facts'])}; Citations: {len(report['citations'])}; Contradictions: {len(contradictions)}.",
                tags=["report", "research"],
                user_approved=True,
                metadata=report,
            )
            await ctx.storage.memories.save_memory(mem)
            report["report_memory_id"] = str(mem.memory_id)

        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Compiled structured report on '{topic[:50]}' with {len(verified)} verified citation(s).",
            data=report,
        )


class ResearchIntelligenceAgent(BaseAgent):
    """AGENT 12 — Research Intelligence (5 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            AcademicResearcherSubagent(),
            TechnicalResearcherSubagent(),
            SourceEvaluatorSubagent(),
            ReportGeneratorSubagent(),
            CitationVerifierSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.RESEARCH,
            display_name="Research Intelligence Agent",
            role="Synthesises multi-source evidence, detects contradictions, verifies citations, and runs overnight reports.",
            default_routing=ModelRoutingProfile.ADVANCED,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session", "project", "knowledge", "execution"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        if bool(ctx.task.payload.get("overnight")):
            res = await self.run_subagent(ctx, "res_technical", ctx.task.payload)
            return AgentTaskResult(
                succeeded=res.succeeded,
                summary=res.summary,
                data=res.data,
                subagent_outputs={res.subagent_id: res.data},
            )

        await ctx.report_progress(25.0, ["res_academic", "res_source_evaluator"])
        acad = await self.run_subagent(ctx, "res_academic", ctx.task.payload)
        eval_res = await self.run_subagent(ctx, "res_source_evaluator", ctx.task.payload)

        await ctx.report_progress(60.0, ["res_citation_verifier"])
        cit_res = await self.run_subagent(ctx, "res_citation_verifier", ctx.task.payload)

        await ctx.report_progress(85.0, ["res_report_generator"])
        rep_res = await self.run_subagent(
            ctx,
            "res_report_generator",
            {
                **ctx.task.payload,
                "verified_citations": cit_res.data["verified_citations"],
                "unverified_claims": cit_res.data["unverified_claims"],
                "contradictions": eval_res.data["contradictions"],
            },
        )
        return AgentTaskResult(
            succeeded=True,
            summary=rep_res.summary,
            data=rep_res.data,
            subagent_outputs={
                acad.subagent_id: acad.data,
                eval_res.subagent_id: eval_res.data,
                cit_res.subagent_id: cit_res.data,
                rep_res.subagent_id: rep_res.data,
            },
        )
