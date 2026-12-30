from __future__ import annotations

import math
from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    DataFreshness,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult

# Seeded reference coordinates matching config/world_clocks.yaml
_KNOWN_LOCATIONS: dict[str, tuple[float, float]] = {
    "hyderabad": (17.3850, 78.4867),
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "new delhi": (28.6139, 77.2090),
    "london": (51.5072, -0.1276),
    "new york": (40.7128, -74.0060),
    "tokyo": (35.6762, 139.6503),
    "sydney": (-33.8688, 151.2093),
    "johannesburg": (-26.2041, 28.0473),
    "sao paulo": (-23.5505, -46.6333),
}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r_km = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r_km * math.asin(math.sqrt(a)), 2)


class LocationResolverSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="nav_location_resolver",
            name="Location Resolver",
            parent_domain=AgentDomain.NAVIGATION,
            role="Resolves known city names or explicit coordinates into lat/lon pairs.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        if "lat" in payload and "lon" in payload:
            coords = (float(payload["lat"]), float(payload["lon"]))
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary="Resolved explicit coordinates.",
                data={"label": str(payload.get("label", "custom")), "lat": coords[0], "lon": coords[1]},
            )
        name = str(payload.get("place", "")).strip().lower()
        if name in _KNOWN_LOCATIONS:
            lat, lon = _KNOWN_LOCATIONS[name]
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Resolved '{name}' to ({lat}, {lon}).",
                data={"label": name, "lat": lat, "lon": lon},
            )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=False,
            summary=f"Location '{name}' unavailable offline.",
            data={"status": DataFreshness.UNAVAILABLE.value},
            error="location_not_resolved_offline",
        )


class RoutePlannerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="nav_route_planner",
            name="Route Planner",
            parent_domain=AgentDomain.NAVIGATION,
            role="Computes exact geodesic distance and flags live traffic availability honestly.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        origin = payload["origin"]
        dest = payload["destination"]
        dist_km = haversine_km(origin["lat"], origin["lon"], dest["lat"], dest["lon"])
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Great-circle distance {origin['label']} -> {dest['label']}: {dist_km} km.",
            data={
                "origin": origin,
                "destination": dest,
                "straight_line_km": dist_km,
                "live_traffic_eta": None,
                "live_traffic_status": DataFreshness.UNAVAILABLE.value,
                "note": "Exact great-circle math; live road traffic requires active Maps connector.",
            },
        )


class GeographicResearcherSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="nav_geographic_researcher",
            name="Geographic Researcher",
            parent_domain=AgentDomain.NAVIGATION,
            role="Provides structured geographic metadata for known reference hubs.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"{len(_KNOWN_LOCATIONS)} local reference hubs indexed.",
            data={"indexed_hubs": sorted(_KNOWN_LOCATIONS.keys())},
        )


class MapAnalystSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="nav_map_analyst",
            name="Map Analyst",
            parent_domain=AgentDomain.NAVIGATION,
            role="Prepares 3D Earth marker pin coordinates for the Command Deck.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        pins = [
            {"label": p["label"], "latitude": p["lat"], "longitude": p["lon"]}
            for p in payload.get("points", [])
        ]
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Prepared {len(pins)} 3D globe marker pin(s).",
            data={"globe_pins": pins},
        )


class NavigationAgent(BaseAgent):
    """AGENT 05 — Navigation and Location (4 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            RoutePlannerSubagent(),
            GeographicResearcherSubagent(),
            LocationResolverSubagent(),
            MapAnalystSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.NAVIGATION,
            display_name="Navigation and Location Agent",
            role="Resolves locations, computes distances, and prepares 3D Earth marker overlays.",
            default_routing=ModelRoutingProfile.FAST,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session",),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        origin_place = ctx.task.payload.get("origin", "hyderabad")
        dest_place = ctx.task.payload.get("destination")
        if not dest_place:
            geo = await self.run_subagent(ctx, "nav_geographic_researcher", {})
            return AgentTaskResult(
                succeeded=True,
                summary=geo.summary,
                data=geo.data,
                subagent_outputs={geo.subagent_id: geo.data},
            )

        orig_res = await self.run_subagent(ctx, "nav_location_resolver", {"place": origin_place})
        dest_res = await self.run_subagent(ctx, "nav_location_resolver", {"place": dest_place})
        if not (orig_res.succeeded and dest_res.succeeded):
            return AgentTaskResult(
                succeeded=False,
                summary="One or more locations could not be resolved offline.",
                data={"origin": orig_res.data, "destination": dest_res.data},
                error="location_resolution_unavailable",
            )

        route = await self.run_subagent(
            ctx,
            "nav_route_planner",
            {"origin": orig_res.data, "destination": dest_res.data},
        )
        pins = await self.run_subagent(
            ctx, "nav_map_analyst", {"points": [orig_res.data, dest_res.data]}
        )
        return AgentTaskResult(
            succeeded=True,
            summary=route.summary,
            data={**route.data, **pins.data},
            subagent_outputs={
                orig_res.subagent_id: orig_res.data,
                route.subagent_id: route.data,
                pins.subagent_id: pins.data,
            },
        )
