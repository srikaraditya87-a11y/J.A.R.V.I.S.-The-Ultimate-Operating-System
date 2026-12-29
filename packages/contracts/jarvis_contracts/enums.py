"""Layer 0 core enumerations for PROJECT J.A.R.V.I.S. (v5.3)."""

from __future__ import annotations

from enum import StrEnum


class KernelLayer(StrEnum):
    CONTRACTS = "contracts"
    STORAGE_CRYPTO = "storage_crypto"
    SECURITY_BUS = "security_bus"
    ORCHESTRATOR = "orchestrator"
    AGENTS = "agents"
    INTEGRATIONS = "integrations"
    INTERFACE = "interface"


class FeatureFlag(StrEnum):
    COMPANION_TALK_FIRST = "companion_talk_first"
    TONE_WELLBEING_PULSE = "tone_wellbeing_pulse"
    MUSIC_CONTROLS = "music_controls"
    LAPTOP_NAVIGATION_MODE = "laptop_navigation_mode"
    CLOUD_SANDBOX = "cloud_sandbox"


class AgentDomain(StrEnum):
    AGENT_01_ORCHESTRATOR = "agent_01_orchestrator"
    AGENT_02_SYSTEM_CONTROL = "agent_02_system_control"
    AGENT_03_DIAGNOSTICS = "agent_03_diagnostics"
    AGENT_04_WEB_BROWSER = "agent_04_web_browser"
    AGENT_05_NAVIGATION = "agent_05_navigation"
    AGENT_06_COMMUNICATIONS = "agent_06_communications"
    AGENT_07_NEWS = "agent_07_news"
    AGENT_08_WEATHER = "agent_08_weather"
    AGENT_09_FINANCE = "agent_09_finance"
    AGENT_10_SPORTS = "agent_10_sports"
    AGENT_11_MEMORY = "agent_11_memory"
    AGENT_12_RESEARCH = "agent_12_research"
    AGENT_13_SCHEDULER = "agent_13_scheduler"
    AGENT_14_WELLBEING = "agent_14_wellbeing"
    AGENT_15_INTERFACE_SECURITY = "agent_15_interface_security"
    AGENT_16_CODING = "agent_16_coding"
    AGENT_17_COMPUTER_VISION = "agent_17_computer_vision"
    AGENT_18_ENGINEERING = "agent_18_engineering"
    AGENT_19_AUTOMATION = "agent_19_automation"
    AGENT_20_CREATIVE = "agent_20_creative"
    AGENT_21_LEARNING = "agent_21_learning"
    AGENT_22_DATA_INTELLIGENCE = "agent_22_data_intelligence"
    AGENT_23_INTEGRATIONS = "agent_23_integrations"
    AGENT_24_SECURITY_PRIVACY = "agent_24_security_privacy"
    AGENT_25_MEDIA_UTILITIES = "agent_25_media_utilities"


class TaskState(StrEnum):
    CREATED = "created"
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RECOVERY_PENDING = "recovery_pending"


class ApprovalCategory(StrEnum):
    FILE_DESTRUCTIVE = "file_destructive"
    EXTERNAL_COMMS_SEND = "external_comms_send"
    FINANCIAL_ACTION = "financial_action"
    OS_SYSTEM_CHANGE = "os_system_change"
    BROWSER_FORM_SUBMIT = "browser_form_submit"
    CREDENTIAL_ACCESS = "credential_access"
    NETWORK_EXTERNAL_WRITE = "network_external_write"
    CAMERA_CAPTURE = "camera_capture"
    CLOUD_SANDBOX_TRANSFER = "cloud_sandbox_transfer"


class ConnectorStatus(StrEnum):
    CONNECTED = "connected"
    DEGRADED = "degraded"
    DISCONNECTED = "disconnected"
    AUTH_REQUIRED = "auth_required"
    RATE_LIMITED = "rate_limited"
    DISABLED = "disabled"


class ConversationMode(StrEnum):
    COMPANION_TALK_FIRST = "companion_talk_first"
    PROACTIVE = "proactive"
    QUIET = "quiet"


class ModelRoutingProfile(StrEnum):
    FAST = "fast"
    BALANCED = "balanced"
    ADVANCED = "advanced"


class NotificationPriority(StrEnum):
    CRITICAL = "critical"
    IMPORTANT = "important"
    INFORMATIONAL = "informational"
    BACKGROUND = "background"


class PersonalityProfile(StrEnum):
    EARLY = "early"
    MATURE = "mature"


class VisualEnvironment(StrEnum):
    HOME_ARRIVAL = "home_arrival"
    STARK_WORKSHOP = "stark_workshop"
    NEURAL_CORE = "neural_core"
    GLOBAL_INTELLIGENCE = "global_intelligence"
    FOCUS = "focus"
    NIGHT = "night"


class WakeWordTrigger(StrEnum):
    HEY_JARVIS = "Hey JARVIS"
    JARVIS = "JARVIS"
    HEY_J = "Hey J"
    J = "J"
    DADDYS_HOME = "Daddy's home"
