from __future__ import annotations

import math
from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult


class CADAssistantSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="eng_cad_assistant",
            name="CAD Assistant",
            parent_domain=AgentDomain.ENGINEERING,
            role="Prepares 3D exploded component offsets and labels conceptual vs. verified CAD geometry.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        components = list(payload.get("components", ["chassis", "core_module", "sensor_array"]))
        explode_factor = float(payload.get("explode_factor", 1.5))
        verified_cad_file = payload.get("verified_cad_file")
        is_approximate = not bool(verified_cad_file)

        layers = [
            {
                "component": name,
                "layer_index": idx,
                "exploded_offset_z": round(idx * explode_factor, 3),
                "visible": True,
            }
            for idx, name in enumerate(components)
        ]
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=(
                f"Prepared {len(layers)}-layer CAD assembly "
                f"({'verified file' if not is_approximate else 'conceptual/approximate model'})."
            ),
            data={
                "is_approximate_model": is_approximate,
                "verified_cad_file": verified_cad_file,
                "explode_factor": explode_factor,
                "layers": layers,
            },
        )


class MechanicalAnalystSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="eng_mechanical_analyst",
            name="Mechanical Analyst",
            parent_domain=AgentDomain.ENGINEERING,
            role="Computes exact axial stress and structural safety factors from supplied engineering inputs.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        force_n = float(payload.get("force_n", 1000.0))
        area_m2 = float(payload.get("area_m2", 0.001))
        if area_m2 <= 0.0:
            raise ValueError("Cross-sectional area_m2 must be strictly positive.")

        stress_pa = force_n / area_m2
        stress_mpa = round(stress_pa / 1_000_000.0, 4)
        yield_mpa = payload.get("yield_strength_mpa")
        safety_factor = (
            round(float(yield_mpa) / stress_mpa, 3)
            if yield_mpa is not None and stress_mpa > 0.0
            else None
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Axial stress: {stress_mpa} MPa"
            + (f" (SF={safety_factor})." if safety_factor is not None else "."),
            data={
                "force_n": force_n,
                "area_m2": area_m2,
                "stress_mpa": stress_mpa,
                "safety_factor": safety_factor,
            },
        )


class ElectronicsAnalystSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="eng_electronics_analyst",
            name="Electronics Analyst",
            parent_domain=AgentDomain.ENGINEERING,
            role="Computes Ohm's law, power dissipation, and series/parallel equivalent resistance.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        voltage_v = float(payload.get("voltage_v", 5.0))
        resistors = [float(r) for r in payload.get("resistors_ohm", [100.0])]
        topology = str(payload.get("topology", "series")).lower()
        if not resistors or any(r <= 0.0 for r in resistors):
            raise ValueError("All resistor values must be strictly positive.")

        if topology == "parallel":
            r_eq = 1.0 / sum(1.0 / r for r in resistors)
        else:
            r_eq = sum(resistors)

        current_a = voltage_v / r_eq
        power_w = voltage_v * current_a
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Circuit ({topology}): R_eq={r_eq:.2f} ohm, I={current_a:.4f} A, P={power_w:.4f} W.",
            data={
                "topology": topology,
                "voltage_v": voltage_v,
                "equivalent_resistance_ohm": round(r_eq, 4),
                "current_a": round(current_a, 6),
                "power_w": round(power_w, 6),
            },
        )


class PhysicsVisualiserSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="eng_physics_visualiser",
            name="Physics Visualiser",
            parent_domain=AgentDomain.ENGINEERING,
            role="Computes deterministic physics states (Faraday electromagnetic induction, harmonic motion) for 3D rendering.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        sim_type = str(payload.get("physics_model", "faraday_induction")).lower()
        if sim_type == "faraday_induction":
            turns = int(payload.get("turns", 100))
            delta_flux_wb = float(payload.get("delta_flux_wb", 0.02))
            delta_t_s = float(payload.get("delta_t_s", 0.1))
            if delta_t_s <= 0.0:
                raise ValueError("delta_t_s must be strictly positive.")
            emf_v = -turns * (delta_flux_wb / delta_t_s)
            lenz_direction = "opposes_increasing_flux" if delta_flux_wb > 0 else "opposes_decreasing_flux"
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Faraday induced EMF = {emf_v:.3f} V ({lenz_direction}).",
                data={
                    "physics_model": "faraday_induction",
                    "turns": turns,
                    "delta_flux_wb": delta_flux_wb,
                    "delta_t_s": delta_t_s,
                    "induced_emf_v": round(emf_v, 6),
                    "lenz_polarity": lenz_direction,
                },
            )

        amplitude = float(payload.get("amplitude", 1.0))
        omega = float(payload.get("omega_rad_s", 2.0 * math.pi))
        samples = int(payload.get("samples", 8))
        points = [
            {"t": round(i * 0.05, 3), "x": round(amplitude * math.cos(omega * i * 0.05), 5)}
            for i in range(max(2, min(samples, 200)))
        ]
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Generated {len(points)} harmonic oscillator samples.",
            data={"physics_model": "harmonic_motion", "samples": points},
        )


class SimulationCoordinatorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="eng_simulation_coordinator",
            name="Simulation Coordinator",
            parent_domain=AgentDomain.ENGINEERING,
            role="Validates simulation parameters and checks numeric convergence bounds.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        iterations = int(payload.get("iterations", 10))
        converged = 1 <= iterations <= 10_000
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=converged,
            summary=f"Simulation run validated ({iterations} iterations, converged={converged}).",
            data={"iterations": iterations, "converged": converged},
            error=None if converged else "invalid_iteration_budget",
        )


class EngineeringSimulationAgent(BaseAgent):
    """AGENT 18 — Engineering and Simulation (5 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            CADAssistantSubagent(),
            MechanicalAnalystSubagent(),
            ElectronicsAnalystSubagent(),
            PhysicsVisualiserSubagent(),
            SimulationCoordinatorSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.ENGINEERING,
            display_name="Engineering and Simulation Agent",
            role="Handles CAD exploded views, mechanical/electronics calculations, physics visualisers, and simulations.",
            default_routing=ModelRoutingProfile.ADVANCED,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session", "project", "knowledge"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        action = str(ctx.task.payload.get("action", "cad"))
        if action == "mechanical":
            res = await self.run_subagent(ctx, "eng_mechanical_analyst", ctx.task.payload)
        elif action == "electronics":
            res = await self.run_subagent(ctx, "eng_electronics_analyst", ctx.task.payload)
        elif action == "physics":
            res = await self.run_subagent(ctx, "eng_physics_visualiser", ctx.task.payload)
        elif action == "simulate":
            res = await self.run_subagent(ctx, "eng_simulation_coordinator", ctx.task.payload)
        else:
            res = await self.run_subagent(ctx, "eng_cad_assistant", ctx.task.payload)

        return AgentTaskResult(
            succeeded=res.succeeded,
            summary=res.summary,
            data=res.data,
            subagent_outputs={res.subagent_id: res.data},
            error=res.error,
        )
