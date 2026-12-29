"""Layer 0 core enumerations for Project J.A.R.V.I.S. (v5.3)."""

from __future__ import annotations

from enum import Enum, IntEnum


class KernelLayer(IntEnum):
    """Strict 7-layer architecture ordering. Layer N may only import 0..N-1."""

    CONTRACTS = 0
    STORAGE_CRYPTO = 1
    SECURITY_BUS = 2
    ORCHESTRATOR = 3
    AGENTS_COMMANDS = 4
    INTEGRATIONS = 5
    INTERFACE = 6


class TaskState(str, Enum):
    """All 9 persistent states of the Task State Machine."""

    PENDING = "PENDING"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    TIMED_OUT = "TIMED_OUT"


class ModelTier(str, Enum):
    """Dynamic Model Router tiers."""

    FAST = "FAST"
    BALANCED = "BALANCED"
    ADVANCED = "ADVANCED"


class ServiceStatus(str, Enum):
    """Health statuses surfaced on the Diagnostics HUD."""

    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    UNAVAILABLE = "UNAVAILABLE"
    DISABLED = "DISABLED"


class StreamChannel(str, Enum):
    """Redis Streams event bus channels (Layer 2)."""

    VOICE_EVENTS = "jarvis:voice.events"
    TASK_LIFECYCLE = "jarvis:task.lifecycle"
    LIVE_FEEDS = "jarvis:live.feeds"
    SECURITY_AUDIT = "jarvis:security.audit"
    TELEMETRY_60HZ = "jarvis:telemetry.60hz"


class ApprovalCategory(str, Enum):
    """9-category approval gate protecting non-idempotent / sensitive actions."""

    FILE_DESTRUCTIVE = "FILE_DESTRUCTIVE"
    EXTERNAL_COMMS_SEND = "EXTERNAL_COMMS_SEND"
    FINANCIAL_ACTION = "FINANCIAL_ACTION"
    OS_SYSTEM_CHANGE = "OS_SYSTEM_CHANGE"
    BROWSER_FORM_SUBMIT = "BROWSER_FORM_SUBMIT"
    CREDENTIAL_ACCESS = "CREDENTIAL_ACCESS"
    NETWORK_EXTERNAL_WRITE = "NETWORK_EXTERNAL_WRITE"
    CAMERA_CAPTURE = "CAMERA_CAPTURE"
    CLOUD_SANDBOX_TRANSFER = "CLOUD_SANDBOX_TRANSFER"


class ApprovalStatus(str, Enum):
    """Lifecycle status of an ApprovalRecord."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    DENIED = "DENIED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class MemoryLayer(str, Enum):
    """5-layer semantic memory hierarchy."""

    SESSION = "SESSION"
    PROJECT = "PROJECT"
    PREFERENCE = "PREFERENCE"
    KNOWLEDGE = "KNOWLEDGE"
    EXECUTION = "EXECUTION"


class VoiceMode(str, Enum):
    """Interactive voice behavior modes."""

    COMPANION_TALK_FIRST = "COMPANION_TALK_FIRST"
    PROACTIVE = "PROACTIVE"
    QUIET = "QUIET"


class WakeWord(str, Enum):
    """Supported always-on wake words and arrival macro triggers."""

    HEY_JARVIS = "Hey JARVIS"
    JARVIS = "JARVIS"
    HEY_J = "Hey J"
    J_SHORT = "J"
    DADDYS_HOME = "Daddy's home"


class LiveFeedType(str, Enum):
    """Universal live feed categories."""

    WEATHER = "WEATHER"
    MARKETS = "MARKETS"
    SPORTS = "SPORTS"
    NEWS = "NEWS"
    LOCAL_CITY = "LOCAL_CITY"


class AgentId(str, Enum):
    """The 25 Principal Agents defined in the v5.3 architecture."""

    ORCHESTRATOR = "01_orchestrator"
    SYSTEM_CONTROL = "02_system_control"
    DIAGNOSTICS = "03_diagnostics"
    WEB_BROWSER = "04_web_browser"
    NAVIGATION = "05_navigation"
    COMMS = "06_comms"
    NEWS = "07_news"
    WEATHER = "08_weather"
    FINANCE = "09_finance"
    SPORTS = "10_sports"
    MEMORY = "11_memory"
    RESEARCH = "12_research"
    SCHEDULER = "13_scheduler"
    WELLBEING = "14_wellbeing"
    INTERFACE_SECURITY = "15_interface_security"
    CODING = "16_coding"
    COMPUTER_VISION = "17_computer_vision"
    ENGINEERING = "18_engineering"
    AUTOMATION = "19_automation"
    CREATIVE = "20_creative"
    LEARNING = "21_learning"
    DATA_INTELLIGENCE = "22_data_intelligence"
    INTEGRATION_MGMT = "23_integration_mgmt"
    SECURITY_PRIVACY = "24_security_privacy"
    MEDIA_UTILITIES = "25_media_utilities"
