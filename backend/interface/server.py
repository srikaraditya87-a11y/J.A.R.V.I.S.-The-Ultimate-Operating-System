from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import secrets
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from backend.agents import AgentRuntime, register_agent_runtime_service, register_all_25_agents
from backend.bus import EventBus, register_bus_services
from backend.computer import (
    BrowserBackendAdapter,
    BrowserRuntime,
    CompanionIPCBridge,
    ComputerRuntimeServices,
    DryRunBrowserAdapter,
    DryRunOSAdapter,
    OSBackendAdapter,
    attach_ipc_routes,
    bind_all_computer_tools,
    register_browser_runtime_service,
    register_companion_ipc_service,
    register_computer_runtime_services,
)
from backend.integrations import (
    BaseHTTPTransport,
    LiveConnectorsConfig,
    LiveFeedCoordinator,
    register_live_feed_service,
)
from backend.kernel import JarvisKernel
from backend.orchestrator import (
    MultiSpeakerSocialEngine,
    PersonalityServices,
    ProactiveCircumstanceEngine,
    register_circumstance_service,
    register_personality_services,
)
from backend.security import SecurityRuntime, register_security_services
from backend.storage import (
    CredentialVault,
    DatabaseManager,
    LocalVectorStore,
    StorageContainer,
    register_storage_services,
)
from backend.voice import (
    AmbientAudioRingBuffer,
    BaseSTTProvider,
    ConversationalVoiceBridge,
    MultiWakeWordDetector,
    VoicePipelineCoordinator,
    VoiceRuntimeConfig,
    VoiceSpeechServices,
    register_ambient_buffer_service,
    register_speech_services,
    register_voice_pipeline_service,
    register_wake_word_service,
)

from .gateway import (
    CommandDeckGateway,
    attach_interface_routes,
    register_interface_gateway_service,
)
from .models import DeckTelemetryFrame


def _read_dotenv(dotenv_path: Path) -> dict[str, str]:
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


class JarvisAppConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1024, le=65535)
    repo_root: Path = Field(default_factory=lambda: Path(__file__).resolve().parents[2])
    data_dir: Path = Field(default_factory=lambda: Path(__file__).resolve().parents[2] / "data")
    database_url: str | None = None
    master_key: str
    ipc_secret: str
    approval_signing_secret: str
    dry_run_computer: bool = False
    voice_config: VoiceRuntimeConfig = Field(default_factory=VoiceRuntimeConfig)
    connectors_config: LiveConnectorsConfig = Field(default_factory=LiveConnectorsConfig)

    @classmethod
    def from_env(
        cls,
        *,
        repo_root: Path | None = None,
        dotenv_path: Path | None = None,
        dry_run_computer: bool = False,
    ) -> JarvisAppConfig:
        root = (repo_root or Path(__file__).resolve().parents[2]).resolve()
        env_file = dotenv_path or (root / ".env")
        file_vars = _read_dotenv(env_file)

        def get_secret(key: str) -> str:
            val = (os.environ.get(key) or file_vars.get(key) or "").strip()
            if val and not val.lower().startswith("replace_with_"):
                return val
            return secrets.token_urlsafe(32)

        def get_opt(key: str, default: str) -> str:
            return (os.environ.get(key) or file_vars.get(key) or default).strip() or default

        data_dir = Path(get_opt("JARVIS_DATA_DIR", str(root / "data"))).resolve()
        raw_db = (os.environ.get("JARVIS_LOCAL_DB_URL") or "").strip() or None
        port = int(get_opt("JARVIS_API_PORT", "8000"))

        return cls(
            host="127.0.0.1",
            port=port,
            repo_root=root,
            data_dir=data_dir,
            database_url=raw_db,
            master_key=get_secret("JARVIS_MASTER_KEY"),
            ipc_secret=get_secret("JARVIS_IPC_SECRET"),
            approval_signing_secret=get_secret("JARVIS_JWT_SECRET"),
            dry_run_computer=dry_run_computer,
            voice_config=VoiceRuntimeConfig.from_env(env_file if env_file.is_file() else None),
            connectors_config=LiveConnectorsConfig.from_env(env_file if env_file.is_file() else None),
        )


@dataclass
class JarvisApplication:
    """Complete 7-layer J.A.R.V.I.S. runtime container wired through JarvisKernel."""

    config: JarvisAppConfig
    kernel: JarvisKernel
    storage: StorageContainer
    bus: EventBus
    security: SecurityRuntime
    personality_services: PersonalityServices
    circumstance_engine: ProactiveCircumstanceEngine
    agents: AgentRuntime
    wake_detector: MultiWakeWordDetector
    ambient_buffer: AmbientAudioRingBuffer
    speech: VoiceSpeechServices
    social_bridge: ConversationalVoiceBridge
    voice_pipeline: VoicePipelineCoordinator
    ipc_bridge: CompanionIPCBridge
    computer: ComputerRuntimeServices
    browser: BrowserRuntime
    live_feeds: LiveFeedCoordinator
    gateway: CommandDeckGateway

    @classmethod
    def build(
        cls,
        config: JarvisAppConfig,
        *,
        allowed_roots: list[Path | str] | None = None,
        os_adapter: OSBackendAdapter | None = None,
        browser_adapter: BrowserBackendAdapter | None = None,
        stt_provider: BaseSTTProvider | None = None,
        http_transport: BaseHTTPTransport | None = None,
        register_default_tts_providers: bool = True,
    ) -> JarvisApplication:
        config.data_dir.mkdir(parents=True, exist_ok=True)
        db_url = config.database_url or f"sqlite:///{config.data_dir / 'jarvis_core.db'}"

        kernel = JarvisKernel(repo_root=config.repo_root)
        storage = register_storage_services(
            kernel,
            DatabaseManager(db_url),
            CredentialVault(config.data_dir / "vault.db", config.master_key),
            LocalVectorStore(config.data_dir / "vectors.db"),
        )
        bus = register_bus_services(
            kernel, EventBus(local_store_path=config.data_dir / "streams.db")
        )
        security = register_security_services(
            kernel,
            storage,
            bus,
            approval_signing_secret=config.approval_signing_secret,
        )
        personality_services = register_personality_services(kernel, storage, bus)
        social_engine = MultiSpeakerSocialEngine()
        social_bridge = ConversationalVoiceBridge(engine=social_engine)
        oration_path = config.repo_root / "config" / "oration_profile.yaml"
        if oration_path.is_file():
            try:
                import yaml  # type: ignore[import-untyped]

                raw_profile = yaml.safe_load(oration_path.read_text(encoding="utf-8"))
                if isinstance(raw_profile, dict):
                    social_bridge.apply_custom_oration_profile(raw_profile)
            except Exception:
                pass
        circumstance_engine = register_circumstance_service(kernel, bus)
        circumstance_engine.set_social_engine(social_engine)
        agents = register_agent_runtime_service(kernel, storage, bus, security)

        wake_detector = register_wake_word_service(
            kernel, storage, bus, config=config.voice_config
        )
        ambient_buffer = register_ambient_buffer_service(
            kernel, window_seconds=45, enabled=True
        )
        speech = register_speech_services(
            kernel,
            storage,
            bus,
            security,
            config=config.voice_config,
            wake_detector=wake_detector,
            personality=personality_services.personality,
            stt_provider=stt_provider,
            register_default_tts_providers=register_default_tts_providers,
        )
        voice_pipeline = register_voice_pipeline_service(
            kernel,
            wake_detector=wake_detector,
            speech=speech,
            agent_runtime=agents,
            security=security,
            bus=bus,
            personality=personality_services.personality,
            ambient_buffer=ambient_buffer,
            circumstance_engine=circumstance_engine,
            social_bridge=social_bridge,
        )
        ipc_bridge = register_companion_ipc_service(
            kernel,
            storage,
            bus,
            security,
            ipc_secret=config.ipc_secret,
            interruption=speech.interruption,
        )
        eff_os_adapter = os_adapter or (DryRunOSAdapter() if config.dry_run_computer else None)
        computer = register_computer_runtime_services(
            kernel,
            storage,
            bus,
            security,
            allowed_roots=allowed_roots,
            os_adapter=eff_os_adapter,
            screenshots_dir=config.data_dir / "screenshots",
            scratch_dir=config.data_dir / "scratch",
        )
        eff_browser_adapter = browser_adapter or (
            DryRunBrowserAdapter() if config.dry_run_computer else None
        )
        browser = register_browser_runtime_service(
            kernel,
            storage,
            bus,
            security,
            file_ops=computer.file_ops,
            adapter=eff_browser_adapter,
        )
        live_feeds = register_live_feed_service(
            kernel,
            bus,
            security,
            config=config.connectors_config,
            transport=http_transport,
        )
        gateway = register_interface_gateway_service(
            kernel,
            storage,
            bus,
            security,
            agents=agents,
            personality=personality_services.personality,
            interruption=speech.interruption,
            voice_pipeline=voice_pipeline,
            ambient_buffer=ambient_buffer,
            circumstance_engine=circumstance_engine,
            tts=speech.tts,
            live_feeds=live_feeds,
            social_bridge=social_bridge,
        )
        live_feeds.set_active_clients_provider(lambda: gateway.hub.client_count)

        return cls(
            config=config,
            kernel=kernel,
            storage=storage,
            bus=bus,
            security=security,
            personality_services=personality_services,
            circumstance_engine=circumstance_engine,
            agents=agents,
            wake_detector=wake_detector,
            ambient_buffer=ambient_buffer,
            speech=speech,
            social_bridge=social_bridge,
            voice_pipeline=voice_pipeline,
            ipc_bridge=ipc_bridge,
            computer=computer,
            browser=browser,
            live_feeds=live_feeds,
            gateway=gateway,
        )

    async def boot(self) -> None:
        report = await self.kernel.boot()
        if not report.succeeded:
            raise RuntimeError(f"JarvisKernel failed to boot: {report.error}")
        await register_all_25_agents(self.agents)
        bind_all_computer_tools(
            self.agents,
            self.computer.windows_os,
            self.computer.file_ops,
            self.browser,
            replace_existing=True,
        )

    async def shutdown(self) -> None:
        await self.kernel.shutdown()

    async def telemetry_snapshot(self) -> DeckTelemetryFrame:
        return await self.gateway.build_telemetry_frame()


def create_fastapi_app(
    config: JarvisAppConfig | None = None,
    *,
    runtime_app: JarvisApplication | None = None,
) -> Any:
    """Constructs the unified localhost-only FastAPI app with Lifespan, WS Deck, and HMAC IPC."""
    from fastapi import FastAPI

    jarvis_app = runtime_app or JarvisApplication.build(config or JarvisAppConfig.from_env())

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await jarvis_app.boot()
        try:
            yield
        finally:
            await jarvis_app.shutdown()

    api = FastAPI(
        title="PROJECT J.A.R.V.I.S. Local Core API",
        version="5.4.0",
        lifespan=lifespan,
    )
    api.state.jarvis = jarvis_app

    @api.get("/health")
    async def health() -> dict[str, Any]:
        snap = await jarvis_app.kernel.health_snapshot()
        return {
            "status": snap.overall_status.value,
            "agents_registered": len(jarvis_app.agents.list_registered_agents()),
            "lockdown_active": jarvis_app.security.lockdown.is_active,
            "ws_clients": jarvis_app.gateway.hub.client_count,
        }

    attach_interface_routes(api, jarvis_app.gateway)
    attach_ipc_routes(api, jarvis_app.ipc_bridge)
    return api
