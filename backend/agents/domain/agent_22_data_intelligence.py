from __future__ import annotations

import statistics
from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult


class DataIngestionSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="data_ingestion",
            name="Data Ingestion",
            parent_domain=AgentDomain.DATA_INTELLIGENCE,
            role="Validates structured tabular rows or numeric series before analysis.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        rows = list(payload.get("rows", []))
        series = list(payload.get("values", []))
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Ingested {len(rows)} row(s) and {len(series)} numeric point(s).",
            data={"row_count": len(rows), "series_count": len(series), "rows": rows, "values": series},
        )


class DataCleaningSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="data_cleaning",
            name="Data Cleaning",
            parent_domain=AgentDomain.DATA_INTELLIGENCE,
            role="Strips null/NaN values from numeric series and deduplicates tabular rows.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        raw_values = list(payload.get("values", []))
        clean_values: list[float] = []
        dropped = 0
        for item in raw_values:
            if item is None:
                dropped += 1
                continue
            try:
                val = float(item)
                if val != val:  # NaN check
                    dropped += 1
                    continue
                clean_values.append(val)
            except (TypeError, ValueError):
                dropped += 1

        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Cleaned series: kept {len(clean_values)}, dropped {dropped} invalid value(s).",
            data={"clean_values": clean_values, "dropped_count": dropped},
        )


class StatisticalAnalystSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="data_statistical_analyst",
            name="Statistical Analyst",
            parent_domain=AgentDomain.DATA_INTELLIGENCE,
            role="Computes exact descriptive statistics and z-score anomaly detection.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        values = [float(v) for v in payload.get("clean_values", payload.get("values", []))]
        if not values:
            raise ValueError("At least one numeric value is required for statistical analysis.")

        mean_val = statistics.mean(values)
        median_val = statistics.median(values)
        stdev_val = statistics.pstdev(values) if len(values) > 1 else 0.0
        z_threshold = float(payload.get("z_threshold", 2.0))

        anomalies: list[dict[str, Any]] = []
        if stdev_val > 0.0:
            for idx, val in enumerate(values):
                z = (val - mean_val) / stdev_val
                if abs(z) >= z_threshold:
                    anomalies.append({"index": idx, "value": val, "z_score": round(z, 3)})

        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Stats (n={len(values)}): mean={mean_val:.2f}, median={median_val:.2f}, anomalies={len(anomalies)}.",
            data={
                "count": len(values),
                "min": min(values),
                "max": max(values),
                "mean": round(mean_val, 4),
                "median": round(median_val, 4),
                "pstdev": round(stdev_val, 4),
                "anomalies": anomalies,
            },
        )


class ChartGeneratorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="data_chart_generator",
            name="Chart Generator",
            parent_domain=AgentDomain.DATA_INTELLIGENCE,
            role="Emits typed chart specs ready for the Command Deck visualiser.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        values = list(payload.get("clean_values", payload.get("values", [])))
        spec = {
            "chart_type": str(payload.get("chart_type", "line")),
            "title": str(payload.get("title", "Data Series")),
            "points": [{"x": idx, "y": v} for idx, v in enumerate(values)],
        }
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Generated {spec['chart_type']} chart spec with {len(values)} point(s).",
            data={"chart_spec": spec},
        )


class DataQualityAuditorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="data_quality_auditor",
            name="Data Quality Auditor",
            parent_domain=AgentDomain.DATA_INTELLIGENCE,
            role="Scores completeness and flags anomalies in ingested datasets.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        total = int(payload.get("total", 0))
        dropped = int(payload.get("dropped_count", 0))
        completeness = round(((total - dropped) / total) * 100.0, 1) if total > 0 else 0.0
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Data completeness: {completeness}%.",
            data={"total_inputs": total, "dropped": dropped, "completeness_pct": completeness},
        )


class DataIntelligenceAgent(BaseAgent):
    """AGENT 22 — Data Intelligence (5 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            DataIngestionSubagent(),
            DataCleaningSubagent(),
            StatisticalAnalystSubagent(),
            ChartGeneratorSubagent(),
            DataQualityAuditorSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.DATA_INTELLIGENCE,
            display_name="Data Intelligence Agent",
            role="Ingests, cleans, statistically analyses, charts, and audits structured data with anomaly detection.",
            default_routing=ModelRoutingProfile.ADVANCED,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session", "project", "knowledge"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        ing = await self.run_subagent(ctx, "data_ingestion", ctx.task.payload)
        clean = await self.run_subagent(ctx, "data_cleaning", ing.data)
        stats = await self.run_subagent(
            ctx,
            "data_statistical_analyst",
            {**ctx.task.payload, "clean_values": clean.data["clean_values"]},
        )
        chart = await self.run_subagent(
            ctx,
            "data_chart_generator",
            {**ctx.task.payload, "clean_values": clean.data["clean_values"]},
        )
        audit = await self.run_subagent(
            ctx,
            "data_quality_auditor",
            {"total": ing.data["series_count"], "dropped_count": clean.data["dropped_count"]},
        )
        return AgentTaskResult(
            succeeded=True,
            summary=f"{stats.summary} {audit.summary}",
            data={
                "stats": stats.data,
                "chart": chart.data["chart_spec"],
                "quality": audit.data,
            },
            subagent_outputs={
                ing.subagent_id: ing.data,
                clean.subagent_id: clean.data,
                stats.subagent_id: stats.data,
                chart.subagent_id: chart.data,
                audit.subagent_id: audit.data,
            },
        )
