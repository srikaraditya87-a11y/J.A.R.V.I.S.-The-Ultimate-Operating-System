"""Layer 5: Voice Intelligence Runtime — Multi-Wake-Word, VAD, STT & Streaming TTS.

Dependency rule: May ONLY import stdlib, third-party voice libs, jarvis_contracts (Layer 0),
backend.kernel (Layer 0), backend.storage (Layer 1), backend.bus (Layer 2),
backend.security (Layer 2), backend.orchestrator (Layer 3), backend.agents (Layer 4),
and backend.voice.*
"""

from __future__ import annotations

from jarvis_contracts import FeatureFlag, KernelLayer

from backend.bus import EventBus
from backend.kernel import JarvisKernel, ServiceDescriptor
from backend.storage import StorageContainer

from .models import (
    AudioDeviceInfo,
    AudioDeviceKind,
    AudioFrame,
    VoiceRuntimeConfig,
    WakeWordDetection,
    WakeWordScore,
)
from .vad import EnergyVAD, VADFrameResult, compute_pcm16_features
from .wake_word import (
    HybridKeywordWakeScorer,
    MultiWakeWordDetector,
    OpenWakeWordAdapter,
    WakeWordScorer,
)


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


__all__ = [
    "AudioDeviceInfo",
    "AudioDeviceKind",
    "AudioFrame",
    "EnergyVAD",
    "HybridKeywordWakeScorer",
    "MultiWakeWordDetector",
    "OpenWakeWordAdapter",
    "VADFrameResult",
    "VoiceRuntimeConfig",
    "WakeWordDetection",
    "WakeWordScore",
    "WakeWordScorer",
    "compute_pcm16_features",
    "register_wake_word_service",
]
