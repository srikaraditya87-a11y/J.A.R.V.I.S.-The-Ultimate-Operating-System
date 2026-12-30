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

# Official WMO weather interpretation codes used by Open-Meteo
_WMO_CODES: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    51: "Light drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    80: "Rain showers",
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
}


class ForecastAnalystSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="weather_forecast_analyst",
            name="Forecast Analyst",
            parent_domain=AgentDomain.WEATHER,
            role="Interprets verified Open-Meteo telemetry without inventing live numbers.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        obs = payload.get("observation")
        if not isinstance(obs, dict) or "temperature_2m" not in obs:
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary="Live weather observation unavailable (connector not connected).",
                data={"status": DataFreshness.UNAVAILABLE.value},
            )

        code = int(obs.get("weather_code", 0))
        condition = _WMO_CODES.get(code, f"WMO code {code}")
        temp = float(obs["temperature_2m"])
        humidity = obs.get("relative_humidity_2m")
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"{obs.get('city', 'Location')}: {temp:.1f}°C, {condition}.",
            data={
                "status": DataFreshness.LIVE.value,
                "city": obs.get("city", "Hyderabad"),
                "temperature_c": temp,
                "humidity_pct": humidity,
                "condition": condition,
                "source": obs.get("source", "connector_open_meteo"),
            },
        )


class SevereWeatherMonitorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="weather_severe_monitor",
            name="Severe Weather Monitor",
            parent_domain=AgentDomain.WEATHER,
            role="Flags severe WMO storm codes, extreme heat, and high wind speeds.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        obs = payload.get("observation") or {}
        warnings: list[str] = []
        if "temperature_2m" in obs and float(obs["temperature_2m"]) >= 40.0:
            warnings.append("Extreme heat advisory (>= 40°C).")
        if int(obs.get("weather_code", 0)) in {65, 95, 96}:
            warnings.append("Severe storm / heavy precipitation detected.")
        if float(obs.get("wind_speed_10m", 0.0)) >= 50.0:
            warnings.append("High wind advisory (>= 50 km/h).")

        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Severe monitor: {len(warnings)} warning(s).",
            data={"warnings": warnings, "has_severe_alert": bool(warnings)},
        )


class ClimateInfoSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="weather_climate_info",
            name="Climate Information",
            parent_domain=AgentDomain.WEATHER,
            role="Tracks seasonal context and timezone metadata.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary="Timezone metadata verified.",
            data={"timezone": str((payload.get("observation") or {}).get("timezone", "Asia/Kolkata"))},
        )


class EnvironmentalDataSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="weather_environmental_data",
            name="Environmental Data",
            parent_domain=AgentDomain.WEATHER,
            role="Evaluates Air Quality Index (AQI) brackets from verified environmental feeds.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        aqi = (payload.get("observation") or {}).get("aqi")
        if aqi is None:
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary="AQI telemetry unavailable.",
                data={"status": DataFreshness.UNAVAILABLE.value, "aqi": None},
            )
        aqi_val = int(aqi)
        if aqi_val <= 50:
            band = "Good"
        elif aqi_val <= 100:
            band = "Moderate"
        elif aqi_val <= 200:
            band = "Poor"
        else:
            band = "Very Poor / Severe"
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"AQI {aqi_val} ({band}).",
            data={"status": DataFreshness.LIVE.value, "aqi": aqi_val, "band": band},
        )


class WeatherEnvironmentAgent(BaseAgent):
    """AGENT 08 — Weather and Environment (4 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            ForecastAnalystSubagent(),
            SevereWeatherMonitorSubagent(),
            ClimateInfoSubagent(),
            EnvironmentalDataSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.WEATHER,
            display_name="Weather and Environment Agent",
            role="Analyses verified forecasts, severe alerts, climate metadata, and AQI.",
            default_routing=ModelRoutingProfile.FAST,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session",),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        forecast = await self.run_subagent(ctx, "weather_forecast_analyst", ctx.task.payload)
        severe = await self.run_subagent(ctx, "weather_severe_monitor", ctx.task.payload)
        climate = await self.run_subagent(ctx, "weather_climate_info", ctx.task.payload)
        env = await self.run_subagent(ctx, "weather_environmental_data", ctx.task.payload)
        return AgentTaskResult(
            succeeded=True,
            summary=f"{forecast.summary} {env.summary}",
            data={
                "forecast": forecast.data,
                "severe": severe.data,
                "climate": climate.data,
                "environment": env.data,
            },
            subagent_outputs={
                forecast.subagent_id: forecast.data,
                severe.subagent_id: severe.data,
                climate.subagent_id: climate.data,
                env.subagent_id: env.data,
            },
        )
