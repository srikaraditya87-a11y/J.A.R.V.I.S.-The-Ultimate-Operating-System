from __future__ import annotations

from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    DataFreshness,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from backend.security import PromptInjectionGuard

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult


class _NewsCategorySubagent(BaseSubagent):
    def __init__(self, subagent_id: str, name: str, category: str) -> None:
        self._category = category
        self.descriptor = SubagentDescriptor(
            subagent_id=subagent_id,
            name=name,
            parent_domain=AgentDomain.NEWS,
            role=f"Filters and organises verified {category} news items.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        items = list(payload.get("items", []))
        filtered = [
            it
            for it in items
            if str(it.get("category", self._category)).lower() == self._category
        ]
        if not filtered:
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"No live {self._category} items currently loaded.",
                data={"category": self._category, "status": DataFreshness.UNAVAILABLE.value, "items": []},
            )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Compiled {len(filtered)} {self._category} item(s).",
            data={"category": self._category, "status": DataFreshness.LIVE.value, "items": filtered},
        )


class NewsVerificationSubagent(BaseSubagent):
    def __init__(self, guard: PromptInjectionGuard | None = None) -> None:
        self._guard = guard or PromptInjectionGuard()
        self.descriptor = SubagentDescriptor(
            subagent_id="news_verification",
            name="News Verification",
            parent_domain=AgentDomain.NEWS,
            role="Sanitises external headlines and checks source URL attribution.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        verified: list[dict[str, Any]] = []
        flagged_count = 0
        for item in payload.get("items", []):
            source = str(item.get("source", "unknown"))
            headline = str(item.get("title", ""))
            url = item.get("url")
            verdict = self._guard.inspect(headline, source_origin=source)
            if verdict.is_suspicious:
                flagged_count += 1
            verified.append(
                {
                    "source": source,
                    "url": url,
                    "has_verified_source_url": bool(url),
                    "is_suspicious": verdict.is_suspicious,
                    "sanitized_headline": verdict.sanitized_content,
                }
            )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Verified {len(verified)} headline(s); {flagged_count} flagged for injection.",
            data={"verified_items": verified, "flagged_count": flagged_count},
        )


class NewsIntelligenceAgent(BaseAgent):
    """AGENT 07 — News Intelligence (5 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            _NewsCategorySubagent("news_world", "World News", "world"),
            _NewsCategorySubagent("news_national", "National News", "national"),
            _NewsCategorySubagent("news_technology", "Technology News", "technology"),
            _NewsCategorySubagent("news_science", "Science News", "science"),
            NewsVerificationSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.NEWS,
            display_name="News Intelligence Agent",
            role="Filters, verifies, and sanitises global, national, tech, and science news.",
            default_routing=ModelRoutingProfile.FAST,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session", "knowledge"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        category = str(ctx.task.payload.get("category", "world")).lower()
        sub_map = {
            "world": "news_world",
            "national": "news_national",
            "technology": "news_technology",
            "science": "news_science",
        }
        cat_sub = sub_map.get(category, "news_world")
        cat_res = await self.run_subagent(ctx, cat_sub, ctx.task.payload)
        ver_res = await self.run_subagent(
            ctx, "news_verification", {"items": cat_res.data.get("items", [])}
        )
        return AgentTaskResult(
            succeeded=True,
            summary=f"{cat_res.summary} {ver_res.summary}",
            data={
                "category": category,
                "status": cat_res.data["status"],
                **ver_res.data,
            },
            subagent_outputs={cat_res.subagent_id: cat_res.data, ver_res.subagent_id: ver_res.data},
        )
