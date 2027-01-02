from __future__ import annotations

import asyncio
from collections.abc import Callable
import os
from pathlib import Path
import random
import time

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
    auto_schedule_enabled: bool = True
    jitter_fraction: float = 0.10
    idle_backoff_multiplier: float = 3.0
    lockdown_recheck_seconds: float = 5.0

    @classmethod
    def from_env(cls, dotenv_path: Path | None = None) -> LiveConnectorsConfig:
        file_vars = _parse_dotenv(dotenv_path) if dotenv_path is not None else {}

        def get(key: str, default: str = "") -> str:
            return (os.environ.get(key) or file_vars.get(key) or default).strip()

        raw_auto = get("LIVE_FEEDS_AUTO_POLL", "true").lower()
        return cls(
            city_name=get("JARVIS_HOME_CITY", "Hyderabad") or "Hyderabad",
            latitude=float(get("JARVIS_HOME_LAT", "17.3850") or "17.3850"),
            longitude=float(get("JARVIS_HOME_LON", "78.4867") or "78.4867"),
            twelve_data_api_key=get("TWELVE_DATA_API_KEY", ""),
            football_data_api_key=get("FOOTBALL_DATA_API_KEY", ""),
            cricapi_key=get("CRICAPI_KEY", ""),
            auto_schedule_enabled=raw_auto not in {"0", "false", "no", "off"},
        )


def compute_next_interval_seconds(
    base_ttl_seconds: float,
    *,
    has_active_clients: bool,
    jitter_fraction: float = 0.10,
    idle_backoff_multiplier: float = 3.0,
    rng: Callable[[float, float], float] = random.uniform,
) -> float:
    """Computes sleep-aware polling interval with ±jitter and idle backoff when HUD is inactive."""
    base = max(1.0, float(base_ttl_seconds))
    multiplier = 1.0 if has_active_clients else max(1.0, float(idle_backoff_multiplier))
    jitter_span = max(0.0, min(0.5, float(jitter_fraction)))
    factor = 1.0 + rng(-jitter_span, jitter_span)
    return max(0.1, round(base * multiplier * factor, 3))


class LiveFeedCoordinator:
    """Layer 5 orchestrator polling verified external connectors with jitter, idle backoff & lockdown pause."""

    def __init__(
        self,
        bus: EventBus,
        security: SecurityRuntime,
        *,
        connectors: list[BaseLiveConnector],
        auto_schedule_enabled: bool = False,
        jitter_fraction: float = 0.10,
        idle_backoff_multiplier: float = 3.0,
        lockdown_recheck_seconds: float = 5.0,
        active_clients_provider: Callable[[], int] | None = None,
    ) -> None:
        self._bus = bus
        self._security = security
        self._connectors: dict[str, BaseLiveConnector] = {c.widget_id: c for c in connectors}
        self._latest: dict[str, LiveConnectorResult] = {}
        self._auto_schedule_enabled = auto_schedule_enabled
        self._jitter_fraction = jitter_fraction
        self._idle_backoff_multiplier = idle_backoff_multiplier
        self._lockdown_recheck_seconds = lockdown_recheck_seconds
        self._active_clients_provider = active_clients_provider

        self._started = False
        self._scheduler_task: asyncio.Task[None] | None = None
        self._wake_event = asyncio.Event()
        self._next_due_mono: dict[str, float] = {}
        self._poll_cycles_completed = 0

    def set_active_clients_provider(self, provider: Callable[[], int] | None) -> None:
        self._active_clients_provider = provider

    @property
    def is_scheduler_running(self) -> bool:
        return self._scheduler_task is not None and not self._scheduler_task.done()

    @property
    def poll_cycles_completed(self) -> int:
        return self._poll_cycles_completed

    def list_connector_ids(self) -> list[str]:
        return [c.connector_id for c in self._connectors.values()]

    def latest_results(self) -> dict[str, LiveConnectorResult]:
        return dict(self._latest)

    def has_active_clients(self) -> bool:
        if self._active_clients_provider is None:
            return True
        return int(self._active_clients_provider()) > 0

    def wake_scheduler(self) -> None:
        """Immediately wakes the idle-throttled loop (e.g. on deck.auto_surface or WS connect)."""
        now = time.monotonic()
        for widget_id in self._connectors:
            self._next_due_mono[widget_id] = now
        self._wake_event.set()

    def _is_frozen(self) -> bool:
        return bool(
            self._security.lockdown.is_active
            and self._security.lockdown.state.outbound_integrations_frozen
        )

    def _compute_delay(self, widget_id: str) -> float:
        connector = self._connectors[widget_id]
        return compute_next_interval_seconds(
            connector.ttl_seconds,
            has_active_clients=self.has_active_clients(),
            jitter_fraction=self._jitter_fraction,
            idle_backoff_multiplier=self._idle_backoff_multiplier,
        )

    async def start(self) -> None:
        self._started = True
        if self._auto_schedule_enabled:
            self.start_scheduler()

    async def stop(self) -> None:
        await self.stop_scheduler()
        self._started = False

    def start_scheduler(self) -> None:
        if self.is_scheduler_running:
            return
        now = time.monotonic()
        # Schedule initial stagger with jitter so all connectors do not stampede at t=0
        for widget_id in self._connectors:
            if widget_id not in self._next_due_mono:
                self._next_due_mono[widget_id] = now + self._compute_delay(widget_id)
        self._wake_event.clear()
        self._scheduler_task = asyncio.create_task(self._scheduler_loop())

    async def stop_scheduler(self) -> None:
        task = self._scheduler_task
        self._scheduler_task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except BaseException:
                pass

    async def run_due_polls_once(self) -> dict[str, LiveConnectorResult]:
        """Executes any connectors whose jittered TTL deadline has arrived; pauses during lockdown."""
        if self._is_frozen():
            return {}
        now = time.monotonic()
        due_ids = [
            wid
            for wid in self._connectors
            if self._next_due_mono.get(wid, 0.0) <= now
        ]
        if not due_ids:
            return {}

        polled: dict[str, LiveConnectorResult] = {}
        for wid in due_ids:
            res = await self.poll_widget(wid, force=False)
            polled[wid] = res
            self._next_due_mono[wid] = time.monotonic() + self._compute_delay(wid)
        self._poll_cycles_completed += 1
        return polled

    async def _scheduler_loop(self) -> None:
        try:
            while self._started:
                if self._is_frozen():
                    await self._wait_or_wake(self._lockdown_recheck_seconds)
                    continue

                await self.run_due_polls_once()

                if not self._next_due_mono:
                    await self._wait_or_wake(self._lockdown_recheck_seconds)
                    continue
                now = time.monotonic()
                soonest = min(self._next_due_mono.values())
                sleep_for = max(0.05, min(60.0, soonest - now))
                await self._wait_or_wake(sleep_for)
        except asyncio.CancelledError:
            return

    async def _wait_or_wake(self, timeout_seconds: float) -> None:
        self._wake_event.clear()
        try:
            await asyncio.wait_for(self._wake_event.wait(), timeout=timeout_seconds)
        except TimeoutError:
            pass

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "LiveFeedCoordinator is stopped."
        return (
            True,
            f"LiveFeedCoordinator active (connectors={len(self._connectors)}, "
            f"cached={len(self._latest)}, scheduler={self.is_scheduler_running}, "
            f"cycles={self._poll_cycles_completed}, lockdown={self._security.lockdown.is_active}).",
        )

    async def poll_widget(self, widget_id: str, *, force: bool = False) -> LiveConnectorResult:
        connector = self._connectors.get(widget_id)
        if connector is None:
            raise ValueError(f"Unknown live connector widget_id '{widget_id}'.")
        res = await connector.poll(force=force)
        self._latest[widget_id] = res
        self._next_due_mono[widget_id] = time.monotonic() + self._compute_delay(widget_id)
        await self._publish_result(res)
        return res

    async def poll_all(self, *, force: bool = False) -> dict[str, LiveConnectorResult]:
        results = await asyncio.gather(
            *(c.poll(force=force) for c in self._connectors.values())
        )
        out: dict[str, LiveConnectorResult] = {}
        now = time.monotonic()
        for res in results:
            self._latest[res.widget_id] = res
            out[res.widget_id] = res
            self._next_due_mono[res.widget_id] = now + self._compute_delay(res.widget_id)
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
    active_clients_provider: Callable[[], int] | None = None,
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
    coordinator = LiveFeedCoordinator(
        bus=bus,
        security=security,
        connectors=connectors,
        auto_schedule_enabled=cfg.auto_schedule_enabled,
        jitter_fraction=cfg.jitter_fraction,
        idle_backoff_multiplier=cfg.idle_backoff_multiplier,
        lockdown_recheck_seconds=cfg.lockdown_recheck_seconds,
        active_clients_provider=active_clients_provider,
    )
    kernel.register_service(
        ServiceDescriptor(
            name="integrations_live_feed_coordinator",
            layer=KernelLayer.INTEGRATIONS,
            dependencies=("event_bus", "security_runtime"),
            required=False,
            description="Keyless + optional-key live connectors with jittered sleep-aware scheduler.",
            startup=coordinator.start,
            shutdown=coordinator.stop,
            health_check=coordinator.health_check,
        )
    )
    return coordinator
