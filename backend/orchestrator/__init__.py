"""Layer 3: Intelligence Core — Dynamic Model Router, 6-Layer Context Manager & Conversation Engine.

Dependency rule: May ONLY import stdlib, third-party libs, jarvis_contracts (Layer 0),
backend.kernel (Layer 0), backend.storage (Layer 1), backend.bus (Layer 2),
backend.security (Layer 2), and backend.orchestrator.*
"""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_contracts import KernelLayer

from backend.bus import EventBus
from backend.kernel import JarvisKernel, ServiceDescriptor
from backend.security import SecurityRuntime
from backend.storage import StorageContainer

from .context import (
    ContextBundle,
    ContextManager,
    ExternalContextInput,
    ReferenceKind,
    ResolvedReference,
    SanitisedExternalContext,
)
from .conversation import ConversationEngine, ConversationTurnResult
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


@dataclass
class ConversationCoreServices:
    context: ContextManager
    conversation: ConversationEngine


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


def register_conversation_services(
    kernel: JarvisKernel,
    storage: StorageContainer,
    bus: EventBus,
    security: SecurityRuntime,
    router: DynamicModelRouter,
) -> ConversationCoreServices:
    """Wires 6-layer ContextManager and ConversationEngine into JarvisKernel (Layer 3)."""
    context_mgr = ContextManager(storage, bus, security.injection_guard)
    conv_engine = ConversationEngine(storage, bus, context_mgr, router)

    kernel.register_service(
        ServiceDescriptor(
            name="orchestrator_context_manager",
            layer=KernelLayer.ORCHESTRATOR,
            dependencies=("storage_database", "storage_crypto_vault", "event_bus", "security_runtime"),
            required=True,
            description="6-layer conversational context assembler and grounded reference resolver.",
            startup=context_mgr.start,
            shutdown=context_mgr.stop,
            health_check=context_mgr.health_check,
        )
    )
    kernel.register_service(
        ServiceDescriptor(
            name="orchestrator_conversation_engine",
            layer=KernelLayer.ORCHESTRATOR,
            dependencies=("orchestrator_context_manager", "orchestrator_model_router"),
            required=True,
            description="Persistent multi-turn conversation engine with anti-fabrication guard.",
            startup=conv_engine.start,
            shutdown=conv_engine.stop,
            health_check=conv_engine.health_check,
        )
    )
    return ConversationCoreServices(context=context_mgr, conversation=conv_engine)


__all__ = [
    "AttemptRecord",
    "BaseModelProvider",
    "ContextBundle",
    "ContextManager",
    "ConversationCoreServices",
    "ConversationEngine",
    "ConversationTurnResult",
    "DynamicModelRouter",
    "ExternalContextInput",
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
    "ReferenceKind",
    "ResolvedReference",
    "RouterConfig",
    "SanitisedExternalContext",
    "register_conversation_services",
    "register_model_router_service",
]
