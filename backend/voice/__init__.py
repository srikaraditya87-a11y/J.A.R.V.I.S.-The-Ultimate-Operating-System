"""Layer 5: Voice Intelligence Runtime — Wake-Word, VAD, Streaming STT, TTS, F9 & Pipeline.

Dependency rule: May ONLY import stdlib, third-party voice libs, jarvis_contracts (Layer 0),
backend.kernel (Layer 0), backend.storage (Layer 1), backend.bus (Layer 2),
backend.security (Layer 2), backend.orchestrator (Layer 3), backend.agents (Layer 4),
backend.commands (Layer 4), and backend.voice.*
"""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_contracts import FeatureFlag, KernelLayer

from backend.agents import AgentRuntime
from backend.bus import EventBus
from backend.commands import VoiceMacroMatcher
from backend.kernel import JarvisKernel, ServiceDescriptor
from backend.orchestrator import (
    ConversationEngine,
    PersonalityEngine,
    ProactiveCircumstanceEngine,
)
from backend.security import SecurityRuntime
from backend.storage import StorageContainer

from .ambient_buffer import (
    AmbientAudioRingBuffer,
    AmbientContextResult,
    register_ambient_buffer_service,
)
from .conversational_bridge import (
    ConversationalTurnResult,
    ConversationalVoiceBridge,
    LightweightSpeakerIdentifier,
)
from .interrupt import AudioSinkCallback, InterruptionRecord, VoiceInterruptionController
from .models import (
    AudioDeviceInfo,
    AudioDeviceKind,
    AudioFrame,
    VoiceRuntimeConfig,
    WakeWordDetection,
    WakeWordScore,
)
from .pipeline import VoicePipelineCoordinator, VoicePipelineState, VoiceTurnOutcome
from .stt import (
    BaseSTTProvider,
    FasterWhisperSTTProvider,
    STTProviderError,
    StreamingSTTService,
    TranscriptChunk,
)
from .tts import (
    AudioOutputChunk,
    BaseTTSProvider,
    ElevenLabsTTSProvider,
    FishAudioTTSProvider,
    PiperLocalTTSProvider,
    SpeechSynthesisResult,
    TTSProviderError,
    VoiceTTSRouter,
    split_speech_segments,
)
from .vad import EnergyVAD, VADFrameResult, compute_pcm16_features
from .wake_word import (
    HybridKeywordWakeScorer,
    MultiWakeWordDetector,
    OpenWakeWordAdapter,
    WakeWordScorer,
)


@dataclass
class VoiceSpeechServices:
    stt: StreamingSTTService
    tts: VoiceTTSRouter
    interruption: VoiceInterruptionController


def register_wake_word_service(
    kernel: JarvisKernel,
    storage: StorageContainer,
    bus: EventBus,
    *,
    config: VoiceRuntimeConfig | None = None,
    scorer: WakeWordScorer | None = None,
) -> MultiWakeWordDetector:
    """Wires MultiWakeWordDetector into JarvisKernel at Layer 5 (INTEGRATIONS)."""
    cfg = config or VoiceRuntimeConfig()
    detector = MultiWakeWordDetector(
        settings=storage.settings,
        bus=bus,
        config=cfg.wake_word_config,
        scorer=scorer,
        active_window_sec=cfg.active_conversation_window_sec,
        debounce_ms=cfg.debounce_ms,
        laptop_navigation_enabled=kernel.settings.is_feature_enabled(
            FeatureFlag.LAPTOP_NAVIGATION_MODE
        ),
    )

    kernel.register_service(
        ServiceDescriptor(
            name="voice_wake_word_detector",
            layer=KernelLayer.INTEGRATIONS,
            dependencies=("storage_database", "event_bus"),
            required=False,
            description="Always-on multi-wake-word detector with dual-tier 'J' guard and voice barge-in.",
            startup=detector.start,
            shutdown=detector.stop,
            health_check=detector.health_check,
        )
    )
    return detector


def register_speech_services(
    kernel: JarvisKernel,
    storage: StorageContainer,
    bus: EventBus,
    security: SecurityRuntime,
    *,
    config: VoiceRuntimeConfig | None = None,
    wake_detector: MultiWakeWordDetector | None = None,
    personality: PersonalityEngine | None = None,
    stt_provider: BaseSTTProvider | None = None,
    register_default_tts_providers: bool = True,
) -> VoiceSpeechServices:
    """Wires Streaming STT, ElevenLabs/Piper TTS Router, and F9 Interruption Controller (Layer 5)."""
    cfg = config or VoiceRuntimeConfig()
    stt = StreamingSTTService(
        provider=stt_provider or FasterWhisperSTTProvider(model_size=cfg.whisper_model_size),
        vad=EnergyVAD(aggressiveness=cfg.wake_word_config.vad_aggressiveness),
    )
    tts = VoiceTTSRouter(
        settings=storage.settings,
        bus=bus,
        config=cfg,
        lockdown=security.lockdown,
    )
    if register_default_tts_providers:
        if cfg.fishaudio_api_key:
            tts.register_provider(
                FishAudioTTSProvider(
                    api_key=cfg.fishaudio_api_key,
                    default_voice_id=cfg.fishaudio_voice_id,
                    model=cfg.fishaudio_model,
                )
            )
        tts.register_provider(
            ElevenLabsTTSProvider(
                api_key=cfg.elevenlabs_api_key,
                default_voice_id=cfg.elevenlabs_voice_id,
            )
        )
        tts.register_provider(PiperLocalTTSProvider(voice_model=cfg.piper_voice_model))

    interruption = VoiceInterruptionController(
        tts=tts,
        bus=bus,
        wake_detector=wake_detector,
        personality=personality,
    )

    kernel.register_service(
        ServiceDescriptor(
            name="voice_stt_service",
            layer=KernelLayer.INTEGRATIONS,
            dependencies=("event_bus",),
            required=False,
            description="Streaming faster-whisper STT service with VAD natural-pause endpointing.",
            startup=stt.start,
            shutdown=stt.stop,
            health_check=stt.health_check,
        )
    )
    kernel.register_service(
        ServiceDescriptor(
            name="voice_tts_router",
            layer=KernelLayer.INTEGRATIONS,
            dependencies=("storage_database", "event_bus", "security_runtime"),
            required=False,
            description="Provider-agnostic streaming TTS router (ElevenLabs primary + Piper British fallback).",
            startup=tts.start,
            shutdown=tts.stop,
            health_check=tts.health_check,
        )
    )
    kernel.register_service(
        ServiceDescriptor(
            name="voice_interruption_controller",
            layer=KernelLayer.INTEGRATIONS,
            dependencies=("voice_tts_router", "event_bus"),
            required=False,
            description="Instant F9, voice barge-in, and 'Stand down' speech interruption controller.",
            startup=interruption.start,
            shutdown=interruption.stop,
            health_check=interruption.health_check,
        )
    )
    return VoiceSpeechServices(stt=stt, tts=tts, interruption=interruption)


def register_voice_pipeline_service(
    kernel: JarvisKernel,
    *,
    wake_detector: MultiWakeWordDetector,
    speech: VoiceSpeechServices,
    agent_runtime: AgentRuntime,
    security: SecurityRuntime,
    bus: EventBus,
    personality: PersonalityEngine | None = None,
    conversation: ConversationEngine | None = None,
    macro_matcher: VoiceMacroMatcher | None = None,
    ambient_buffer: AmbientAudioRingBuffer | None = None,
    circumstance_engine: ProactiveCircumstanceEngine | None = None,
    social_bridge: ConversationalVoiceBridge | None = None,
) -> VoicePipelineCoordinator:
    """Wires end-to-end VoicePipelineCoordinator into JarvisKernel at Layer 5 (INTEGRATIONS)."""
    coordinator = VoicePipelineCoordinator(
        wake_detector=wake_detector,
        stt=speech.stt,
        interruption=speech.interruption,
        agent_runtime=agent_runtime,
        security=security,
        bus=bus,
        personality=personality,
        conversation=conversation,
        macro_matcher=macro_matcher,
        ambient_buffer=ambient_buffer,
        circumstance_engine=circumstance_engine,
        social_bridge=social_bridge,
    )
    kernel.register_service(
        ServiceDescriptor(
            name="voice_pipeline_coordinator",
            layer=KernelLayer.INTEGRATIONS,
            dependencies=(
                "voice_wake_word_detector",
                "voice_stt_service",
                "voice_interruption_controller",
                "agent_runtime",
                "security_runtime",
            ),
            required=False,
            description="End-to-end voice loop connecting wake detection, STT, 30 voice macros, 25 agents, and streaming TTS.",
            startup=coordinator.start,
            shutdown=coordinator.stop,
            health_check=coordinator.health_check,
        )
    )
    return coordinator


__all__ = [
    "AmbientAudioRingBuffer",
    "AmbientContextResult",
    "AudioDeviceInfo",
    "AudioDeviceKind",
    "AudioFrame",
    "AudioOutputChunk",
    "AudioSinkCallback",
    "BaseSTTProvider",
    "BaseTTSProvider",
    "ConversationalTurnResult",
    "ConversationalVoiceBridge",
    "ElevenLabsTTSProvider",
    "EnergyVAD",
    "FasterWhisperSTTProvider",
    "FishAudioTTSProvider",
    "HybridKeywordWakeScorer",
    "InterruptionRecord",
    "LightweightSpeakerIdentifier",
    "MultiWakeWordDetector",
    "OpenWakeWordAdapter",
    "PiperLocalTTSProvider",
    "STTProviderError",
    "SpeechSynthesisResult",
    "StreamingSTTService",
    "TTSProviderError",
    "TranscriptChunk",
    "VADFrameResult",
    "VoiceInterruptionController",
    "VoicePipelineCoordinator",
    "VoicePipelineState",
    "VoiceRuntimeConfig",
    "VoiceSpeechServices",
    "VoiceTTSRouter",
    "VoiceTurnOutcome",
    "WakeWordDetection",
    "WakeWordScore",
    "WakeWordScorer",
    "compute_pcm16_features",
    "register_ambient_buffer_service",
    "register_speech_services",
    "register_voice_pipeline_service",
    "register_wake_word_service",
    "split_speech_segments",
]
