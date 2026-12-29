"""Layer 0: Pure Contracts — Pydantic schemas, enums, and locked feature flags.

Hard Kernel Rule: Layer 0 modules may only import from Python stdlib,
`pydantic`, and other Layer 0 modules. Never import from Layers 1-6.
"""

from .agents import AgentDefinition, AgentExecutionRequest, AgentExecutionResult, SubagentDefinition, TaskRecord
from .commands import CommandDefinition, CommandExecutionRequest, CommandExecutionResult, McuMacroDefinition
from .deck import DeckLayout, NotificationItem, VisualEnvironment, VisualObject
from .enums import (
    AgentId,
    ApprovalCategory,
    ApprovalStatus,
    KernelLayer,
    LiveFeedType,
    MemoryLayer,
    ModelTier,
    ServiceStatus,
    StreamChannel,
    TaskState,
    VoiceMode,
    WakeWord,
)
from .flags import FeatureFlags, load_feature_flags
from .live_feeds import LiveFeedEvent, LiveSubscription, WorldClockEntry
from .memory import EmbeddingMeta, KnowledgeDocument, MemoryRecord
from .personal_trackers import ExpenseEntry, IdeaBankEntry, MorningBriefing
from .security import ApprovalRecord, AuditEvent, PermissionGrant, PromptGuardVerdict
from .voice import TonePulseSnapshot, VoiceEvent, VoiceSessionState

__all__ = [
    # Enums
    "AgentId",
    "ApprovalCategory",
    "ApprovalStatus",
    "KernelLayer",
    "LiveFeedType",
    "MemoryLayer",
    "ModelTier",
    "ServiceStatus",
    "StreamChannel",
    "TaskState",
    "VoiceMode",
    "WakeWord",
    # Flags
    "FeatureFlags",
    "load_feature_flags",
    # Agents & tasks
    "AgentDefinition",
    "AgentExecutionRequest",
    "AgentExecutionResult",
    "SubagentDefinition",
    "TaskRecord",
    # Commands
    "CommandDefinition",
    "CommandExecutionRequest",
    "CommandExecutionResult",
    "McuMacroDefinition",
    # Memory
    "EmbeddingMeta",
    "KnowledgeDocument",
    "MemoryRecord",
    # Voice
    "TonePulseSnapshot",
    "VoiceEvent",
    "VoiceSessionState",
    # Deck
    "DeckLayout",
    "NotificationItem",
    "VisualEnvironment",
    "VisualObject",
    # Security
    "ApprovalRecord",
    "AuditEvent",
    "PermissionGrant",
    "PromptGuardVerdict",
    # Live feeds
    "LiveFeedEvent",
    "LiveSubscription",
    "WorldClockEntry",
    # Personal trackers
    "ExpenseEntry",
    "IdeaBankEntry",
    "MorningBriefing",
]
