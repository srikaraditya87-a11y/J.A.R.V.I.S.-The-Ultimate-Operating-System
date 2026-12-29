"""Layer 0: Strict shared contracts for PROJECT J.A.R.V.I.S. (v5.3).

Dependency rule: This package MUST NOT import from storage, security, bus,
orchestrator, agents, integrations, or interface layers.
"""

from .agents import AgentDescriptor, AgentExecutionRecord, SubagentDescriptor, TaskRecord
from .commands import (
    CommandDefinition,
    CommandExecutionRequest,
    CommandExecutionResult,
    RetryPolicy,
)
from .deck import (
    DeckLayoutSnapshot,
    HolographicInfoCard,
    ObservationTier,
    Vector3D,
    VisualFinding,
    VisualObjectNode,
    WorkspaceId,
)
from .enums import (
    AgentDomain,
    ApprovalCategory,
    ConnectorStatus,
    ConversationMode,
    FeatureFlag,
    KernelLayer,
    ModelRoutingProfile,
    NotificationPriority,
    PersonalityProfile,
    TaskState,
    VisualEnvironment,
    WakeWordTrigger,
)
from .live_feeds import (
    DataFreshness,
    FeedCategory,
    LiveFeedSnapshot,
    LiveSubscription,
    ScheduledRoutineRule,
)
from .memory import MemoryLayer, MemoryQuery, MemoryRecord, MemorySearchHit, ProvenanceKind
from .personal_trackers import (
    ConversationalToneState,
    ExpenseRecord,
    IdeaCaptureEntry,
    LaptopNavigationSession,
    OvernightResearchJob,
    WellbeingTonePulse,
)
from .security import (
    ApprovalRequest,
    ApprovalStatus,
    AuditEvent,
    PromptInjectionVerdict,
    SecurityLockdownState,
)
from .voice import (
    InterruptSource,
    PersonalityParameters,
    SpeechInterruptEvent,
    VoiceProvider,
    VoiceSessionState,
    WakeWordConfig,
)

__all__ = [
    "AgentDescriptor",
    "AgentDomain",
    "AgentExecutionRecord",
    "ApprovalCategory",
    "ApprovalRequest",
    "ApprovalStatus",
    "AuditEvent",
    "CommandDefinition",
    "CommandExecutionRequest",
    "CommandExecutionResult",
    "ConnectorStatus",
    "ConversationMode",
    "ConversationalToneState",
    "DataFreshness",
    "DeckLayoutSnapshot",
    "ExpenseRecord",
    "FeatureFlag",
    "FeedCategory",
    "HolographicInfoCard",
    "IdeaCaptureEntry",
    "InterruptSource",
    "KernelLayer",
    "LaptopNavigationSession",
    "LiveFeedSnapshot",
    "LiveSubscription",
    "MemoryLayer",
    "MemoryQuery",
    "MemoryRecord",
    "MemorySearchHit",
    "ModelRoutingProfile",
    "NotificationPriority",
    "ObservationTier",
    "OvernightResearchJob",
    "PersonalityParameters",
    "PersonalityProfile",
    "PromptInjectionVerdict",
    "ProvenanceKind",
    "RetryPolicy",
    "ScheduledRoutineRule",
    "SecurityLockdownState",
    "SpeechInterruptEvent",
    "SubagentDescriptor",
    "TaskRecord",
    "TaskState",
    "Vector3D",
    "VisualEnvironment",
    "VisualFinding",
    "VisualObjectNode",
    "VoiceProvider",
    "VoiceSessionState",
    "WakeWordConfig",
    "WakeWordTrigger",
    "WellbeingTonePulse",
    "WorkspaceId",
]
