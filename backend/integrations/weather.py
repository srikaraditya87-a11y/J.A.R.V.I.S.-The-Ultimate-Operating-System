from __future__ import annotations

from jarvis_contracts import ConnectorStatus, DataFreshness

from backend.security import SecurityRuntime

from .base import BaseHTTPTransport, BaseLiveConnector, LiveConnectorResult

_WMO_CODES: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    51: "Light drizzle",
    61: "Light rain",
    63: "Moderate rain",
    65: "Heavy rain",
    80: "Rain showers",
    95: "Thunderstorm",
}


class OpenMeteoWeatherConnector(BaseLiveConnector):
    """Keyless live weather + air quality connector defaulting to Hyderabad, India."""

    connector_id = "connector_open_meteo"
    widget_id = "weather_hyderabad"
    label = "Hyderabad Weather & AQI"
    ttl_seconds = 600.0

    def __init__(
        self,
        *,
        transport: BaseHTTPTransport,
        security: SecurityRuntime,
        city_name: str = "Hyderabad",
        latitude: float = 17.3850,
        longitude: float = 78.4867,
    ) -> None:
        super().__init__(transport=transport, security=security)
        self._city_name = city_name
        self._lat = latitude
        self._lon = longitude

    async def _fetch_live(self) -> LiveConnectorResult:
        forecast_url = (
            "https://api.open-meteo.com/v1/forecast"
            f"?latitude={self._lat}&longitude={self._lon}"
            "&current=temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code"
            "&timezone=Asia%2FKolkata"
        )
        aqi_url = (
            "https://air-quality-api.open-meteo.com/v1/air-quality"
            f"?latitude={self._lat}&longitude={self._lon}"
            "&current=us_aqi,pm2_5,pm10"
            "&timezone=Asia%2FKolkata"
        )

        f_resp = await self._transport.get(forecast_url)
        f_data = f_resp.json()
        cur = f_data.get("current") or {}
        temp_c = cur.get("temperature_2m")
        if temp_c is None:
            raise ValueError("Open-Meteo response missing temperature_2m.")

        wmo_code = int(cur.get("weather_code", 0))
        condition = _WMO_CODES.get(wmo_code, f"WMO {wmo_code}")

        us_aqi = None
        pm25 = None
        try:
            a_resp = await self._transport.get(aqi_url)
            a_cur = (a_resp.json().get("current")) or {}
            us_aqi = a_cur.get("us_aqi")
            pm25 = a_cur.get("pm2_5")
        except Exception:
            pass

        aqi_str = f" · AQI {us_aqi}" if us_aqi is not None else ""
        summary = f"{self._city_name}: {temp_c}°C, {condition}{aqi_str}"
        return LiveConnectorResult(
            connector_id=self.connector_id,
            widget_id=self.widget_id,
            label=f"{self._city_name} Weather & AQI",
            freshness=DataFreshness.LIVE,
            status=ConnectorStatus.READ_TESTED,
            summary=summary,
            payload={
                "city": self._city_name,
                "latitude": self._lat,
                "longitude": self._lon,
                "temperature_c": float(temp_c),
                "feels_like_c": cur.get("apparent_temperature"),
                "humidity_pct": cur.get("relative_humidity_2m"),
                "wind_kmh": cur.get("wind_speed_10m"),
                "wmo_code": wmo_code,
                "condition": condition,
                "us_aqi": us_aqi,
                "pm2_5": pm25,
            },
        )
