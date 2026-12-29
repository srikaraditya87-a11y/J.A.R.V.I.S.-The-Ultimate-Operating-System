/**
 * Layer 0 TypeScript Mirror for PROJECT J.A.R.V.I.S. (v5.3)
 * Must stay 1:1 aligned with packages/contracts/jarvis_contracts.
 */

export type KernelLayer =
  | "contracts"
  | "storage_crypto"
  | "security_bus"
  | "orchestrator"
  | "agents"
  | "integrations"
  | "interface";

export type FeatureFlag =
  | "companion_talk_first"
  | "tone_wellbeing_pulse"
  | "music_controls"
  | "laptop_navigation_mode"
  | "cloud_sandbox";

export type AgentDomain =
  | "agent_01_orchestrator"
  | "agent_02_system_control"
  | "agent_03_diagnostics"
  | "agent_04_web_browser"
  | "agent_05_navigation"
  | "agent_06_communications"
  | "agent_07_news"
  | "agent_08_weather"
  | "agent_09_finance"
  | "agent_10_sports"
  | "agent_11_memory"
  | "agent_12_research"
  | "agent_13_scheduler"
  | "agent_14_wellbeing"
  | "agent_15_interface_security"
  | "agent_16_coding"
  | "agent_17_computer_vision"
  | "agent_18_engineering"
  | "agent_19_automation"
  | "agent_20_creative"
  | "agent_21_learning"
  | "agent_22_data_intelligence"
  | "agent_23_integrations"
  | "agent_24_security_privacy"
  | "agent_25_media_utilities";

export type TaskState =
  | "created"
  | "queued"
  | "running"
  | "waiting_for_approval"
  | "paused"
  | "completed"
  | "failed"
  | "cancelled"
  | "recovery_pending";

export type ConversationMode = "companion_talk_first" | "proactive" | "quiet";

export type VisualEnvironment =
  | "home_arrival"
  | "engineering_workshop"
  | "neural_core"
  | "global_intelligence"
  | "focus"
  | "night";

export type WorkspaceId =
  | "home"
  | "neural_core"
  | "agents"
  | "research"
  | "engineering"
  | "computer"
  | "browser"
  | "global_intelligence"
  | "communications"
  | "calendar"
  | "memory"
  | "integrations"
  | "diagnostics"
  | "automation"
  | "coding"
  | "media"
  | "settings";

export type DataFreshness = "live" | "delayed" | "stale" | "unavailable";

export interface Vector3D {
  x: number;
  y: number;
  z: number;
}

export interface VisualObjectNode {
  object_id: string;
  object_type: string;
  label: string;
  position: Vector3D;
  rotation: Vector3D;
  scale: Vector3D;
  depth_layer: number;
  transparency: number;
  colour_hex: string;
  illumination: number;
  animation_speed: number;
  visible: boolean;
  pinned: boolean;
  group_id?: string | null;
  data_source?: string | null;
  associated_agent?: AgentDomain | null;
  is_approximate_model: boolean;
}

export interface DeckLayoutSnapshot {
  layout_id: string;
  name: string;
  version: number;
  environment: VisualEnvironment;
  active_workspace: WorkspaceId;
  manual_layout_locked: boolean;
  snap_to_grid: boolean;
  reduced_motion: boolean;
  high_contrast: boolean;
  objects: VisualObjectNode[];
  saved_at: string;
}

export interface TaskRecord {
  task_id: string;
  parent_task_id?: string | null;
  request_text: string;
  owner_agent: AgentDomain;
  assigned_subagents: string[];
  state: TaskState;
  priority: number;
  progress_pct: number;
  is_overnight_job: boolean;
  result?: Record<string, unknown> | null;
  error_message?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ApprovalRequest {
  approval_id: string;
  category: string;
  requesting_agent: AgentDomain;
  command_id: string;
  summary: string;
  exact_action_preview: Record<string, unknown>;
  idempotency_key: string;
  status: "pending" | "approved" | "denied" | "expired";
  requested_at: string;
}

export interface WellbeingTonePulse {
  pulse_id: string;
  opt_in_enabled: boolean;
  detected_tone:
    | "calm_focused"
    | "formal_neutral"
    | "rushed_terse"
    | "frustrated_stressed"
    | "fatigued_late_hours";
  continuous_work_minutes: number;
  is_late_night_session: boolean;
  recommended_assistant_style: string;
  suggest_break: boolean;
  disclaimer: string;
  recorded_at: string;
}

export interface LiveFeedSnapshot {
  subscription_id: string;
  category: string;
  source_name: string;
  source_url?: string | null;
  status: DataFreshness;
  payload: Record<string, unknown>;
  fetched_at: string;
  error_reason?: string | null;
}

export interface SpeechInterruptEvent {
  event_id: string;
  source: "global_f9" | "voice_barge_in" | "stand_down_macro" | "ui_button";
  preserve_background_tasks: boolean;
  switch_to_quiet_mode: boolean;
  timestamp: string;
}
