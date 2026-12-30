from __future__ import annotations

import asyncio
import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from jarvis_contracts import KernelLayer

from backend.bus import BusEvent, EventBus, StreamChannel
from backend.kernel import JarvisKernel, ServiceDescriptor
from backend.security import SecurityRuntime

from .base import BaseHTTPTransport, BaseLiveConnector, LiveConnectorResult, UrllibHTTPTransport
from .markets import UniversalMarketsConnector
from .news import VerifiedRSSNewsConnector
from .sports import UniversalSportsConnector
from .weather import OpenMeteoWeatherConnector


def _parse_dotenv(dotenv_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not dotenv_path.is_file():
        return values
    for raw in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        val = v.strip()
        if " #" in val and not (val.startswith('"') or val.startswith("'")):
            val = val.split(" #", 1)[0].strip()
        values[k.strip()] = val.strip('"').strip("'")
    return values


class LiveConnectorsConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    city_name: str = "Hyderabad"
    latitude: float = 17.3850
    longitude: float = 78.4867
    twelve_data_api_key: str = ""
    football_data_api_key: str = ""
    cricapi_key: str = ""

    @classmethod
    def from_env(cls, dotenv_path: Path | None = None) -> LiveConnectorsConfig:
        file_vars = _parse_dotenv(dotenv_path) if dotenv_path is not None else {}

        def get(key: str, default: str = "") -> str:
            return (os.environ.get(key) or file_vars.get(key) or default).strip()

        return cls(
            city_name=get("JARVIS_HOME_CITY", "Hyderabad") or "Hyderabad",
            latitude=float(get("JARVIS_HOME_LAT", "17.3850") or "17.3850"),
            longitude=float(get("JARVIS_HOME_LON", "78.4867") or "78.4867"),
            twelve_data_api_key=get("TWELVE_DATA_API_KEY", ""),
            football_data_api_key=get("FOOTBALL_DATA_API_KEY", ""),
            cricapi_key=get("CRICAPI_KEY", ""),
        )


class LiveFeedCoordinator:
    """Layer 5 orchestrator polling verified external connectors and publishing StreamChannel.LIVE_FEEDS."""

    def __init__(
        self,
        bus: EventBus,
        security: SecurityRuntime,
        *,
        connectors: list[BaseLiveConnector],
    ) -> None:
        self._bus = bus
        self._security = security
        self._connectors: dict[str, BaseLiveConnector] = {c.widget_id: c for c in connectors}
        self._latest: dict[str, LiveConnectorResult] = {}
        self._started = False

    def list_connector_ids(self) -> list[str]:
        return [c.connector_id for c in self._connectors.values()]

    def latest_results(self) -> dict[str, LiveConnectorResult]:
        return dict(self._latest)

    async def start(self) -> None:
        self._started = True

    async def stop(self) -> None:
        self._started = False

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "LiveFeedCoordinator is stopped."
        return (
            True,
            f"LiveFeedCoordinator active (connectors={len(self._connectors)}, "
            f"cached={len(self._latest)}, lockdown={self._security.lockdown.is_active}).",
        )

    async def poll_widget(self, widget_id: str, *, force: bool = False) -> LiveConnectorResult:
        connector = self._connectors.get(widget_id)
        if connector is None:
            raise ValueError(f"Unknown live connector widget_id '{widget_id}'.")
        res = await connector.poll(force=force)
        self._latest[widget_id] = res
        await self._publish_result(res)
        return res

    async def poll_all(self, *, force: bool = False) -> dict[str, LiveConnectorResult]:
        results = await asyncio.gather(
            *(c.poll(force=force) for c in self._connectors.values())
        )
        out: dict[str, LiveConnectorResult] = {}
        for res in results:
            self._latest[res.widget_id] = res
            out[res.widget_id] = res
            await self._publish_result(res)
        return out

    async def _publish_result(self, result: LiveConnectorResult) -> None:
        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.LIVE_FEEDS,
                    event_type="live_feed.updated",
                    producer=result.connector_id,
                    payload=result.model_dump(mode="json"),
                )
            )


def register_live_feed_service(
    kernel: JarvisKernel,
    bus: EventBus,
    security: SecurityRuntime,
    *,
    config: LiveConnectorsConfig | None = None,
    transport: BaseHTTPTransport | None = None,
) -> LiveFeedCoordinator:
    """Wires LiveFeedCoordinator (Weather, Markets, News, Sports) into JarvisKernel at Layer 5."""
    cfg = config or LiveConnectorsConfig()
    http = transport or UrllibHTTPTransport()
    connectors: list[BaseLiveConnector] = [
        OpenMeteoWeatherConnector(
            transport=http,
            security=security,
            city_name=cfg.city_name,
            latitude=cfg.latitude,
            longitude=cfg.longitude,
        ),
        UniversalMarketsConnector(
            transport=http,
            security=security,
            twelve_data_api_key=cfg.twelve_data_api_key,
        ),
        VerifiedRSSNewsConnector(
            transport=http,
            security=security,
        ),
        UniversalSportsConnector(
            transport=http,
            security=security,
            football_api_key=cfg.football_data_api_key,
            cricapi_key=cfg.cricapi_key,
        ),
    ]
    coordinator = LiveFeedCoordinator(bus=bus, security=security, connectors=connectors)
    kernel.register_service(
        ServiceDescriptor(
            name="integrations_live_feed_coordinator",
            layer=KernelLayer.INTEGRATIONS,
            dependencies=("event_bus", "security_runtime"),
            required=False,
            description="Keyless + optional-key live connectors (Open-Meteo, Binance/Twelve Data, RSS, Sports).",
            startup=coordinator.start,
            shutdown=coordinator.stop,
            health_check=coordinator.health_check,
        )
    )
    return coordinator
