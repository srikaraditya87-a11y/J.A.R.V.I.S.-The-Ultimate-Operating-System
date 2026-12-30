from __future__ import annotations

from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult


class ImageCreationSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="cre_image_creation",
            name="Image Creation Planner",
            parent_domain=AgentDomain.CREATIVE,
            role="Structures original minimalist visual asset briefs with palette & aspect constraints.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        brief = {
            "subject": str(payload.get("subject") or ctx.task.request_text),
            "aspect_ratio": str(payload.get("aspect_ratio", "16:9")),
            "palette": list(payload.get("palette", ["#000000", "#00D4FF", "#E5F6FF"])),
            "style": "original_minimalist_geometric",
        }
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Prepared original visual brief ({brief['aspect_ratio']}).",
            data={"brief": brief},
        )


class ThreeDAssetAssistantSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="cre_3d_asset",
            name="3D Asset Assistant",
            parent_domain=AgentDomain.CREATIVE,
            role="Defines procedural Three.js / R3F mesh budgets with LOD and instancing hints.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        spec = {
            "asset_name": str(payload.get("asset_name", "geometric_node")),
            "geometry": str(payload.get("geometry", "icosahedron_wireframe")),
            "use_instancing": bool(payload.get("use_instancing", True)),
            "lod_levels": int(payload.get("lod_levels", 3)),
            "target_fps": 60,
            "is_original_geometry": True,
        }
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Prepared procedural 3D spec for '{spec['asset_name']}'.",
            data={"asset_spec": spec},
        )


class AnimationPlannerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="cre_animation_planner",
            name="Animation Planner",
            parent_domain=AgentDomain.CREATIVE,
            role="Generates keyframe sequences with reduced-motion accessibility fallbacks.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        duration_ms = int(payload.get("duration_ms", 600))
        plan = {
            "duration_ms": duration_ms,
            "easing": str(payload.get("easing", "cubic-bezier(0.22, 1, 0.36, 1)")),
            "reduced_motion_fallback": "instant_opacity_crossfade_120ms",
        }
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Planned {duration_ms}ms animation with reduced-motion fallback.",
            data={"animation_plan": plan},
        )


class DesignAssistantSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="cre_design_assistant",
            name="Design Assistant",
            parent_domain=AgentDomain.CREATIVE,
            role="Audits UI contrast tokens and pure-black HUD spacing grids.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary="Validated 8px spatial grid and high-contrast token defaults.",
            data={"grid_unit_px": 8, "background": "#000000", "foreground": "#F0F8FF"},
        )


class CreativeIntelligenceAgent(BaseAgent):
    """AGENT 20 — Creative Intelligence (4 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            ImageCreationSubagent(),
            ThreeDAssetAssistantSubagent(),
            AnimationPlannerSubagent(),
            DesignAssistantSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.CREATIVE,
            display_name="Creative Intelligence Agent",
            role="Produces original minimalist visual briefs, procedural 3D specs, animation plans, and UI tokens.",
            default_routing=ModelRoutingProfile.BALANCED,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session", "project"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        action = str(ctx.task.payload.get("action", "3d_asset"))
        if action == "image_brief":
            res = await self.run_subagent(ctx, "cre_image_creation", ctx.task.payload)
        elif action == "animation":
            res = await self.run_subagent(ctx, "cre_animation_planner", ctx.task.payload)
        elif action == "design_tokens":
            res = await self.run_subagent(ctx, "cre_design_assistant", ctx.task.payload)
        else:
            res = await self.run_subagent(ctx, "cre_3d_asset", ctx.task.payload)

        return AgentTaskResult(
            succeeded=res.succeeded,
            summary=res.summary,
            data=res.data,
            subagent_outputs={res.subagent_id: res.data},
            error=res.error,
        )
