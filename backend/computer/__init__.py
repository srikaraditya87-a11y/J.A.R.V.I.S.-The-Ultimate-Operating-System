"""Layer 5: Computer Operator Runtime & Authenticated Native Windows Companion IPC.

Dependency rule: May ONLY import stdlib, third-party drivers, jarvis_contracts (Layer 0),
backend.kernel (Layer 0), backend.storage (Layer 1), backend.bus (Layer 2),
backend.security (Layer 2), backend.orchestrator (Layer 3), backend.agents (Layer 4),
backend.voice (Layer 5), and backend.computer.*
"""

from __future__ import annotations

from jarvis_contracts import KernelLayer

from backend.bus import EventBus
from backend.kernel import JarvisKernel, ServiceDescriptor
from backend.security import SecurityRuntime
from backend.storage import StorageContainer
from backend.voice import VoiceInterruptionController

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


__all__ = [
    "CompanionIPCBridge",
    "CompanionRegistration",
    "IPCActionResponse",
    "IPCAuthenticationError",
    "IPCRequestHeaders",
    "attach_ipc_routes",
    "build_signed_ipc_headers",
    "compute_ipc_signature",
    "register_companion_ipc_service",
]
