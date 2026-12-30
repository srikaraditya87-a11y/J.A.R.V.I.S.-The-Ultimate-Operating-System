from __future__ import annotations

import re
from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    HolographicInfoCard,
    ModelRoutingProfile,
    ObservationTier,
    SubagentDescriptor,
    VisualFinding,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult

_DISALLOWED_PERSON_INFERENCE_RE = re.compile(
    r"\b(guess\s+(their|his|her)\s+(race|ethnicity|religion|caste|sexuality|political|health|emotion)|infer\s+emotion\s+from\s+face)\b",
    re.IGNORECASE,
)


class ImageClassifierSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="vis_image_classifier",
            name="Image Classifier",
            parent_domain=AgentDomain.COMPUTER_VISION,
            role="Tags directly observed visual features from authorised captures.",
            allowed_tools=("vision.capture_frame",),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        if bool(payload.get("use_live_camera", False)):
            capture = await ctx.invoke_tool(
                "vision.capture_frame",
                {"device_id": payload.get("device_id", "default")},
                resource="hardware:camera",
                subagent=self.descriptor,
            )
            source_desc = f"live_camera:{capture.get('arguments', {}).get('device_id', 'default')}"
        else:
            source_desc = str(payload.get("image_ref", "uploaded_image"))

        labels = list(payload.get("observed_labels", []))
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Classified {len(labels)} observed feature(s) from {source_desc}.",
            data={"source": source_desc, "observed_labels": labels},
        )


class OCREngineSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="vis_ocr_engine",
            name="OCR Engine",
            parent_domain=AgentDomain.COMPUTER_VISION,
            role="Extracts verified text spans from documents and frames.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        raw_text = payload.get("ocr_text")
        cleaned = str(raw_text).strip() if raw_text is not None else None
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary="OCR text extracted." if cleaned else "No text extracted.",
            data={"extracted_text": cleaned},
        )


class DiagramInterpreterSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="vis_diagram_interpreter",
            name="Diagram Interpreter",
            parent_domain=AgentDomain.COMPUTER_VISION,
            role="Interprets charts and technical diagrams without inventing uncalibrated measurements.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        interpretations = list(payload.get("diagram_notes", []))
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Produced {len(interpretations)} diagram interpretation(s).",
            data={"interpretations": interpretations},
        )


class SceneUnderstandingSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="vis_scene_understanding",
            name="Scene Understanding",
            parent_domain=AgentDomain.COMPUTER_VISION,
            role="Assembles provenance-tagged HolographicInfoCard outputs separating observed vs. estimated facts.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        findings: list[VisualFinding] = []
        for label in payload.get("observed_labels", []):
            findings.append(
                VisualFinding(
                    statement=f"Observed: {label}",
                    tier=ObservationTier.DIRECTLY_OBSERVED,
                    confidence=0.90,
                )
            )
        for note in payload.get("interpretations", []):
            findings.append(
                VisualFinding(
                    statement=str(note),
                    tier=ObservationTier.MODEL_INTERPRETATION,
                    confidence=0.72,
                )
            )
        for est in payload.get("estimates", []):
            findings.append(
                VisualFinding(
                    statement=str(est),
                    tier=ObservationTier.ESTIMATED,
                    confidence=0.55,
                )
            )

        limitations = list(payload.get("limitations", []))
        if not payload.get("measurements"):
            limitations.append("No calibrated physical scale reference; measurements omitted.")

        card = HolographicInfoCard(
            subject=str(payload.get("subject", "Visual Frame Analysis")),
            overall_confidence=0.82 if findings else 0.35,
            findings=findings,
            extracted_text=payload.get("extracted_text"),
            measurements=dict(payload.get("measurements", {})),
            supporting_sources=list(payload.get("supporting_sources", [])),
            analysis_method=str(payload.get("analysis_method", "ocr+structured_vision_pipeline")),
            limitations=limitations,
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Built HolographicInfoCard for '{card.subject}' with {len(findings)} finding(s).",
            data={"info_card": card.model_dump(mode="json")},
        )


class VisualComparisonSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="vis_visual_comparison",
            name="Visual Comparison",
            parent_domain=AgentDomain.COMPUTER_VISION,
            role="Compares observed label sets across two images/frames.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        a = set(payload.get("frame_a_labels", []))
        b = set(payload.get("frame_b_labels", []))
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary="Visual set comparison complete.",
            data={
                "shared": sorted(a & b),
                "only_in_a": sorted(a - b),
                "only_in_b": sorted(b - a),
            },
        )


class ComputerVisionAgent(BaseAgent):
    """AGENT 17 — Computer Vision (5 subagents). Explicit permission & zero hidden surveillance."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            ImageClassifierSubagent(),
            OCREngineSubagent(),
            DiagramInterpreterSubagent(),
            SceneUnderstandingSubagent(),
            VisualComparisonSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.COMPUTER_VISION,
            display_name="Computer Vision Agent",
            role="Runs permission-gated camera/image OCR and analysis into provenance-tagged HolographicInfoCards.",
            default_routing=ModelRoutingProfile.BALANCED,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=("vision.capture_frame",),
            memory_scopes=("session", "knowledge"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        if _DISALLOWED_PERSON_INFERENCE_RE.search(ctx.task.request_text):
            return AgentTaskResult(
                succeeded=False,
                summary="Inferring sensitive personal characteristics or secret facial emotions is prohibited.",
                data={"policy": "no_sensitive_person_inference"},
                error="sensitive_person_inference_prohibited",
            )

        if ctx.task.payload.get("action") == "compare":
            comp = await self.run_subagent(ctx, "vis_visual_comparison", ctx.task.payload)
            return AgentTaskResult(
                succeeded=True,
                summary=comp.summary,
                data=comp.data,
                subagent_outputs={comp.subagent_id: comp.data},
            )

        cls_res = await self.run_subagent(ctx, "vis_image_classifier", ctx.task.payload)
        ocr_res = await self.run_subagent(ctx, "vis_ocr_engine", ctx.task.payload)
        diag_res = await self.run_subagent(ctx, "vis_diagram_interpreter", ctx.task.payload)
        card_res = await self.run_subagent(
            ctx,
            "vis_scene_understanding",
            {
                **ctx.task.payload,
                "observed_labels": cls_res.data["observed_labels"],
                "extracted_text": ocr_res.data["extracted_text"],
                "interpretations": diag_res.data["interpretations"],
            },
        )
        return AgentTaskResult(
            succeeded=True,
            summary=card_res.summary,
            data=card_res.data,
            subagent_outputs={
                cls_res.subagent_id: cls_res.data,
                ocr_res.subagent_id: ocr_res.data,
                diag_res.subagent_id: diag_res.data,
                card_res.subagent_id: card_res.data,
            },
        )
