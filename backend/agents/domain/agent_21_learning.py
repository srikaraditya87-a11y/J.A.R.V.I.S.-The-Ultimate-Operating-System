from __future__ import annotations

from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult


class ExplanationAssistantSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="learn_explanation",
            name="Explanation Assistant",
            parent_domain=AgentDomain.LEARNING,
            role="Structures concept explanations into core principle, mechanism, and example sections.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        topic = str(payload.get("topic") or ctx.task.request_text)
        level = str(payload.get("level", "intermediate"))
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Structured {level} explanation outline for '{topic[:60]}'.",
            data={
                "topic": topic,
                "level": level,
                "sections": ["core_definition", "mechanism_step_by_step", "worked_example", "common_pitfalls"],
            },
        )


class StudyPlannerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="learn_study_planner",
            name="Study Planner",
            parent_domain=AgentDomain.LEARNING,
            role="Allocates balanced study blocks with spaced-repetition intervals.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        subjects = list(payload.get("subjects", ["Physics", "Chemistry", "Biology"]))
        total_minutes = int(payload.get("total_minutes", 180))
        per_subject = max(15, total_minutes // max(1, len(subjects)))
        schedule = [
            {"subject": subj, "duration_minutes": per_subject, "review_days": [1, 3, 7, 14]}
            for subj in subjects
        ]
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Built {total_minutes}-minute study plan across {len(subjects)} subject(s).",
            data={"total_minutes": total_minutes, "blocks": schedule},
        )


class PracticeGeneratorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="learn_practice_generator",
            name="Practice Generator",
            parent_domain=AgentDomain.LEARNING,
            role="Formats structured practice drill sets with difficulty tags.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        topic = str(payload.get("topic") or ctx.task.request_text)
        count = max(1, min(int(payload.get("count", 5)), 50))
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Prepared {count}-item practice specification for '{topic[:50]}'.",
            data={"topic": topic, "question_count": count, "difficulty": str(payload.get("difficulty", "mixed"))},
        )


class KnowledgeEvaluatorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="learn_knowledge_evaluator",
            name="Knowledge Evaluator",
            parent_domain=AgentDomain.LEARNING,
            role="Grades submitted answers against an answer key and computes exact accuracy.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        submissions = list(payload.get("submissions", []))
        if not submissions:
            raise ValueError("submissions list is required for knowledge evaluation.")

        correct = 0
        missed: list[dict[str, Any]] = []
        for idx, item in enumerate(submissions, start=1):
            expected = str(item["expected"]).strip().lower()
            given = str(item.get("given", "")).strip().lower()
            if given == expected:
                correct += 1
            else:
                missed.append({"question": idx, "given": item.get("given"), "expected": item["expected"]})

        accuracy_pct = round((correct / len(submissions)) * 100.0, 1)
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Score: {correct}/{len(submissions)} ({accuracy_pct}%).",
            data={
                "correct": correct,
                "total": len(submissions),
                "accuracy_pct": accuracy_pct,
                "missed": missed,
            },
        )


class LearningEducationAgent(BaseAgent):
    """AGENT 21 — Learning and Education (4 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            ExplanationAssistantSubagent(),
            StudyPlannerSubagent(),
            PracticeGeneratorSubagent(),
            KnowledgeEvaluatorSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.LEARNING,
            display_name="Learning and Education Agent",
            role="Structures explanations, spaced-repetition study plans, practice sets, and deterministic grading.",
            default_routing=ModelRoutingProfile.BALANCED,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session", "knowledge"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        action = str(ctx.task.payload.get("action", "explain"))
        if action == "study_plan":
            res = await self.run_subagent(ctx, "learn_study_planner", ctx.task.payload)
        elif action == "practice":
            res = await self.run_subagent(ctx, "learn_practice_generator", ctx.task.payload)
        elif action == "evaluate":
            res = await self.run_subagent(ctx, "learn_knowledge_evaluator", ctx.task.payload)
        else:
            res = await self.run_subagent(ctx, "learn_explanation", ctx.task.payload)

        return AgentTaskResult(
            succeeded=res.succeeded,
            summary=res.summary,
            data=res.data,
            subagent_outputs={res.subagent_id: res.data},
            error=res.error,
        )
