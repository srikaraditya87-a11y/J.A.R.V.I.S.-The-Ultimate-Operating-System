from __future__ import annotations

from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    DataFreshness,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult


class _SportAnalystSubagent(BaseSubagent):
    def __init__(self, subagent_id: str, name: str, sport_key: str) -> None:
        self._sport_key = sport_key
        self.descriptor = SubagentDescriptor(
            subagent_id=subagent_id,
            name=name,
            parent_domain=AgentDomain.SPORTS,
            role=f"Analyses verified live {sport_key} fixtures, score deltas, and milestones.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        matches = [
            m
            for m in payload.get("matches", [])
            if str(m.get("sport", self._sport_key)).lower() == self._sport_key
        ]
        if not matches:
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"No live {self._sport_key} fixtures currently available.",
                data={"sport": self._sport_key, "status": DataFreshness.UNAVAILABLE.value, "matches": [], "callouts": []},
            )

        callouts: list[str] = []
        for match in matches:
            event = match.get("latest_event")
            if event:
                callouts.append(
                    f"{match.get('competition', self._sport_key.title())}: "
                    f"{match.get('home')} vs {match.get('away')} — {event} ({match.get('score', 'N/A')})"
                )

        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Tracked {len(matches)} {self._sport_key} match(es); {len(callouts)} callout(s).",
            data={
                "sport": self._sport_key,
                "status": DataFreshness.LIVE.value,
                "matches": matches,
                "callouts": callouts,
            },
        )


class SportsStatisticsSubagent(BaseSubagent):
    """Universal statistics & multi-sport handler (F1, Badminton, UFC, Esports, and any custom sport)."""

    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="sports_statistics",
            name="Universal Sports Statistics",
            parent_domain=AgentDomain.SPORTS,
            role="Aggregates stats and live events across ANY sport (F1, Badminton, UFC, Esports, etc.).",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        all_matches = list(payload.get("matches", []))
        if not all_matches:
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary="Universal sports feed currently unavailable.",
                data={"status": DataFreshness.UNAVAILABLE.value, "sports_covered": [], "callouts": []},
            )

        sports_seen = sorted({str(m.get("sport", "other")).lower() for m in all_matches})
        callouts = [
            f"[{m.get('sport', 'sport')}] {m.get('title') or (str(m.get('home')) + ' vs ' + str(m.get('away')))}: {m['latest_event']}"
            for m in all_matches
            if m.get("latest_event")
        ]
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Aggregated {len(all_matches)} event(s) across {', '.join(sports_seen)}.",
            data={
                "status": DataFreshness.LIVE.value,
                "sports_covered": sports_seen,
                "total_events": len(all_matches),
                "callouts": callouts,
            },
        )


class SportsIntelligenceAgent(BaseAgent):
    """AGENT 10 — Universal Sports Intelligence (5 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            _SportAnalystSubagent("sports_cricket", "Cricket Analyst", "cricket"),
            _SportAnalystSubagent("sports_football", "Football Analyst", "football"),
            _SportAnalystSubagent("sports_basketball", "Basketball Analyst", "basketball"),
            _SportAnalystSubagent("sports_tennis", "Tennis Analyst", "tennis"),
            SportsStatisticsSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.SPORTS,
            display_name="Universal Sports Intelligence Agent",
            role="Tracks live scores, schedules, and proactive milestones across all global sports.",
            default_routing=ModelRoutingProfile.FAST,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session",),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        sport = str(ctx.task.payload.get("sport", "all")).lower()
        sub_map = {
            "cricket": "sports_cricket",
            "football": "sports_football",
            "basketball": "sports_basketball",
            "tennis": "sports_tennis",
        }
        if sport in sub_map:
            res = await self.run_subagent(ctx, sub_map[sport], ctx.task.payload)
        else:
            res = await self.run_subagent(ctx, "sports_statistics", ctx.task.payload)

        return AgentTaskResult(
            succeeded=res.succeeded,
            summary=res.summary,
            data=res.data,
            subagent_outputs={res.subagent_id: res.data},
            error=res.error,
        )
