from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import os
from pathlib import Path
import platform
import re
import shutil
from typing import Any
from uuid import UUID

from jarvis_contracts import (
    ConversationMode,
    DataFreshness,
    DeckLayoutSnapshot,
    FeatureFlag,
    InterruptSource,
    VisualEnvironment,
    WorkspaceId,
)

from backend.agents import AgentRuntime
from backend.bus import BusEvent, EventBus, StreamChannel
from backend.kernel import JarvisKernel
from backend.orchestrator import PersonalityEngine
from backend.security import SecurityRuntime
from backend.storage import StorageContainer
from backend.voice import VoiceInterruptionController, VoicePipelineCoordinator

from .models import (
    DeckClientCommand,
    DeckCommandResult,
    DeckCommandType,
    DeckTelemetryFrame,
    DeckVisualState,
    DeckWSMessage,
    FeedWidgetStatus,
)

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_ALLOWED_LOCAL_ORIGINS = frozenset(
    {
        "http://127.0.0.1:3000",
        "http://localhost:3000",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "tauri://localhost",
        "https://tauri.localhost",
    }
)
_ALLOWED_LOCAL_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


def _collect_live_host_vitals() -> dict[str, Any]:
    usage = shutil.disk_usage(".")
    disk_used_pct = round((usage.used / usage.total) * 100.0, 1) if usage.total > 0 else 0.0
    vitals: dict[str, Any] = {
        "os": platform.system(),
        "logical_cores": os.cpu_count() or 0,
        "disk_used_pct": disk_used_pct,
        "disk_free_gb": round(usage.free / (1024**3), 2),
    }
    if hasattr(os, "getloadavg"):
        try:
            load1, _, _ = os.getloadavg()
            cores = max(1, vitals["logical_cores"])
            vitals["cpu_load_pct"] = round(min(100.0, (load1 / cores) * 100.0), 1)
        except OSError:
            pass
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        kv: dict[str, int] = {}
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                kv[parts[0].rstrip(":")] = int(parts[1]) * 1024
        total = kv.get("MemTotal", 0)
        avail = kv.get("MemAvailable", kv.get("MemFree", 0))
        if total > 0:
            vitals["ram_used_pct"] = round(((total - avail) / total) * 100.0, 1)
    return vitals


def default_honest_feed_widgets() -> list[FeedWidgetStatus]:
    """Baseline Command Deck HUD widgets — honestly UNAVAILABLE until Phase 10 connectors push live ticks."""
    return [
        FeedWidgetStatus(
            widget_id="weather_hyderabad",
            label="Hyderabad Weather & AQI",
            freshness=DataFreshness.UNAVAILABLE,
            source="connector_open_meteo",
            summary="Unavailable (live connector not yet polled)",
        ),
        FeedWidgetStatus(
            widget_id="markets_universal",
            label="Global & Indian Markets",
            freshness=DataFreshness.UNAVAILABLE,
            source="connector_binance_spot",
            summary="Unavailable (live market feed inactive)",
        ),
        FeedWidgetStatus(
            widget_id="sports_universal",
            label="Universal Live Sports",
            freshness=DataFreshness.UNAVAILABLE,
            source="connector_football_data",
            summary="Unavailable (sports API key unset or offline)",
        ),
        FeedWidgetStatus(
            widget_id="news_global",
            label="Global & India News",
            freshness=DataFreshness.UNAVAILABLE,
            source="connector_rss_feeds",
            summary="Unavailable (RSS reader not yet polled)",
        ),
    ]


class DeckTelemetryHub:
    """Fan-out pub/sub hub bridging Layer 2 EventBus streams to WebSocket Deck clients."""

    def __init__(self, bus: EventBus, *, max_client_queue: int = 256) -> None:
        self._bus = bus
        self._max_client_queue = max_client_queue
        self._clients: set[asyncio.Queue[DeckWSMessage]] = set()
        self._pump_tasks: list[asyncio.Task[None]] = []
        self._running = False

    @property
    def client_count(self) -> int:
        return len(self._clients)

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        for stream in (
            StreamChannel.VOICE_EVENTS,
            StreamChannel.TASK_LIFECYCLE,
            StreamChannel.LIVE_FEEDS,
            StreamChannel.SECURITY_AUDIT,
            StreamChannel.TELEMETRY_60HZ,
        ):
            self._pump_tasks.append(asyncio.create_task(self._pump_stream(stream)))

    async def stop(self) -> None:
        self._running = False
        for task in self._pump_tasks:
            task.cancel()
        for task in self._pump_tasks:
            try:
                await task
            except BaseException:
                pass
        self._pump_tasks.clear()
        self._clients.clear()

    @asynccontextmanager
    async def connect_client(self) -> AsyncIterator[asyncio.Queue[DeckWSMessage]]:
        queue: asyncio.Queue[DeckWSMessage] = asyncio.Queue(maxsize=self._max_client_queue)
        self._clients.add(queue)
        try:
            yield queue
        finally:
            self._clients.discard(queue)

    async def broadcast(self, message: DeckWSMessage) -> int:
        delivered = 0
        for queue in list(self._clients):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            queue.put_nowait(message)
            delivered += 1
        return delivered

    async def _pump_stream(self, stream: StreamChannel) -> None:
        if not self._bus.is_running:
            return
        try:
            async with self._bus.subscribe(stream) as queue:
                while self._running:
                    bus_event: BusEvent = await queue.get()
                    msg = DeckWSMessage(
                        message_type="bus_event",
                        channel=stream.value,
                        payload={
                            "event_id": str(bus_event.event_id),
                            "event_type": bus_event.event_type,
                            "producer": bus_event.producer,
                            "data": bus_event.payload,
                            "published_at": bus_event.published_at.isoformat(),
                        },
                    )
                    await self.broadcast(msg)
        except asyncio.CancelledError:
            return


class CommandDeckGateway:
    """Layer 6 API and WebSocket coordinator for the 3D Command Deck."""

    def __init__(
        self,
        *,
        kernel: JarvisKernel,
        storage: StorageContainer,
        bus: EventBus,
        security: SecurityRuntime,
        agents: AgentRuntime | None = None,
        personality: PersonalityEngine | None = None,
        interruption: VoiceInterruptionController | None = None,
        voice_pipeline: VoicePipelineCoordinator | None = None,
    ) -> None:
        self._kernel = kernel
        self._storage = storage
        self._bus = bus
        self._security = security
        self._agents = agents
        self._personality = personality
        self._interruption = interruption
        self._voice_pipeline = voice_pipeline

        self.hub = DeckTelemetryHub(bus)
        self._visual_state = DeckVisualState()
        self._feed_widgets: dict[str, FeedWidgetStatus] = {
            w.widget_id: w for w in default_honest_feed_widgets()
        }
        self._started = False

    @property
    def visual_state(self) -> DeckVisualState:
        return self._visual_state

    async def start(self) -> None:
        saved_state = await self._storage.settings.get_setting("deck.active_state")
        if isinstance(saved_state, dict):
            try:
                if "environment" in saved_state:
                    self._visual_state.environment = VisualEnvironment(saved_state["environment"])
                if "workspace" in saved_state:
                    self._visual_state.active_workspace = WorkspaceId(saved_state["workspace"])
            except ValueError:
                pass

        saved_theme = await self._storage.settings.get_setting("deck.theme")
        if isinstance(saved_theme, dict) and isinstance(saved_theme.get("accent_hex"), str):
            self._visual_state.accent_hex = saved_theme["accent_hex"]

        active_layout_id = await self._storage.settings.get_setting("deck.active_layout_id")
        if active_layout_id:
            try:
                snap = await self._storage.settings.get_layout(UUID(str(active_layout_id)))
                if snap is not None:
                    self._visual_state.active_layout_id = snap.layout_id
                    self._visual_state.manual_layout_locked = snap.manual_layout_locked
                    self._visual_state.reduced_motion = snap.reduced_motion
                    self._visual_state.high_contrast = snap.high_contrast
            except Exception:
                pass

        await self.hub.start()
        self._started = True

    async def stop(self) -> None:
        await self.hub.stop()
        self._started = False

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "CommandDeckGateway is stopped."
        return (
            True,
            f"CommandDeckGateway active (clients={self.hub.client_count}, "
            f"workspace={self._visual_state.active_workspace.value}, "
            f"env={self._visual_state.environment.value}).",
        )

    def update_feed_widget(self, widget: FeedWidgetStatus) -> None:
        self._feed_widgets[widget.widget_id] = widget

    def list_catalog(self) -> dict[str, Any]:
        return {
            "workspaces": [w.value for w in WorkspaceId],
            "environments": [e.value for e in VisualEnvironment],
            "conversation_modes": [m.value for m in ConversationMode],
            "feature_flags": {
                flag.value: enabled
                for flag, enabled in self._kernel.settings.feature_flags.items()
            },
        }

    async def build_telemetry_frame(self) -> DeckTelemetryFrame:
        health = await self._kernel.health_snapshot()
        incomplete_tasks = await self._storage.tasks.list_incomplete()
        pending_approvals = await self._storage.approvals.list_pending()
        vitals = await asyncio.to_thread(_collect_live_host_vitals)

        conv_mode = (
            self._personality.conversation_mode
            if self._personality is not None
            else ConversationMode.COMPANION_TALK_FIRST
        )
        voice_state = (
            self._voice_pipeline.state.value
            if self._voice_pipeline is not None
            else ("speaking" if (self._interruption and self._interruption.is_speaking) else "idle_listening")
        )
        agent_count = len(self._agents.list_registered_agents()) if self._agents is not None else 0

        return DeckTelemetryFrame(
            kernel_status=health.overall_status.value,
            visual_state=self._visual_state.model_copy(deep=True),
            conversation_mode=conv_mode,
            voice_state=voice_state,
            lockdown_active=self._security.lockdown.is_active,
            music_controls_enabled=self._kernel.settings.is_feature_enabled(
                FeatureFlag.MUSIC_CONTROLS
            ),
            laptop_navigation_status=(
                "ACTIVE"
                if self._kernel.settings.is_feature_enabled(FeatureFlag.LAPTOP_NAVIGATION_MODE)
                else "ON_HOLD"
            ),
            host_vitals=vitals,
            active_tasks_count=len(incomplete_tasks),
            pending_approvals_count=len(pending_approvals),
            registered_agents_count=agent_count,
            feed_widgets=list(self._feed_widgets.values()),
        )

    async def broadcast_telemetry_frame(self) -> DeckTelemetryFrame:
        frame = await self.build_telemetry_frame()
        await self.hub.broadcast(
            DeckWSMessage(
                message_type="telemetry_frame",
                channel="deck.telemetry",
                payload=frame.model_dump(mode="json"),
            )
        )
        return frame

    async def handle_command(self, command: DeckClientCommand) -> DeckCommandResult:
        cmd_type = command.command_type
        payload = command.payload

        try:
            if cmd_type == DeckCommandType.SWITCH_WORKSPACE:
                if self._visual_state.manual_layout_locked and bool(payload.get("automatic_adaptation", False)):
                    return DeckCommandResult(
                        command_id=command.command_id,
                        command_type=cmd_type,
                        succeeded=False,
                        message="Automatic workspace switch blocked: manual layout lock is enabled.",
                        error="manual_layout_locked",
                    )
                ws = WorkspaceId(str(payload["workspace"]))
                self._visual_state.active_workspace = ws
                await self._persist_visual_state()
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Active workspace switched to '{ws.value}'.",
                    data={"workspace": ws.value},
                )

            if cmd_type == DeckCommandType.SWITCH_ENVIRONMENT:
                if self._visual_state.manual_layout_locked and bool(payload.get("automatic_adaptation", False)):
                    return DeckCommandResult(
                        command_id=command.command_id,
                        command_type=cmd_type,
                        succeeded=False,
                        message="Automatic environment switch blocked: manual layout lock is enabled.",
                        error="manual_layout_locked",
                    )
                env = VisualEnvironment(str(payload["environment"]))
                self._visual_state.environment = env
                await self._persist_visual_state()
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Visual environment switched to '{env.value}'.",
                    data={"environment": env.value},
                )

            if cmd_type == DeckCommandType.SET_THEME:
                accent = str(payload.get("accent_hex", "")).strip()
                if not _HEX_COLOR_RE.match(accent):
                    raise ValueError(f"Invalid accent_hex '{accent}'; expected #RRGGBB.")
                self._visual_state.accent_hex = accent.upper()
                if "reduced_motion" in payload:
                    self._visual_state.reduced_motion = bool(payload["reduced_motion"])
                if "high_contrast" in payload:
                    self._visual_state.high_contrast = bool(payload["high_contrast"])
                await self._storage.settings.set_setting(
                    "deck.theme",
                    {
                        "background_hex": "#000000",
                        "accent_hex": self._visual_state.accent_hex,
                    },
                )
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Deck theme updated to {self._visual_state.accent_hex}.",
                    data={"accent_hex": self._visual_state.accent_hex},
                )

            if cmd_type == DeckCommandType.TOGGLE_LAYOUT_LOCK:
                locked = (
                    bool(payload["locked"])
                    if "locked" in payload
                    else not self._visual_state.manual_layout_locked
                )
                self._visual_state.manual_layout_locked = locked
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Manual layout lock {'enabled' if locked else 'released'}.",
                    data={"manual_layout_locked": locked},
                )

            if cmd_type == DeckCommandType.SAVE_LAYOUT:
                snap = DeckLayoutSnapshot(
                    name=str(payload.get("name", "Command Deck Layout")),
                    version=int(payload.get("version", 1)),
                    environment=self._visual_state.environment,
                    active_workspace=self._visual_state.active_workspace,
                    manual_layout_locked=self._visual_state.manual_layout_locked,
                    reduced_motion=self._visual_state.reduced_motion,
                    high_contrast=self._visual_state.high_contrast,
                )
                await self._storage.settings.save_layout(snap)
                await self._storage.settings.set_setting("deck.active_layout_id", str(snap.layout_id))
                self._visual_state.active_layout_id = snap.layout_id
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Saved layout '{snap.name}' ({snap.layout_id}).",
                    data={"layout": snap.model_dump(mode="json")},
                )

            if cmd_type == DeckCommandType.TRIGGER_SILENCE:
                source = InterruptSource(str(payload.get("source", InterruptSource.UI_BUTTON.value)))
                if self._interruption is not None:
                    rec = await self._interruption.interrupt(source)
                    info = rec.model_dump(mode="json")
                else:
                    info = {"source": source.value, "was_speaking": False}
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message="Speech output silenced immediately; background tasks preserved.",
                    data=info,
                )

            if cmd_type == DeckCommandType.DECIDE_APPROVAL:
                apv_id = UUID(str(payload["approval_id"]))
                approve = bool(payload["approve"])
                note = payload.get("note")
                decision = await self._security.approvals.decide(
                    approval_id=apv_id,
                    actor=command.actor,
                    approve=approve,
                    note=str(note) if note is not None else None,
                )
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Approval {apv_id} marked '{decision.approval.status.value}'.",
                    data={
                        "approval": decision.approval.model_dump(mode="json"),
                        "token_issued": decision.single_use_token is not None,
                    },
                )

            if cmd_type == DeckCommandType.SUBMIT_UTTERANCE:
                text = str(payload.get("text", "")).strip()
                if not text:
                    raise ValueError("Utterance text must be non-empty.")
                if self._voice_pipeline is None:
                    raise RuntimeError("VoicePipelineCoordinator is not wired into CommandDeckGateway.")
                outcome = await self._voice_pipeline.handle_utterance(
                    text, speak_response=bool(payload.get("speak_response", False))
                )
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=outcome.response_text or "Command processed silently.",
                    data=outcome.model_dump(mode="json"),
                )

            return DeckCommandResult(
                command_id=command.command_id,
                command_type=cmd_type,
                succeeded=False,
                message=f"Unsupported command_type '{cmd_type}'.",
                error="unsupported_command",
            )

        except Exception as exc:
            return DeckCommandResult(
                command_id=command.command_id,
                command_type=cmd_type,
                succeeded=False,
                message=str(exc),
                error=str(exc),
            )

    async def _persist_visual_state(self) -> None:
        await self._storage.settings.set_setting(
            "deck.active_state",
            {
                "environment": self._visual_state.environment.value,
                "workspace": self._visual_state.active_workspace.value,
            },
        )


def attach_interface_routes(app: Any, gateway: CommandDeckGateway) -> None:
    """Mounts local-only /api/v1/deck/* REST endpoints and /ws/v1/deck WebSocket onto FastAPI."""
    from fastapi import HTTPException, Request, WebSocket, WebSocketDisconnect
    from fastapi.middleware.cors import CORSMiddleware

    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(_ALLOWED_LOCAL_ORIGINS),
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    def _check_local_host(host: str | None) -> None:
        if (host or "") not in _ALLOWED_LOCAL_HOSTS:
            raise HTTPException(status_code=403, detail="Command Deck API is localhost-only.")

    @app.get("/api/v1/deck/catalog")
    async def deck_catalog(request: Request) -> dict[str, Any]:
        _check_local_host(request.client.host if request.client else None)
        return gateway.list_catalog()

    @app.get("/api/v1/deck/telemetry")
    async def deck_telemetry(request: Request) -> dict[str, Any]:
        _check_local_host(request.client.host if request.client else None)
        frame = await gateway.build_telemetry_frame()
        return frame.model_dump(mode="json")

    @app.get("/api/v1/deck/approvals/pending")
    async def deck_pending_approvals(request: Request) -> dict[str, Any]:
        _check_local_host(request.client.host if request.client else None)
        pending = await gateway._storage.approvals.list_pending()
        return {"pending": [p.model_dump(mode="json") for p in pending]}

    @app.post("/api/v1/deck/command")
    async def deck_command(request: Request, body: dict[str, Any]) -> dict[str, Any]:
        _check_local_host(request.client.host if request.client else None)
        cmd = DeckClientCommand.model_validate(body)
        res = await gateway.handle_command(cmd)
        return res.model_dump(mode="json")

    @app.websocket("/ws/v1/deck")
    async def deck_ws(websocket: WebSocket) -> None:
        client_host = websocket.client.host if websocket.client else ""
        if client_host not in _ALLOWED_LOCAL_HOSTS:
            await websocket.close(code=1008)
            return

        await websocket.accept()
        initial = await gateway.build_telemetry_frame()
        await websocket.send_json(
            DeckWSMessage(
                message_type="telemetry_frame",
                channel="deck.telemetry",
                payload=initial.model_dump(mode="json"),
            ).model_dump(mode="json")
        )

        async with gateway.hub.connect_client() as queue:
            async def _sender() -> None:
                while True:
                    msg = await queue.get()
                    await websocket.send_json(msg.model_dump(mode="json"))

            async def _receiver() -> None:
                while True:
                    raw = await websocket.receive_json()
                    cmd = DeckClientCommand.model_validate(raw)
                    res = await gateway.handle_command(cmd)
                    await websocket.send_json(
                        DeckWSMessage(
                            message_type="command_ack",
                            channel="deck.command",
                            payload=res.model_dump(mode="json"),
                        ).model_dump(mode="json")
                    )

            send_task = asyncio.create_task(_sender())
            recv_task = asyncio.create_task(_receiver())
            try:
                done, pending = await asyncio.wait(
                    {send_task, recv_task}, return_when=asyncio.FIRST_COMPLETED
                )
                for task in pending:
                    task.cancel()
                for task in done:
                    exc = task.exception()
                    if exc and not isinstance(exc, WebSocketDisconnect):
                        raise exc
            except WebSocketDisconnect:
                pass
            finally:
                for task in (send_task, recv_task):
                    if not task.done():
                        task.cancel()
