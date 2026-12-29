from __future__ import annotations

from enum import StrEnum


class KernelLayer(StrEnum):
    """Strict boot & dependency order (Section 2.3)."""

    CONTRACTS = "contracts"
    STORAGE_CRYPTO = "storage_crypto"
    SECURITY_BUS = "security_bus"
    ORCHESTRATOR = "orchestrator"
    AGENTS = "agents"
    INTEGRATIONS = "integrations"
    INTERFACE = "interface"


class FeatureFlag(StrEnum):
    """Global feature gates tracked across the runtime."""

    COMPANION_TALK_FIRST = "companion_talk_first"
    TONE_WELLBEING_PULSE = "tone_wellbeing_pulse"
    MUSIC_CONTROLS = "music_controls"                      # Disabled in v5.2+
    LAPTOP_NAVIGATION_MODE = "laptop_navigation_mode"      # ON HOLD (Section 9.6)
    CLOUD_SANDBOX = "cloud_sandbox"


class AgentDomain(StrEnum):
    """Exactly 25 Principal Agent domains (Section 10, updated v5.2)."""

    ORCHESTRATOR = "agent_01_orchestrator"
    SYSTEM_CONTROL = "agent_02_system_control"
    DIAGNOSTICS = "agent_03_diagnostics"
    WEB_BROWSER = "agent_04_web_browser"
    NAVIGATION = "agent_05_navigation"
    COMMUNICATIONS = "agent_06_communications"
    NEWS = "agent_07_news"
    WEATHER = "agent_08_weather"
    FINANCE = "agent_09_finance"
    SPORTS = "agent_10_sports"
    MEMORY = "agent_11_memory"
    RESEARCH = "agent_12_research"
    SCHEDULER = "agent_13_scheduler"
    WELLBEING = "agent_14_wellbeing"
    INTERFACE_SECURITY = "agent_15_interface_security"
    CODING = "agent_16_coding"
    COMPUTER_VISION = "agent_17_computer_vision"
    ENGINEERING = "agent_18_engineering"
    AUTOMATION = "agent_19_automation"
    CREATIVE = "agent_20_creative"
    LEARNING = "agent_21_learning"
    DATA_INTELLIGENCE = "agent_22_data_intelligence"
    INTEGRATIONS = "agent_23_integrations"
    SECURITY_PRIVACY = "agent_24_security_privacy"
    MEDIA_UTILITIES = "agent_25_media_utilities"           # Non-music media in v5.2


class TaskState(StrEnum):
    """Persistent task execution states (Section 19)."""

    CREATED = "created"
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RECOVERY_PENDING = "recovery_pending"


class ModelRoutingProfile(StrEnum):
    """Dynamic model routing profiles (Section 11)."""

    FAST = "fast"
    BALANCED = "balanced"
    ADVANCED = "advanced"


class ConversationMode(StrEnum):
    """Voice & proactivity modes (Sections 5.4 & 29)."""

    COMPANION_TALK_FIRST = "companion_talk_first"
    PROACTIVE = "proactive"
    QUIET = "quiet"


class PersonalityProfile(StrEnum):
    """Evolutionary personality baselines (Section 3.3)."""

    EARLY = "early"
    MATURE = "mature"


class WakeWordTrigger(StrEnum):
    """Multi-wake-word voice triggers (v5.2)."""

    HEY_JARVIS = "hey_jarvis"
    JARVIS = "jarvis"
    HEY_J = "hey_j"
    J = "j"
    DADDYS_HOME = "daddys_home"
    USE_MY_LAPTOP = "use_my_laptop"                        # Reserved / ON HOLD


class VisualEnvironment(StrEnum):
    """Command Deck 3D visual environments — 100% original geometric identity."""

    HOME_ARRIVAL = "home_arrival"
    ENGINEERING_WORKSHOP = "engineering_workshop"
    NEURAL_CORE = "neural_core"
    GLOBAL_INTELLIGENCE = "global_intelligence"
    FOCUS = "focus"
    NIGHT = "night"


class NotificationPriority(StrEnum):
    """Proactive event priority tiers (Section 16.1)."""

    CRITICAL = "critical"
    IMPORTANT = "important"
    INFORMATIONAL = "informational"
    ROUTINE = "routine"


class ApprovalCategory(StrEnum):
    """Actions requiring explicit user confirmation (Section 18.1)."""

    SEND_MESSAGE = "send_message"
    PUBLISH_CONTENT = "publish_content"
    DELETE_FILE = "delete_file"
    OVERWRITE_FILE = "overwrite_file"
    SECURITY_CHANGE = "security_change"
    INSTALL_SOFTWARE = "install_software"
    PRIVILEGED_OP = "privileged_op"
    FINANCIAL_ACTION = "financial_action"
    SENSITIVE_ACCESS = "sensitive_access"


class ConnectorStatus(StrEnum):
    """9-stage integration verification lifecycle (Section 13.3)."""

    PLANNED = "planned"
    DISCOVERED = "discovered"
    AUTH_CONFIGURED = "auth_configured"
    CONNECTED = "connected"
    READ_TESTED = "read_tested"
    WRITE_TESTED = "write_tested"
    VERIFIED = "verified"
    DISABLED = "disabled"
    REVOKED = "revoked"
