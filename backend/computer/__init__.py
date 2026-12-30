"""Layer 5: Computer Operator Runtime — Companion IPC, 9-Step File Ops, Windows OS & Playwright Browser.

Dependency rule: May ONLY import stdlib, third-party drivers, jarvis_contracts (Layer 0),
backend.kernel (Layer 0), backend.storage (Layer 1), backend.bus (Layer 2),
backend.security (Layer 2), backend.orchestrator (Layer 3), backend.agents (Layer 4),
backend.voice (Layer 5), and backend.computer.*
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from jarvis_contracts import FeatureFlag, KernelLayer

from backend.agents import AgentRuntime
from backend.bus import EventBus
from backend.kernel import JarvisKernel, ServiceDescriptor
from backend.security import SecurityRuntime
from backend.storage import StorageContainer
from backend.voice import VoiceInterruptionController

from .browser import (
    BrowserBackendAdapter,
    BrowserPageSnapshot,
    BrowserRuntime,
    BrowserSecurityError,
    DryRunBrowserAdapter,
    PlaywrightBrowserAdapter,
    SanitisedPageResult,
    WebSearchHit,
    bind_browser_and_media_tools,
    validate_browser_url,
)
from .file_ops import (
    FileOpKind,
    FileOpStepRecord,
    FileOperationRequest,
    FileOperationResult,
    FileOperationsEngine,
    FileSandboxError,
    default_safe_allowed_roots,
)
from .ipc import (
    CompanionIPCBridge,
    CompanionRegistration,
    IPCActionResponse,
    IPCAuthenticationError,
    IPCRequestHeaders,
    attach_ipc_routes,
    build_signed_ipc_headers,
    compute_ipc_signature,
)
from .windows_os import (
    DEFAULT_ALLOWED_APPS,
    DryRunOSAdapter,
    NativeWindowsOSAdapter,
    OSBackendAdapter,
    WindowsOSOperator,
    bind_windows_os_tools,
)


@dataclass
class ComputerRuntimeServices:
    file_ops: FileOperationsEngine
    windows_os: WindowsOSOperator


def register_companion_ipc_service(
    kernel: JarvisKernel,
    storage: StorageContainer,
    bus: EventBus,
    security: SecurityRuntime,
    *,
    ipc_secret: str,
    interruption: VoiceInterruptionController | None = None,
) -> CompanionIPCBridge:
    """Wires CompanionIPCBridge into JarvisKernel at Layer 5 (INTEGRATIONS)."""
    bridge = CompanionIPCBridge(
        storage=storage,
        bus=bus,
        security=security,
        ipc_secret=ipc_secret,
        interruption=interruption,
    )
    deps = ["storage_database", "event_bus", "security_runtime"]
    if interruption is not None:
        deps.append("voice_interruption_controller")

    kernel.register_service(
        ServiceDescriptor(
            name="computer_companion_ipc",
            layer=KernelLayer.INTEGRATIONS,
            dependencies=tuple(deps),
            required=False,
            description="Authenticated 127.0.0.1 HMAC-SHA256 IPC bridge for the Tauri Windows Companion.",
            startup=bridge.start,
            shutdown=bridge.stop,
            health_check=bridge.health_check,
        )
    )
    return bridge


def register_computer_runtime_services(
    kernel: JarvisKernel,
    storage: StorageContainer,
    bus: EventBus,
    security: SecurityRuntime,
    *,
    allowed_roots: list[Path | str] | None = None,
    os_adapter: OSBackendAdapter | None = None,
    screenshots_dir: Path | str | None = None,
    scratch_dir: Path | str | None = None,
) -> ComputerRuntimeServices:
    """Wires 9-Step FileOperationsEngine and WindowsOSOperator into JarvisKernel (Layer 5)."""
    file_ops = FileOperationsEngine(
        storage=storage,
        bus=bus,
        security=security,
        allowed_roots=allowed_roots,
    )
    windows_os = WindowsOSOperator(
        storage=storage,
        bus=bus,
        adapter=os_adapter,
        screenshots_dir=screenshots_dir,
        scratch_dir=scratch_dir,
        laptop_navigation_enabled=kernel.settings.is_feature_enabled(
            FeatureFlag.LAPTOP_NAVIGATION_MODE
        ),
    )

    kernel.register_service(
        ServiceDescriptor(
            name="computer_file_ops",
            layer=KernelLayer.INTEGRATIONS,
            dependencies=("storage_database", "event_bus", "security_runtime"),
            required=False,
            description="9-step approval-gated file operations engine with safe-root sandboxing.",
            startup=file_ops.start,
            shutdown=file_ops.stop,
            health_check=file_ops.health_check,
        )
    )
    kernel.register_service(
        ServiceDescriptor(
            name="computer_windows_os",
            layer=KernelLayer.INTEGRATIONS,
            dependencies=("storage_database", "event_bus"),
            required=False,
            description="Windows OS operator (volume %, screenshots, allowlisted apps, window ops).",
            startup=windows_os.start,
            shutdown=windows_os.stop,
            health_check=windows_os.health_check,
        )
    )
    return ComputerRuntimeServices(file_ops=file_ops, windows_os=windows_os)


def register_browser_runtime_service(
    kernel: JarvisKernel,
    storage: StorageContainer,
    bus: EventBus,
    security: SecurityRuntime,
    *,
    file_ops: FileOperationsEngine | None = None,
    adapter: BrowserBackendAdapter | None = None,
) -> BrowserRuntime:
    """Wires BrowserRuntime (Playwright + YouTube/Maps helpers) into JarvisKernel (Layer 5)."""
    browser = BrowserRuntime(
        storage=storage,
        bus=bus,
        security=security,
        file_ops=file_ops,
        adapter=adapter,
        music_controls_enabled=kernel.settings.is_feature_enabled(FeatureFlag.MUSIC_CONTROLS),
        laptop_navigation_enabled=kernel.settings.is_feature_enabled(
            FeatureFlag.LAPTOP_NAVIGATION_MODE
        ),
    )
    deps = ["storage_database", "event_bus", "security_runtime"]
    if file_ops is not None:
        deps.append("computer_file_ops")

    kernel.register_service(
        ServiceDescriptor(
            name="computer_browser_runtime",
            layer=KernelLayer.INTEGRATIONS,
            dependencies=tuple(deps),
            required=False,
            description="Managed Playwright browser runtime with SSRF, lockdown, injection isolation & safe downloads.",
            startup=browser.start,
            shutdown=browser.stop,
            health_check=browser.health_check,
        )
    )
    return browser


def bind_all_computer_tools(
    runtime: AgentRuntime,
    os_operator: WindowsOSOperator,
    file_engine: FileOperationsEngine,
    browser_runtime: BrowserRuntime,
    *,
    replace_existing: bool = True,
) -> list[str]:
    """Binds all Phase 5 Windows OS, 9-Step File Ops, Browser, and Media tools into AgentRuntime."""
    os_tools = bind_windows_os_tools(
        runtime, os_operator, file_engine, replace_existing=replace_existing
    )
    web_tools = bind_browser_and_media_tools(
        runtime, browser_runtime, replace_existing=replace_existing
    )
    return [*os_tools, *web_tools]


__all__ = [
    "BrowserBackendAdapter",
    "BrowserPageSnapshot",
    "BrowserRuntime",
    "BrowserSecurityError",
    "CompanionIPCBridge",
    "CompanionRegistration",
    "ComputerRuntimeServices",
    "DEFAULT_ALLOWED_APPS",
    "DryRunBrowserAdapter",
    "DryRunOSAdapter",
    "FileOpKind",
    "FileOpStepRecord",
    "FileOperationRequest",
    "FileOperationResult",
    "FileOperationsEngine",
    "FileSandboxError",
    "IPCActionResponse",
    "IPCAuthenticationError",
    "IPCRequestHeaders",
    "NativeWindowsOSAdapter",
    "OSBackendAdapter",
    "PlaywrightBrowserAdapter",
    "SanitisedPageResult",
    "WebSearchHit",
    "WindowsOSOperator",
    "attach_ipc_routes",
    "bind_all_computer_tools",
    "bind_browser_and_media_tools",
    "bind_windows_os_tools",
    "build_signed_ipc_headers",
    "compute_ipc_signature",
    "default_safe_allowed_roots",
    "register_browser_runtime_service",
    "register_companion_ipc_service",
    "register_computer_runtime_services",
    "validate_browser_url",
]
