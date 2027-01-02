"""Layer 3: Intelligence Core — Dynamic Model Router, 6-Layer Context, Personality & Tone Pulse.

Dependency rule: May ONLY import stdlib, third-party libs, jarvis_contracts (Layer 0),
backend.kernel (Layer 0), backend.storage (Layer 1), backend.bus (Layer 2),
backend.security (Layer 2), and backend.orchestrator.*
"""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_contracts import ConversationMode, FeatureFlag, KernelLayer

from backend.bus import EventBus
from backend.kernel import JarvisKernel, ServiceDescriptor
from backend.security import SecurityRuntime
from backend.storage import StorageContainer

from .circumstance import (
    CircumstanceAssessment,
    DesktopContextSignal,
    ProactiveCircumstanceEngine,
    ProactiveInterjectionDecision,
    SituationalPosture,
    SituationalSnapshot,
    StagedActionProposal,
    UpcomingMeetingSignal,
    register_circumstance_service,
)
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
from .personality import (
    EARLY_PROFILE_BASELINE,
    MATURE_PROFILE_BASELINE,
    PersonalityEngine,
    ProactiveCalloutResult,
)
from .phrases import (
    DEFAULT_PHRASE_ENTRIES,
    PhraseDeliveryDecision,
    PhraseEntry,
    PhraseLibrary,
)
from .providers import (
    BaseModelProvider,
    GeminiProvider,
    OllamaProvider,
    OpenAICompatibleProvider,
    ProviderError,
)
from .router import DynamicModelRouter, ModelRoutingError
from .social_awareness import (
    AmbientConversationMemory,
    AmbientTurn,
    MultiSpeakerSocialEngine,
    OrationComposer,
    OrationStyleProfile,
    SocialDecision,
    SocialSituation,
    SpeakerRole,
)
from .tone_pulse import ToneWellbeingAnalyser


@dataclass
class ConversationCoreServices:
    context: ContextManager
    conversation: ConversationEngine


@dataclass
class PersonalityServices:
    personality: PersonalityEngine
    tone_analyser: ToneWellbeingAnalyser
    phrases: PhraseLibrary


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
        if cfg.ollama_api_key:
            router.register_provider(
                OllamaProvider(
                    base_url=cfg.ollama_cloud_base_url,
                    api_key=cfg.ollama_api_key,
                    provider_name="ollama_cloud",
                    locality=ProviderLocality.CLOUD,
                )
            )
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


def register_personality_services(
    kernel: JarvisKernel,
    storage: StorageContainer,
    bus: EventBus,
    *,
    phrases: PhraseLibrary | None = None,
) -> PersonalityServices:
    """Wires PersonalityEngine, 52-Phrase Library, and Opt-In Tone Pulse (Layer 3)."""
    phrase_lib = phrases or PhraseLibrary()
    initial_mode = (
        ConversationMode.COMPANION_TALK_FIRST
        if kernel.settings.is_feature_enabled(FeatureFlag.COMPANION_TALK_FIRST)
        else ConversationMode.PROACTIVE
    )
    default_tone_opt_in = kernel.settings.is_feature_enabled(
        FeatureFlag.TONE_WELLBEING_PULSE
    )

    personality = PersonalityEngine(
        storage.settings, bus, phrase_lib, initial_mode=initial_mode
    )
    tone_analyser = ToneWellbeingAnalyser(
        storage.settings, bus, default_opt_in=default_tone_opt_in
    )

    async def _startup() -> None:
        await personality.start()
        await tone_analyser.load_persisted_preference()

    kernel.register_service(
        ServiceDescriptor(
            name="orchestrator_personality_engine",
            layer=KernelLayer.ORCHESTRATOR,
            dependencies=("storage_database", "event_bus"),
            required=True,
            description="Dynamic British-English personality, Talk-First governor, 52-phrase library & opt-in tone pulse.",
            startup=_startup,
            shutdown=personality.stop,
            health_check=personality.health_check,
        )
    )
    return PersonalityServices(
        personality=personality,
        tone_analyser=tone_analyser,
        phrases=phrase_lib,
    )


def register_conversation_services(
    kernel: JarvisKernel,
    storage: StorageContainer,
    bus: EventBus,
    security: SecurityRuntime,
    router: DynamicModelRouter,
    *,
    personality_services: PersonalityServices | None = None,
) -> ConversationCoreServices:
    """Wires 6-layer ContextManager and ConversationEngine into JarvisKernel (Layer 3)."""
    context_mgr = ContextManager(storage, bus, security.injection_guard)
    conv_engine = ConversationEngine(
        storage,
        bus,
        context_mgr,
        router,
        personality=personality_services.personality if personality_services else None,
        tone_analyser=personality_services.tone_analyser if personality_services else None,
    )

    conv_deps = ["orchestrator_context_manager", "orchestrator_model_router"]
    if personality_services is not None:
        conv_deps.append("orchestrator_personality_engine")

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
            dependencies=tuple(conv_deps),
            required=True,
            description="Persistent multi-turn conversation engine with anti-fabrication guard.",
            startup=conv_engine.start,
            shutdown=conv_engine.stop,
            health_check=conv_engine.health_check,
        )
    )
    return ConversationCoreServices(context=context_mgr, conversation=conv_engine)


__all__ = [
    "AmbientConversationMemory",
    "AmbientTurn",
    "AttemptRecord",
    "BaseModelProvider",
    "CircumstanceAssessment",
    "ContextBundle",
    "ContextManager",
    "ConversationCoreServices",
    "ConversationEngine",
    "ConversationTurnResult",
    "DEFAULT_PHRASE_ENTRIES",
    "DesktopContextSignal",
    "DynamicModelRouter",
    "EARLY_PROFILE_BASELINE",
    "ExternalContextInput",
    "GeminiProvider",
    "MATURE_PROFILE_BASELINE",
    "ModelCapabilities",
    "ModelMessage",
    "ModelRequest",
    "ModelResponse",
    "ModelRoutingError",
    "ModelSpec",
    "MultiSpeakerSocialEngine",
    "OllamaProvider",
    "OpenAICompatibleProvider",
    "OrationComposer",
    "OrationStyleProfile",
    "PersonalityEngine",
    "PersonalityServices",
    "PhraseDeliveryDecision",
    "PhraseEntry",
    "PhraseLibrary",
    "ProactiveCalloutResult",
    "ProactiveCircumstanceEngine",
    "ProactiveInterjectionDecision",
    "ProviderCompletion",
    "ProviderError",
    "ProviderLocality",
    "ReferenceKind",
    "ResolvedReference",
    "RouterConfig",
    "SanitisedExternalContext",
    "SituationalPosture",
    "SituationalSnapshot",
    "SocialDecision",
    "SocialSituation",
    "SpeakerRole",
    "StagedActionProposal",
    "ToneWellbeingAnalyser",
    "UpcomingMeetingSignal",
    "register_circumstance_service",
    "register_conversation_services",
    "register_model_router_service",
    "register_personality_services",
]
