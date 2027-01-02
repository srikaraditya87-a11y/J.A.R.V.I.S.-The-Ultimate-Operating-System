export type DataFreshness = "live" | "delayed" | "cached" | "unavailable";
export type DeckMode = "focus_neural" | "command_deck";
export type CenterpieceView = "neural_network" | "earth_globe";
export type AgentMatrixStatus = "IDLE" | "LISTENING" | "EXECUTING";

export interface FeedWidgetStatus {
  widget_id: string;
  label: string;
  freshness: DataFreshness;
  source: string | null;
  summary: string;
  payload: Record<string, unknown>;
  updated_at: string;
}

export interface AgentMatrixRow {
  index: number;
  agent_id: string;
  display_name: string;
  status: AgentMatrixStatus;
  active_task_count: number;
  activity_level: number;
}

export interface RecentActivityItem {
  activity_id: string;
  title: string;
  category: string;
  outcome: string;
  timestamp: string;
}

export interface SituationalState {
  posture: string;
  ambient_buffer_enabled: boolean;
  ambient_window_seconds: number;
  camera_enabled: boolean;
  proactive_brief: string;
  stimulus_energy: number;
  stimulus_source: string;
  social_situation?: string | null;
  guest_present?: boolean;
  updated_at: string;
}

export interface PanelGeometry {
  panel_id: string;
  label: string;
  x: number;
  y: number;
  width: number;
  height: number;
  visible: boolean;
  pinned: boolean;
  z_index: number;
}

export interface LayoutBundle {
  layout_id: string;
  name: string;
  version: number;
  environment: string;
  active_workspace: string;
  active_workspace_slug: string;
  deck_mode: DeckMode;
  centerpiece: CenterpieceView;
  accent_hex: string;
  manual_layout_locked: boolean;
  snap_to_grid: boolean;
  reduced_motion: boolean;
  high_contrast: boolean;
  panels: PanelGeometry[];
  updated_at: string;
}

export interface DeckVisualState {
  deck_mode: DeckMode;
  centerpiece: CenterpieceView;
  environment: string;
  active_workspace: string;
  active_workspace_slug: string;
  accent_hex: string;
  background_hex: string;
  manual_layout_locked: boolean;
  snap_to_grid: boolean;
  reduced_motion: boolean;
  high_contrast: boolean;
  hovered: boolean;
  active_layout_id: string | null;
  panels: PanelGeometry[];
}

export interface DeckTelemetryFrame {
  frame_id: string;
  timestamp: string;
  kernel_status: string;
  uptime_seconds: number;
  visual_state: DeckVisualState;
  situational: SituationalState;
  conversation_mode: string;
  voice_state: string;
  lockdown_active: boolean;
  music_controls_enabled: boolean;
  laptop_navigation_status: string;
  host_vitals: {
    os?: string;
    logical_cores?: number;
    cpu_load_pct?: number;
    ram_used_pct?: number;
    disk_used_pct?: number;
    disk_free_gb?: number;
  };
  active_tasks_count: number;
  pending_approvals_count: number;
  pending_approvals: PendingApprovalDetail[];
  registered_agents_count: number;
  active_agents_count: number;
  agents_matrix: AgentMatrixRow[];
  orchestrator_steps: OrchestratorStepItem[];
  recent_activity: RecentActivityItem[];
  feed_widgets: FeedWidgetStatus[];
}

export interface OrchestratorStepItem {
  step_name: string;
  status: "completed" | "running" | "pending";
  duration_ms: number | null;
}

export interface PendingApprovalDetail {
  approval_id: string;
  category: string;
  requesting_agent: string;
  command_id: string;
  summary: string;
  exact_action_preview: Record<string, unknown>;
  status: string;
  requested_at: string;
}

export interface ChatEntry {
  id: string;
  role: "user" | "jarvis";
  text: string;
  timestamp: string;
}

export interface WorkspaceSnapshot {
  slug: string;
  title: string;
  pillar: string;
  summary: string;
  data: Record<string, unknown>;
  actions_available: string[];
  generated_at: string;
}

export interface AutoSurfacePayload {
  reason: string;
  target_mode: DeckMode;
  fullscreen: boolean;
  stimulus_energy: number;
  trigger: string;
}

export interface DeckWSMessage {
  message_id: string;
  message_type: "telemetry_frame" | "bus_event" | "command_ack" | "auto_surface";
  channel: string;
  payload: Record<string, unknown>;
  emitted_at: string;
}

export interface WorkspaceCatalogItem {
  slug: string;
  label: string;
  pillar: "KERNEL" | "MIND" | "WORLD" | "LIFE";
}

export const WORKSPACES_17: WorkspaceCatalogItem[] = [
  { slug: "command_deck", label: "Command Deck", pillar: "KERNEL" },
  { slug: "cognitive_chat", label: "Cognitive Chat", pillar: "MIND" },
  { slug: "live_agent_matrix", label: "Live Agent Matrix", pillar: "KERNEL" },
  { slug: "globe_3d", label: "3D Globe", pillar: "WORLD" },
  { slug: "news", label: "News", pillar: "WORLD" },
  { slug: "markets", label: "Markets", pillar: "WORLD" },
  { slug: "research", label: "Research", pillar: "MIND" },
  { slug: "memory_vault", label: "Memory Vault", pillar: "MIND" },
  { slug: "custom_commands", label: "Custom Commands", pillar: "KERNEL" },
  { slug: "reports", label: "Reports", pillar: "MIND" },
  { slug: "comms_calendar", label: "Comms & Calendar", pillar: "LIFE" },
  { slug: "web_media", label: "Web & Media", pillar: "WORLD" },
  { slug: "engineering_workshop", label: "Engineering", pillar: "KERNEL" },
  { slug: "coding_studio", label: "Coding Studio", pillar: "KERNEL" },
  { slug: "sports_live", label: "Universal Sports", pillar: "WORLD" },
  { slug: "security_airlock", label: "Security Airlock", pillar: "KERNEL" },
  { slug: "settings", label: "Settings", pillar: "LIFE" },
];
