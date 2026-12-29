/**
 * Project J.A.R.V.I.S. (v5.3) — Layer 0 TypeScript Mirror Contracts
 * Kept 1:1 synchronized with `backend/contracts/`.
 */

export enum KernelLayer {
  CONTRACTS = 0,
  STORAGE_CRYPTO = 1,
  SECURITY_BUS = 2,
  ORCHESTRATOR = 3,
  AGENTS_COMMANDS = 4,
  INTEGRATIONS = 5,
  INTERFACE = 6,
}

export const TaskState = {
  PENDING: "PENDING",
  QUEUED: "QUEUED",
  RUNNING: "RUNNING",
  AWAITING_APPROVAL: "AWAITING_APPROVAL",
  PAUSED: "PAUSED",
  COMPLETED: "COMPLETED",
  FAILED: "FAILED",
  CANCELLED: "CANCELLED",
  TIMED_OUT: "TIMED_OUT",
} as const;
export type TaskState = (typeof TaskState)[keyof typeof TaskState];

export const ModelTier = {
  FAST: "FAST",
  BALANCED: "BALANCED",
  ADVANCED: "ADVANCED",
} as const;
export type ModelTier = (typeof ModelTier)[keyof typeof ModelTier];

export const ServiceStatus = {
  HEALTHY: "HEALTHY",
  DEGRADED: "DEGRADED",
  UNAVAILABLE: "UNAVAILABLE",
  DISABLED: "DISABLED",
} as const;
export type ServiceStatus = (typeof ServiceStatus)[keyof typeof ServiceStatus];

export const StreamChannel = {
  VOICE_EVENTS: "jarvis:voice.events",
  TASK_LIFECYCLE: "jarvis:task.lifecycle",
  LIVE_FEEDS: "jarvis:live.feeds",
  SECURITY_AUDIT: "jarvis:security.audit",
  TELEMETRY_60HZ: "jarvis:telemetry.60hz",
} as const;
export type StreamChannel = (typeof StreamChannel)[keyof typeof StreamChannel];

export const ApprovalCategory = {
  FILE_DESTRUCTIVE: "FILE_DESTRUCTIVE",
  EXTERNAL_COMMS_SEND: "EXTERNAL_COMMS_SEND",
  FINANCIAL_ACTION: "FINANCIAL_ACTION",
  OS_SYSTEM_CHANGE: "OS_SYSTEM_CHANGE",
  BROWSER_FORM_SUBMIT: "BROWSER_FORM_SUBMIT",
  CREDENTIAL_ACCESS: "CREDENTIAL_ACCESS",
  NETWORK_EXTERNAL_WRITE: "NETWORK_EXTERNAL_WRITE",
  CAMERA_CAPTURE: "CAMERA_CAPTURE",
  CLOUD_SANDBOX_TRANSFER: "CLOUD_SANDBOX_TRANSFER",
} as const;
export type ApprovalCategory =
  (typeof ApprovalCategory)[keyof typeof ApprovalCategory];

export const ApprovalStatus = {
  PENDING: "PENDING",
  APPROVED: "APPROVED",
  DENIED: "DENIED",
  EXPIRED: "EXPIRED",
  REVOKED: "REVOKED",
} as const;
export type ApprovalStatus =
  (typeof ApprovalStatus)[keyof typeof ApprovalStatus];

export const MemoryLayer = {
  SESSION: "SESSION",
  PROJECT: "PROJECT",
  PREFERENCE: "PREFERENCE",
  KNOWLEDGE: "KNOWLEDGE",
  EXECUTION: "EXECUTION",
} as const;
export type MemoryLayer = (typeof MemoryLayer)[keyof typeof MemoryLayer];

export const VoiceMode = {
  COMPANION_TALK_FIRST: "COMPANION_TALK_FIRST",
  PROACTIVE: "PROACTIVE",
  QUIET: "QUIET",
} as const;
export type VoiceMode = (typeof VoiceMode)[keyof typeof VoiceMode];

export const WakeWord = {
  HEY_JARVIS: "Hey JARVIS",
  JARVIS: "JARVIS",
  HEY_J: "Hey J",
  J_SHORT: "J",
  DADDYS_HOME: "Daddy's home",
} as const;
export type WakeWord = (typeof WakeWord)[keyof typeof WakeWord];

export const LiveFeedType = {
  WEATHER: "WEATHER",
  MARKETS: "MARKETS",
  SPORTS: "SPORTS",
  NEWS: "NEWS",
  LOCAL_CITY: "LOCAL_CITY",
} as const;
export type LiveFeedType = (typeof LiveFeedType)[keyof typeof LiveFeedType];

export const VisualEnvironment = {
  HOME_ARRIVAL: "HOME_ARRIVAL",
  STARK_WORKSHOP: "STARK_WORKSHOP",
  NEURAL_CORE: "NEURAL_CORE",
  GLOBAL_INTELLIGENCE: "GLOBAL_INTELLIGENCE",
  FOCUS: "FOCUS",
  NIGHT: "NIGHT",
} as const;
export type VisualEnvironment =
  (typeof VisualEnvironment)[keyof typeof VisualEnvironment];

export const AgentId = {
  ORCHESTRATOR: "01_orchestrator",
  SYSTEM_CONTROL: "02_system_control",
  DIAGNOSTICS: "03_diagnostics",
  WEB_BROWSER: "04_web_browser",
  NAVIGATION: "05_navigation",
  COMMS: "06_comms",
  NEWS: "07_news",
  WEATHER: "08_weather",
  FINANCE: "09_finance",
  SPORTS: "10_sports",
  MEMORY: "11_memory",
  RESEARCH: "12_research",
  SCHEDULER: "13_scheduler",
  WELLBEING: "14_wellbeing",
  INTERFACE_SECURITY: "15_interface_security",
  CODING: "16_coding",
  COMPUTER_VISION: "17_computer_vision",
  ENGINEERING: "18_engineering",
  AUTOMATION: "19_automation",
  CREATIVE: "20_creative",
  LEARNING: "21_learning",
  DATA_INTELLIGENCE: "22_data_intelligence",
  INTEGRATION_MGMT: "23_integration_mgmt",
  SECURITY_PRIVACY: "24_security_privacy",
  MEDIA_UTILITIES: "25_media_utilities",
} as const;
export type AgentId = (typeof AgentId)[keyof typeof AgentId];

export interface FeatureFlags {
  readonly COMPANION_TALK_FIRST: boolean;
  readonly TONE_WELLBEING_PULSE: boolean;
  readonly MUSIC_CONTROLS: boolean;
  readonly LAPTOP_NAVIGATION_MODE: boolean;
  readonly CLOUD_SANDBOX: boolean;
}

export const LOCKED_FEATURE_FLAGS: FeatureFlags = Object.freeze({
  COMPANION_TALK_FIRST: true,
  TONE_WELLBEING_PULSE: true,
  MUSIC_CONTROLS: false,
  LAPTOP_NAVIGATION_MODE: false,
  CLOUD_SANDBOX: false,
});

export interface TaskRecord {
  task_id: string;
  parent_task_id?: string | null;
  conversation_id?: string | null;
  owner_agent_id: AgentId;
  title: string;
  state: TaskState;
  idempotency_key?: string | null;
  approval_id?: string | null;
  retry_count: number;
  max_retries: number;
  timeout_seconds: number;
  payload: Record<string, unknown>;
  result?: Record<string, unknown> | null;
  error_message?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ApprovalRecord {
  approval_id: string;
  idempotency_key: string;
  category: ApprovalCategory;
  requested_by_agent: AgentId;
  action_summary: string;
  target_resource: string;
  status: ApprovalStatus;
  decided_by?: string | null;
  created_at: string;
  decided_at?: string | null;
  expires_at?: string | null;
}

export interface VoiceEvent {
  event_id: string;
  session_id: string;
  event_type: string;
  wake_word?: WakeWord | null;
  transcript?: string | null;
  confidence?: number | null;
  false_trigger_guard_passed: boolean;
  latency_ms?: number | null;
  occurred_at: string;
}

export interface TonePulseSnapshot {
  snapshot_id: string;
  opt_in_enabled: boolean;
  session_minutes: number;
  fatigue_score: number;
  tone_label: string;
  non_medical_disclaimer: string;
  suggested_break: boolean;
  captured_at: string;
}

export interface LiveFeedEvent {
  feed_id: string;
  feed_type: LiveFeedType;
  source: string;
  headline: string;
  symbol_or_topic?: string | null;
  numeric_value?: number | null;
  delta_percent?: number | null;
  is_live: boolean;
  metadata: Record<string, string>;
  observed_at: string;
}

export interface VisualObject {
  object_id: string;
  widget_type: string;
  workspace: string;
  x: number;
  y: number;
  z: number;
  width: number;
  height: number;
  opacity: number;
  pinned: boolean;
  group_id?: string | null;
  color_token?: string | null;
  metadata: Record<string, string>;
}

export interface DeckLayout {
  layout_id: string;
  name: string;
  environment: VisualEnvironment;
  version: number;
  locked: boolean;
  reduced_motion: boolean;
  objects: VisualObject[];
  updated_at: string;
}
