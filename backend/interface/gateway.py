from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
import os
from pathlib import Path
import platform
import re
import shutil
import time
from typing import Any
from uuid import UUID

from jarvis_contracts import (
    AgentDomain,
    ConversationMode,
    DataFreshness,
    DeckLayoutSnapshot,
    FeatureFlag,
    InterruptSource,
    KernelLayer,
    TaskState,
    VisualEnvironment,
    WorkspaceId,
)

from backend.agents import AgentRuntime
from backend.bus import BusEvent, EventBus, StreamChannel
from backend.integrations import LiveFeedCoordinator
from backend.kernel import JarvisKernel, ServiceDescriptor
from backend.orchestrator import PersonalityEngine, ProactiveCircumstanceEngine
from backend.security import SecurityRuntime
from backend.storage import StorageContainer
from backend.voice import (
    AmbientAudioRingBuffer,
    ConversationalVoiceBridge,
    VoiceInterruptionController,
    VoicePipelineCoordinator,
    VoiceTTSRouter,
)

from .layouts import DeckLayoutManager, PanelGeometry
from .models import (
    AgentMatrixRow,
    AgentMatrixStatus,
    CenterpieceView,
    CircumstancePosture,
    DeckClientCommand,
    DeckCommandResult,
    DeckCommandType,
    DeckMode,
    DeckTelemetryFrame,
    DeckVisualState,
    DeckWSMessage,
    FeedWidgetStatus,
    OrchestratorStepItem,
    RecentActivityItem,
    SituationalState,
)
from .workspaces import WorkspaceDataService, WorkspaceSnapshot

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

# 17 HUD workspace catalog items mapped to their 4 Focus-mode pillars
HUD_WORKSPACES_17: tuple[dict[str, str], ...] = (
    {"slug": "command_deck", "label": "Command Deck", "pillar": "KERNEL", "workspace_id": "home"},
    {"slug": "cognitive_chat", "label": "Cognitive Chat", "pillar": "MIND", "workspace_id": "home"},
    {"slug": "live_agent_matrix", "label": "Live Agent Matrix", "pillar": "KERNEL", "workspace_id": "home"},
    {"slug": "globe_3d", "label": "3D Globe", "pillar": "WORLD", "workspace_id": "home"},
    {"slug": "news", "label": "News", "pillar": "WORLD", "workspace_id": "home"},
    {"slug": "markets", "label": "Markets", "pillar": "WORLD", "workspace_id": "home"},
    {"slug": "research", "label": "Research", "pillar": "MIND", "workspace_id": "home"},
    {"slug": "memory_vault", "label": "Memory Vault", "pillar": "MIND", "workspace_id": "home"},
    {"slug": "custom_commands", "label": "Custom Commands", "pillar": "KERNEL", "workspace_id": "home"},
    {"slug": "reports", "label": "Reports", "pillar": "MIND", "workspace_id": "home"},
    {"slug": "comms_calendar", "label": "Comms & Calendar", "pillar": "LIFE", "workspace_id": "home"},
    {"slug": "web_media", "label": "Web & Media", "pillar": "WORLD", "workspace_id": "home"},
    {"slug": "engineering_workshop", "label": "Engineering", "pillar": "KERNEL", "workspace_id": "home"},
    {"slug": "coding_studio", "label": "Coding Studio", "pillar": "KERNEL", "workspace_id": "home"},
    {"slug": "sports_live", "label": "Universal Sports", "pillar": "WORLD", "workspace_id": "home"},
    {"slug": "security_airlock", "label": "Security Airlock", "pillar": "KERNEL", "workspace_id": "home"},
    {"slug": "settings", "label": "Settings", "pillar": "LIFE", "workspace_id": "home"},
)

_ORDERED_AGENT_DOMAINS: tuple[AgentDomain, ...] = tuple(AgentDomain)


def _resolve_workspace_id(raw_value: str) -> WorkspaceId:
    try:
        return WorkspaceId(raw_value)
    except ValueError:
        return WorkspaceId.HOME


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
    """Baseline HUD widgets — strictly UNAVAILABLE until live connectors push verified ticks."""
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
    """Fan-out pub/sub hub bridging all 5 Layer 2 EventBus streams + auto-surface signals to WebSockets."""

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

                    # Auto-surface HUD and inject neural stimulus on voice wake or Home Arrival
                    if bus_event.event_type in {"wake_word.detected", "deck.home_arrival"}:
                        target_mode = (
                            DeckMode.COMMAND_DECK.value
                            if bus_event.event_type == "deck.home_arrival"
                            else DeckMode.COMMAND_DECK.value
                        )
                        await self.broadcast(
                            DeckWSMessage(
                                message_type="auto_surface",
                                channel="deck.window",
                                payload={
                                    "reason": bus_event.event_type,
                                    "target_mode": target_mode,
                                    "fullscreen": bus_event.event_type == "deck.home_arrival",
                                    "stimulus_energy": 0.92,
                                    "trigger": bus_event.payload.get("trigger", bus_event.event_type),
                                },
                            )
                        )
        except asyncio.CancelledError:
            return


class CommandDeckGateway:
    """Layer 6 API and WebSocket coordinator for the Vibrating 3D Command Deck."""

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
        ambient_buffer: AmbientAudioRingBuffer | None = None,
        circumstance_engine: ProactiveCircumstanceEngine | None = None,
        tts: VoiceTTSRouter | None = None,
        live_feeds: LiveFeedCoordinator | None = None,
        social_bridge: ConversationalVoiceBridge | None = None,
    ) -> None:
        self._kernel = kernel
        self._storage = storage
        self._bus = bus
        self._security = security
        self._agents = agents
        self._personality = personality
        self._interruption = interruption
        self._voice_pipeline = voice_pipeline
        self._ambient_buffer = ambient_buffer
        self._circumstance_engine = circumstance_engine
        self._tts = tts
        self._live_feeds = live_feeds
        self._social_bridge = social_bridge

        self.hub = DeckTelemetryHub(bus)
        self.layouts = DeckLayoutManager(storage.settings)
        self.workspaces = WorkspaceDataService(
            storage=storage,
            security=security,
            agents=agents,
            personality=personality,
            voice_pipeline=voice_pipeline,
            ambient_buffer=ambient_buffer,
            circumstance_engine=circumstance_engine,
            tts=tts,
        )
        self._visual_state = DeckVisualState()
        self._situational = SituationalState()
        self._feed_widgets: dict[str, FeedWidgetStatus] = {
            w.widget_id: w for w in default_honest_feed_widgets()
        }
        self._orchestrator_steps: list[OrchestratorStepItem] = [
            OrchestratorStepItem(step_name="Planning", status="pending", duration_ms=None),
            OrchestratorStepItem(step_name="Researching", status="pending", duration_ms=None),
            OrchestratorStepItem(step_name="Analysing", status="pending", duration_ms=None),
            OrchestratorStepItem(step_name="Generating", status="pending", duration_ms=None),
        ]
        self._boot_monotonic: float = time.monotonic()
        self._started = False

    @property
    def visual_state(self) -> DeckVisualState:
        return self._visual_state

    @property
    def situational_state(self) -> SituationalState:
        return self._situational

    async def start(self) -> None:
        self._boot_monotonic = time.monotonic()

        saved_state = await self._storage.settings.get_setting("deck.active_state")
        if isinstance(saved_state, dict):
            try:
                if "environment" in saved_state:
                    self._visual_state.environment = VisualEnvironment(saved_state["environment"])
                if "workspace" in saved_state:
                    self._visual_state.active_workspace = _resolve_workspace_id(saved_state["workspace"])
                if "workspace_slug" in saved_state:
                    self._visual_state.active_workspace_slug = str(saved_state["workspace_slug"])
                if "deck_mode" in saved_state:
                    self._visual_state.deck_mode = DeckMode(saved_state["deck_mode"])
                if "centerpiece" in saved_state:
                    self._visual_state.centerpiece = CenterpieceView(saved_state["centerpiece"])
            except ValueError:
                pass

        saved_theme = await self._storage.settings.get_setting("deck.theme")
        if isinstance(saved_theme, dict) and isinstance(saved_theme.get("accent_hex"), str):
            self._visual_state.accent_hex = saved_theme["accent_hex"]

        saved_ambient = await self._storage.settings.get_setting("situational.ambient_buffer")
        if isinstance(saved_ambient, dict):
            if "enabled" in saved_ambient:
                self._situational.ambient_buffer_enabled = bool(saved_ambient["enabled"])
            if "window_seconds" in saved_ambient:
                self._situational.ambient_window_seconds = max(
                    15, min(60, int(saved_ambient["window_seconds"]))
                )
        if self._ambient_buffer is not None:
            self._ambient_buffer.configure(
                enabled=self._situational.ambient_buffer_enabled,
                window_seconds=self._situational.ambient_window_seconds,
            )

        active_layout_id = await self._storage.settings.get_setting("deck.active_layout_id")
        if active_layout_id:
            try:
                snap = await self._storage.settings.get_layout(UUID(str(active_layout_id)))
                if snap is not None:
                    self._visual_state.active_layout_id = snap.layout_id
                    self._visual_state.manual_layout_locked = snap.manual_layout_locked
                    self._visual_state.snap_to_grid = snap.snap_to_grid
                    self._visual_state.reduced_motion = snap.reduced_motion
                    self._visual_state.high_contrast = snap.high_contrast
            except Exception:
                pass

        active_panels = await self.layouts.load_active_panels()
        self._visual_state.panels = [p.model_dump(mode="json") for p in active_panels]

        saved_a11y = await self._storage.settings.get_setting("accessibility.preferences")
        if isinstance(saved_a11y, dict):
            if "reduced_motion" in saved_a11y:
                self._visual_state.reduced_motion = bool(saved_a11y["reduced_motion"])
            if "high_contrast" in saved_a11y:
                self._visual_state.high_contrast = bool(saved_a11y["high_contrast"])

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
            f"mode={self._visual_state.deck_mode.value}, "
            f"posture={self._situational.posture.value}).",
        )

    def update_feed_widget(self, widget: FeedWidgetStatus) -> None:
        self._feed_widgets[widget.widget_id] = widget

    def _sync_live_feeds(self) -> None:
        if self._live_feeds is None:
            return
        for widget_id, res in self._live_feeds.latest_results().items():
            self._feed_widgets[widget_id] = FeedWidgetStatus(
                widget_id=res.widget_id,
                label=res.label,
                freshness=res.freshness,
                source=res.connector_id,
                summary=res.summary,
                payload=res.payload,
                updated_at=res.fetched_at,
            )

    def list_catalog(self) -> dict[str, Any]:
        return {
            "workspaces_17": list(HUD_WORKSPACES_17),
            "pillars": ["KERNEL", "MIND", "WORLD", "LIFE"],
            "deck_modes": [m.value for m in DeckMode],
            "centerpieces": [c.value for c in CenterpieceView],
            "environments": [e.value for e in VisualEnvironment],
            "circumstances": [p.value for p in CircumstancePosture],
            "conversation_modes": [m.value for m in ConversationMode],
            "feature_flags": {
                flag.value: enabled
                for flag, enabled in self._kernel.settings.feature_flags.items()
            },
        }

    async def _build_agent_matrix(self, incomplete_tasks: list[Any]) -> tuple[list[AgentMatrixRow], int]:
        running_by_agent: dict[AgentDomain, int] = {}
        waiting_by_agent: dict[AgentDomain, int] = {}
        for task in incomplete_tasks:
            if task.state in {TaskState.RUNNING, TaskState.QUEUED}:
                running_by_agent[task.owner_agent] = running_by_agent.get(task.owner_agent, 0) + 1
            elif task.state == TaskState.WAITING_FOR_APPROVAL:
                waiting_by_agent[task.owner_agent] = waiting_by_agent.get(task.owner_agent, 0) + 1

        registered_map = {}
        if self._agents is not None:
            for desc in self._agents.list_registered_agents():
                registered_map[desc.agent_id] = desc.display_name

        rows: list[AgentMatrixRow] = []
        active_count = 0
        for idx, domain in enumerate(_ORDERED_AGENT_DOMAINS, start=1):
            run_cnt = running_by_agent.get(domain, 0)
            wait_cnt = waiting_by_agent.get(domain, 0)
            if run_cnt > 0:
                status = AgentMatrixStatus.EXECUTING
                level = min(1.0, 0.55 + run_cnt * 0.2)
                active_count += 1
            elif wait_cnt > 0:
                status = AgentMatrixStatus.LISTENING
                level = 0.35
                active_count += 1
            else:
                status = AgentMatrixStatus.IDLE
                level = 0.05

            display = registered_map.get(domain, domain.value.replace("_", " ").title())
            rows.append(
                AgentMatrixRow(
                    index=idx,
                    agent_id=domain,
                    display_name=display,
                    status=status,
                    active_task_count=run_cnt + wait_cnt,
                    activity_level=round(level, 2),
                )
            )
        return rows, active_count

    async def build_telemetry_frame(self) -> DeckTelemetryFrame:
        self._sync_live_feeds()
        health = await self._kernel.health_snapshot()
        incomplete_tasks = await self._storage.tasks.list_incomplete()
        pending_approvals = await self._storage.approvals.list_pending()
        recent_audits = await self._storage.audit.list_recent(limit=8)
        vitals = await asyncio.to_thread(_collect_live_host_vitals)

        matrix_rows, active_agents_count = await self._build_agent_matrix(incomplete_tasks)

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

        recent_activity = [
            RecentActivityItem(
                activity_id=str(ev.event_id),
                title=f"{ev.action} ({ev.resource})",
                category=ev.agent_id.value if ev.agent_id else "system",
                outcome=ev.outcome,
                timestamp=ev.timestamp,
            )
            for ev in recent_audits[:6]
        ]

        if self._circumstance_engine is not None and self._circumstance_engine.latest_assessment is not None:
            latest = self._circumstance_engine.latest_assessment
            if latest.assessed_at >= self._situational.updated_at:
                self._situational.posture = CircumstancePosture(latest.posture.value)
                self._situational.proactive_brief = latest.proactive_brief
                self._situational.stimulus_energy = latest.stimulus_energy
                self._situational.stimulus_source = "circumstance_engine"
                self._situational.updated_at = latest.assessed_at

        if self._social_bridge is not None:
            active_speakers = self._social_bridge.engine.memory.active_speakers()
            self._situational.guest_present = any(
                role.value != "owner" for role in active_speakers.values()
            )
            if self._situational.guest_present and self._situational.posture == CircumstancePosture.RELAXED_IDLE:
                self._situational.posture = CircumstancePosture.COLLABORATING_IN_ROOM
            if self._situational.social_situation is None and self._situational.guest_present:
                self._situational.social_situation = "guest_present"

        pending_payloads = [p.model_dump(mode="json") for p in pending_approvals[:5]]
        return DeckTelemetryFrame(
            kernel_status=health.overall_status.value,
            uptime_seconds=max(0, int(time.monotonic() - self._boot_monotonic)),
            visual_state=self._visual_state.model_copy(deep=True),
            situational=self._situational.model_copy(deep=True),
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
            pending_approvals=pending_payloads,
            registered_agents_count=agent_count,
            active_agents_count=active_agents_count,
            agents_matrix=matrix_rows,
            orchestrator_steps=list(self._orchestrator_steps),
            recent_activity=recent_activity,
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
                slug = str(payload.get("workspace_slug") or payload.get("workspace") or "command_deck")
                self._visual_state.active_workspace_slug = slug
                self._visual_state.active_workspace = _resolve_workspace_id(
                    str(payload.get("workspace", slug))
                )
                if slug == "globe_3d":
                    self._visual_state.centerpiece = CenterpieceView.EARTH_GLOBE
                elif slug == "command_deck":
                    self._visual_state.deck_mode = DeckMode.COMMAND_DECK
                await self._persist_visual_state()
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Active workspace switched to '{slug}'.",
                    data={
                        "workspace": self._visual_state.active_workspace.value,
                        "workspace_slug": slug,
                    },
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

            if cmd_type == DeckCommandType.SET_DECK_MODE:
                mode = DeckMode(str(payload["deck_mode"]))
                self._visual_state.deck_mode = mode
                await self._persist_visual_state()
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Deck view switched to '{mode.value}'.",
                    data={"deck_mode": mode.value},
                )

            if cmd_type == DeckCommandType.SET_CENTERPIECE:
                view = CenterpieceView(str(payload["centerpiece"]))
                self._visual_state.centerpiece = view
                await self._persist_visual_state()
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"3D centerpiece switched to '{view.value}'.",
                    data={"centerpiece": view.value},
                )

            if cmd_type == DeckCommandType.HOVER_REVEAL:
                hovered = bool(payload.get("hovered", True))
                self._visual_state.hovered = hovered
                if hovered:
                    self._situational.stimulus_energy = max(self._situational.stimulus_energy, 0.45)
                    self._situational.stimulus_source = "pointer_hover"
                elif not self._visual_state.manual_layout_locked and bool(payload.get("collapse_on_leave", False)):
                    self._visual_state.deck_mode = DeckMode.FOCUS_NEURAL
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Hover state updated (hovered={hovered}).",
                    data={"hovered": hovered, "deck_mode": self._visual_state.deck_mode.value},
                )

            if cmd_type == DeckCommandType.INJECT_STIMULUS:
                energy = max(0.0, min(1.0, float(payload.get("energy", 0.65))))
                source = str(payload.get("source", "user_stimulus"))
                self._situational.stimulus_energy = round(energy, 3)
                self._situational.stimulus_source = source
                self._situational.updated_at = datetime.now(UTC)
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Stimulus pulse injected ({source}, energy={energy:.2f}).",
                    data={"energy": self._situational.stimulus_energy, "source": source},
                )

            if cmd_type == DeckCommandType.TOGGLE_AMBIENT_BUFFER:
                enabled = (
                    bool(payload["enabled"])
                    if "enabled" in payload
                    else not self._situational.ambient_buffer_enabled
                )
                win_sec = int(payload.get("window_seconds", self._situational.ambient_window_seconds))
                self._situational.ambient_buffer_enabled = enabled
                self._situational.ambient_window_seconds = max(15, min(60, win_sec))
                if self._ambient_buffer is not None:
                    self._ambient_buffer.configure(
                        enabled=self._situational.ambient_buffer_enabled,
                        window_seconds=self._situational.ambient_window_seconds,
                    )
                await self._storage.settings.set_setting(
                    "situational.ambient_buffer",
                    {
                        "enabled": self._situational.ambient_buffer_enabled,
                        "window_seconds": self._situational.ambient_window_seconds,
                    },
                )
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=(
                        f"Pre-wake ambient RAM buffer {'enabled' if enabled else 'purged & disabled'} "
                        f"({self._situational.ambient_window_seconds}s)."
                    ),
                    data={
                        "ambient_buffer_enabled": self._situational.ambient_buffer_enabled,
                        "ambient_window_seconds": self._situational.ambient_window_seconds,
                    },
                )

            if cmd_type == DeckCommandType.TOGGLE_CAMERA:
                enabled = (
                    bool(payload["enabled"])
                    if "enabled" in payload
                    else not self._situational.camera_enabled
                )
                self._situational.camera_enabled = enabled
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Camera indicator set to {'ON' if enabled else 'OFF'}.",
                    data={"camera_enabled": enabled},
                )

            if cmd_type == DeckCommandType.SET_CIRCUMSTANCE:
                posture = CircumstancePosture(str(payload["posture"]))
                self._situational.posture = posture
                if "proactive_brief" in payload:
                    self._situational.proactive_brief = str(payload["proactive_brief"])
                self._situational.updated_at = datetime.now(UTC)
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Situational posture adapted to '{posture.value}'.",
                    data=self._situational.model_dump(mode="json"),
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
                    {"background_hex": "#000000", "accent_hex": self._visual_state.accent_hex},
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
                raw_panels = payload.get("panels")
                parsed_panels = (
                    [PanelGeometry.model_validate(p) for p in raw_panels]
                    if isinstance(raw_panels, list)
                    else None
                )
                bundle = await self.layouts.save_layout(
                    name=str(payload.get("name", "Command Deck Layout")),
                    environment=self._visual_state.environment,
                    active_workspace=self._visual_state.active_workspace,
                    active_workspace_slug=self._visual_state.active_workspace_slug,
                    deck_mode=self._visual_state.deck_mode.value,
                    centerpiece=self._visual_state.centerpiece.value,
                    accent_hex=self._visual_state.accent_hex,
                    manual_layout_locked=self._visual_state.manual_layout_locked,
                    snap_to_grid=self._visual_state.snap_to_grid,
                    reduced_motion=self._visual_state.reduced_motion,
                    high_contrast=self._visual_state.high_contrast,
                    panels=parsed_panels,
                    version=int(payload["version"]) if "version" in payload else None,
                )
                self._visual_state.active_layout_id = bundle.layout_id
                self._visual_state.panels = [p.model_dump(mode="json") for p in bundle.panels]
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Saved layout '{bundle.name}' v{bundle.version} ({bundle.layout_id}).",
                    data={"layout": bundle.model_dump(mode="json")},
                )

            if cmd_type == DeckCommandType.LIST_LAYOUTS:
                bundles = await self.layouts.list_layouts()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Loaded {len(bundles)} saved layout(s).",
                    data={
                        "active_layout_id": (
                            str(self._visual_state.active_layout_id)
                            if self._visual_state.active_layout_id
                            else None
                        ),
                        "layouts": [b.model_dump(mode="json") for b in bundles],
                    },
                )

            if cmd_type == DeckCommandType.LOAD_LAYOUT:
                if self._visual_state.manual_layout_locked and bool(payload.get("automatic_adaptation", False)):
                    return DeckCommandResult(
                        command_id=command.command_id,
                        command_type=cmd_type,
                        succeeded=False,
                        message="Automatic layout load blocked: manual layout lock is enabled.",
                        error="manual_layout_locked",
                    )
                bundle = await self.layouts.activate_layout(UUID(str(payload["layout_id"])))
                self._visual_state.active_layout_id = bundle.layout_id
                self._visual_state.environment = bundle.environment
                self._visual_state.active_workspace = bundle.active_workspace
                self._visual_state.active_workspace_slug = bundle.active_workspace_slug
                self._visual_state.deck_mode = DeckMode(bundle.deck_mode)
                self._visual_state.centerpiece = CenterpieceView(bundle.centerpiece)
                self._visual_state.accent_hex = bundle.accent_hex
                self._visual_state.manual_layout_locked = bundle.manual_layout_locked
                self._visual_state.snap_to_grid = bundle.snap_to_grid
                self._visual_state.reduced_motion = bundle.reduced_motion
                self._visual_state.high_contrast = bundle.high_contrast
                self._visual_state.panels = [p.model_dump(mode="json") for p in bundle.panels]
                await self._persist_visual_state()
                await self._storage.settings.set_setting(
                    "deck.theme",
                    {"background_hex": "#000000", "accent_hex": bundle.accent_hex},
                )
                await self._storage.settings.set_setting(
                    "accessibility.preferences",
                    {
                        "reduced_motion": bundle.reduced_motion,
                        "high_contrast": bundle.high_contrast,
                        "keyboard_only": False,
                        "text_scale": 1.0,
                        "visual_alerts_for_audio": True,
                    },
                )
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Activated layout '{bundle.name}' v{bundle.version}.",
                    data={"layout": bundle.model_dump(mode="json")},
                )

            if cmd_type == DeckCommandType.DELETE_LAYOUT:
                target_id = UUID(str(payload["layout_id"]))
                deleted = await self.layouts.delete_layout(target_id)
                if not deleted:
                    return DeckCommandResult(
                        command_id=command.command_id,
                        command_type=cmd_type,
                        succeeded=False,
                        message=f"Layout '{target_id}' not found.",
                        error="layout_not_found",
                    )
                if self._visual_state.active_layout_id == target_id:
                    remaining = await self.layouts.list_layouts()
                    self._visual_state.active_layout_id = (
                        remaining[-1].layout_id if remaining else None
                    )
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Deleted layout '{target_id}'.",
                    data={"deleted": True, "layout_id": str(target_id)},
                )

            if cmd_type == DeckCommandType.UPDATE_PANEL_LAYOUT:
                if self._visual_state.manual_layout_locked and bool(payload.get("automatic_adaptation", False)):
                    return DeckCommandResult(
                        command_id=command.command_id,
                        command_type=cmd_type,
                        succeeded=False,
                        message="Automatic panel move blocked: manual layout lock is enabled.",
                        error="manual_layout_locked",
                    )
                updated_panels = await self.layouts.update_panel(
                    panel_id=str(payload["panel_id"]),
                    x=int(payload["x"]) if "x" in payload and payload["x"] is not None else None,
                    y=int(payload["y"]) if "y" in payload and payload["y"] is not None else None,
                    width=int(payload["width"]) if "width" in payload and payload["width"] is not None else None,
                    height=int(payload["height"]) if "height" in payload and payload["height"] is not None else None,
                    visible=bool(payload["visible"]) if "visible" in payload and payload["visible"] is not None else None,
                    pinned=bool(payload["pinned"]) if "pinned" in payload and payload["pinned"] is not None else None,
                    snap_to_grid=bool(payload.get("snap_to_grid", self._visual_state.snap_to_grid)),
                )
                self._visual_state.panels = [p.model_dump(mode="json") for p in updated_panels]
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Updated panel '{payload['panel_id']}' (snap_to_grid={self._visual_state.snap_to_grid}).",
                    data={"panels": self._visual_state.panels},
                )

            if cmd_type == DeckCommandType.RESET_PANEL_LAYOUT:
                defaults = await self.layouts.reset_active_panels()
                self._visual_state.panels = [p.model_dump(mode="json") for p in defaults]
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message="Reset HUD panel geometry to 8px-aligned defaults.",
                    data={"panels": self._visual_state.panels},
                )

            if cmd_type == DeckCommandType.TOGGLE_SNAP_TO_GRID:
                snap_on = (
                    bool(payload["snap_to_grid"])
                    if "snap_to_grid" in payload
                    else not self._visual_state.snap_to_grid
                )
                self._visual_state.snap_to_grid = snap_on
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"8px Snap-to-Grid {'enabled' if snap_on else 'disabled'}.",
                    data={"snap_to_grid": snap_on},
                )

            if cmd_type == DeckCommandType.TRIGGER_SILENCE:
                source = InterruptSource(str(payload.get("source", InterruptSource.UI_BUTTON.value)))
                if self._interruption is not None:
                    rec = await self._interruption.interrupt(source)
                    info = rec.model_dump(mode="json")
                else:
                    info = {"source": source.value, "was_speaking": False}
                self._situational.stimulus_energy = 0.08
                self._situational.stimulus_source = "silenced"
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message="Speech silenced immediately; background tasks preserved.",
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
                    message=f"Security Airlock: approval {apv_id} marked '{decision.approval.status.value}'.",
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
                self._situational.stimulus_energy = 0.85
                self._situational.stimulus_source = "command_submit"
                outcome = await self._voice_pipeline.handle_utterance(
                    text, speak_response=bool(payload.get("speak_response", False))
                )
                ack_ms = round(float(outcome.ack_latency_ms), 1)
                total_ms = round(float(outcome.total_latency_ms), 1)
                exec_ms = round(max(0.1, total_ms - ack_ms), 1)
                self._orchestrator_steps = [
                    OrchestratorStepItem(step_name="Planning", status="completed", duration_ms=ack_ms),
                    OrchestratorStepItem(
                        step_name="Researching",
                        status="completed",
                        duration_ms=round(exec_ms * 0.45, 1),
                    ),
                    OrchestratorStepItem(
                        step_name="Analysing",
                        status="completed" if not outcome.requires_approval else "running",
                        duration_ms=round(exec_ms * 0.35, 1),
                    ),
                    OrchestratorStepItem(
                        step_name="Generating",
                        status="pending" if outcome.requires_approval else "completed",
                        duration_ms=None if outcome.requires_approval else round(exec_ms * 0.2, 1),
                    ),
                ]
                self._situational.proactive_brief = outcome.response_text or "Command executed silently."
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=outcome.response_text or "Command processed silently.",
                    data=outcome.model_dump(mode="json"),
                )

            if cmd_type == DeckCommandType.FETCH_WORKSPACE:
                slug = str(payload.get("slug") or self._visual_state.active_workspace_slug)
                snap = await self.workspaces.get_snapshot(slug, feed_widgets=self._feed_widgets)
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=snap.summary,
                    data=snap.model_dump(mode="json"),
                )

            if cmd_type == DeckCommandType.WORKSPACE_ACTION:
                slug = str(payload["slug"])
                action = str(payload["action"])
                action_payload = dict(payload.get("payload") or {})
                result = await self.workspaces.execute_action(
                    slug, action, action_payload, actor=command.actor
                )
                if slug == "settings" and bool(result.get("succeeded", False)):
                    res_data = result.get("data") or {}
                    if action == "update_theme" and isinstance(res_data.get("accent_hex"), str):
                        self._visual_state.accent_hex = res_data["accent_hex"]
                    elif action == "update_accessibility":
                        acc = res_data.get("accessibility") or {}
                        if "reduced_motion" in acc:
                            self._visual_state.reduced_motion = bool(acc["reduced_motion"])
                        if "high_contrast" in acc:
                            self._visual_state.high_contrast = bool(acc["high_contrast"])
                    elif action == "update_ambient":
                        if "enabled" in res_data:
                            self._situational.ambient_buffer_enabled = bool(res_data["enabled"])
                        if "window_seconds" in res_data:
                            self._situational.ambient_window_seconds = int(res_data["window_seconds"])
                self._situational.stimulus_energy = 0.72
                self._situational.stimulus_source = f"workspace:{slug}:{action}"
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=bool(result.get("succeeded", True)),
                    message=str(result.get("summary", f"Executed {slug}.{action}")),
                    data=result,
                    error=result.get("error"),
                )

            if cmd_type == DeckCommandType.POLL_LIVE_FEEDS:
                if self._live_feeds is None:
                    raise RuntimeError("LiveFeedCoordinator is not wired into CommandDeckGateway.")
                force = bool(payload.get("force", False))
                target_widget = payload.get("widget_id")
                if target_widget:
                    res_item = await self._live_feeds.poll_widget(str(target_widget), force=force)
                    polled = {res_item.widget_id: res_item.model_dump(mode="json")}
                else:
                    all_res = await self._live_feeds.poll_all(force=force)
                    polled = {k: v.model_dump(mode="json") for k, v in all_res.items()}
                self._sync_live_feeds()
                await self.broadcast_telemetry_frame()
                return DeckCommandResult(
                    command_id=command.command_id,
                    command_type=cmd_type,
                    succeeded=True,
                    message=f"Polled {len(polled)} live intelligence connector(s).",
                    data={"results": polled},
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
                "workspace_slug": self._visual_state.active_workspace_slug,
                "deck_mode": self._visual_state.deck_mode.value,
                "centerpiece": self._visual_state.centerpiece.value,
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
        allow_methods=["GET", "POST", "DELETE"],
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

    @app.get("/api/v1/deck/layouts")
    async def deck_list_layouts(request: Request) -> dict[str, Any]:
        _check_local_host(request.client.host if request.client else None)
        res = await gateway.handle_command(
            DeckClientCommand(command_type=DeckCommandType.LIST_LAYOUTS)
        )
        return res.model_dump(mode="json")

    @app.post("/api/v1/deck/layouts")
    async def deck_save_layout(request: Request, body: dict[str, Any]) -> dict[str, Any]:
        _check_local_host(request.client.host if request.client else None)
        res = await gateway.handle_command(
            DeckClientCommand(command_type=DeckCommandType.SAVE_LAYOUT, payload=body)
        )
        return res.model_dump(mode="json")

    @app.post("/api/v1/deck/layouts/{layout_id}/activate")
    async def deck_activate_layout(layout_id: str, request: Request) -> dict[str, Any]:
        _check_local_host(request.client.host if request.client else None)
        res = await gateway.handle_command(
            DeckClientCommand(
                command_type=DeckCommandType.LOAD_LAYOUT, payload={"layout_id": layout_id}
            )
        )
        return res.model_dump(mode="json")

    @app.delete("/api/v1/deck/layouts/{layout_id}")
    async def deck_delete_layout(layout_id: str, request: Request) -> dict[str, Any]:
        _check_local_host(request.client.host if request.client else None)
        res = await gateway.handle_command(
            DeckClientCommand(
                command_type=DeckCommandType.DELETE_LAYOUT, payload={"layout_id": layout_id}
            )
        )
        return res.model_dump(mode="json")

    @app.get("/api/v1/deck/workspace/{slug}")
    async def deck_workspace_snapshot(slug: str, request: Request) -> dict[str, Any]:
        _check_local_host(request.client.host if request.client else None)
        try:
            snap = await gateway.workspaces.get_snapshot(slug, feed_widgets=gateway._feed_widgets)
            return snap.model_dump(mode="json")
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/v1/deck/workspace/{slug}/action")
    async def deck_workspace_action(
        slug: str, request: Request, body: dict[str, Any]
    ) -> dict[str, Any]:
        _check_local_host(request.client.host if request.client else None)
        cmd = DeckClientCommand(
            command_type=DeckCommandType.WORKSPACE_ACTION,
            actor=str(body.get("actor", "local_owner")),
            payload={
                "slug": slug,
                "action": str(body.get("action", "")),
                "payload": dict(body.get("payload") or {}),
            },
        )
        res = await gateway.handle_command(cmd)
        return res.model_dump(mode="json")

    @app.websocket("/ws/v1/deck")
    async def deck_ws(websocket: WebSocket) -> None:
        client_host = websocket.client.host if websocket.client else ""
        if client_host not in _ALLOWED_LOCAL_HOSTS:
            await websocket.close(code=1008)
            return

        await websocket.accept()
        if gateway._live_feeds is not None:
            gateway._live_feeds.wake_scheduler()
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
                    if raw.get("type") == "ping":
                        await websocket.send_json({"type": "pong", "sent_at": raw.get("sent_at")})
                        continue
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


def register_interface_gateway_service(
    kernel: JarvisKernel,
    storage: StorageContainer,
    bus: EventBus,
    security: SecurityRuntime,
    *,
    agents: AgentRuntime | None = None,
    personality: PersonalityEngine | None = None,
    interruption: VoiceInterruptionController | None = None,
    voice_pipeline: VoicePipelineCoordinator | None = None,
    ambient_buffer: AmbientAudioRingBuffer | None = None,
    circumstance_engine: ProactiveCircumstanceEngine | None = None,
    tts: VoiceTTSRouter | None = None,
    live_feeds: LiveFeedCoordinator | None = None,
    social_bridge: ConversationalVoiceBridge | None = None,
) -> CommandDeckGateway:
    """Wires CommandDeckGateway into JarvisKernel at Layer 6 (INTERFACE)."""
    gateway = CommandDeckGateway(
        kernel=kernel,
        storage=storage,
        bus=bus,
        security=security,
        agents=agents,
        personality=personality,
        interruption=interruption,
        voice_pipeline=voice_pipeline,
        ambient_buffer=ambient_buffer,
        circumstance_engine=circumstance_engine,
        tts=tts,
        live_feeds=live_feeds,
        social_bridge=social_bridge,
    )
    deps = ["storage_database", "event_bus", "security_runtime"]
    if agents is not None:
        deps.append("agent_runtime")
    if personality is not None:
        deps.append("orchestrator_personality_engine")
    if voice_pipeline is not None:
        deps.append("voice_pipeline_coordinator")

    kernel.register_service(
        ServiceDescriptor(
            name="interface_command_deck_gateway",
            layer=KernelLayer.INTERFACE,
            dependencies=tuple(deps),
            required=False,
            description="Local-only WebSocket telemetry hub, situational state & auto-reveal HUD gateway.",
            startup=gateway.start,
            shutdown=gateway.stop,
            health_check=gateway.health_check,
        )
    )
    return gateway
