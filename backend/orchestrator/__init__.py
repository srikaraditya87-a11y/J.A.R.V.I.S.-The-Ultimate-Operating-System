"""Layer 3: Intelligence Core — Dynamic Model Router, Context Manager, Personality & Tone Pulse.

Dependency rule: May ONLY import stdlib, third-party libs, jarvis_contracts (Layer 0),
backend.kernel (Layer 0), backend.storage (Layer 1), backend.bus (Layer 2),
backend.security (Layer 2), and backend.orchestrator.*
"""

from __future__ import annotations

from jarvis_contracts import KernelLayer

from backend.bus import EventBus
from backend.kernel import JarvisKernel, ServiceDescriptor
from backend.security import SecurityRuntime
from backend.storage import StorageContainer

from .models import (
    AttemptRecord,
    ModelCapabilities,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ModelSpec,
    ProviderCompletion,
    ProviderLocality,
    RouterConfig,
)
from .providers import (
    BaseModelProvider,
    GeminiProvider,
    OllamaProvider,
    OpenAICompatibleProvider,
    ProviderError,
)
from .router import DynamicModelRouter, ModelRoutingError


def register_model_router_service(
    kernel: JarvisKernel,
    storage: StorageContainer,
    bus: EventBus,
    security: SecurityRuntime,
    *,
    config: RouterConfig | None = None,
    register_default_adapters: bool = True,
) -> DynamicModelRouter:
    """Wires DynamicModelRouter into JarvisKernel at Layer 3 (ORCHESTRATOR)."""
    cfg = config or RouterConfig()
    router = DynamicModelRouter(
        execution_repo=storage.model_executions,
        bus=bus,
        lockdown=security.lockdown,
    )

    if register_default_adapters:
        router.register_provider(OllamaProvider(cfg.ollama_base_url))
        if cfg.gemini_api_key:
            router.register_provider(GeminiProvider(cfg.gemini_api_key))
        if cfg.hosted_base_url:
            router.register_provider(
                OpenAICompatibleProvider(cfg.hosted_base_url, cfg.hosted_api_key)
            )
        for spec in cfg.build_default_catalog():
            router.register_model(spec)

    kernel.register_service(
        ServiceDescriptor(
            name="orchestrator_model_router",
            layer=KernelLayer.ORCHESTRATOR,
            dependencies=("storage_database", "event_bus", "security_runtime"),
            required=True,
            description="Multi-criteria dynamic model router with fallback and execution ledger.",
            startup=router.start,
            shutdown=router.stop,
            health_check=router.health_check,
        )
    )
    return router


__all__ = [
    "AttemptRecord",
    "BaseModelProvider",
    "DynamicModelRouter",
    "GeminiProvider",
    "ModelCapabilities",
    "ModelMessage",
    "ModelRequest",
    "ModelResponse",
    "ModelRoutingError",
    "ModelSpec",
    "OllamaProvider",
    "OpenAICompatibleProvider",
    "ProviderCompletion",
    "ProviderError",
    "ProviderLocality",
    "RouterConfig",
    "register_model_router_service",
]
