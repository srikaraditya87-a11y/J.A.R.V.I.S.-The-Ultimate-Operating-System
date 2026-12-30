export type DataFreshness = "live" | "delayed" | "cached" | "unavailable";

export interface FeedWidgetStatus {
  widget_id: string;
  label: string;
  freshness: DataFreshness;
  source: string | null;
  summary: string;
  payload: Record<string, unknown>;
  updated_at: string;
}

export interface DeckVisualState {
  environment: string;
  active_workspace: string;
  accent_hex: string;
  background_hex: string;
  manual_layout_locked: boolean;
  reduced_motion: boolean;
  high_contrast: boolean;
  active_layout_id: string | null;
}

export interface DeckTelemetryFrame {
  frame_id: string;
  timestamp: string;
  kernel_status: string;
  visual_state: DeckVisualState;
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
  registered_agents_count: number;
  feed_widgets: FeedWidgetStatus[];
}

export interface DeckWSMessage {
  message_id: string;
  message_type: "telemetry_frame" | "bus_event" | "command_ack";
  channel: string;
  payload: Record<string, unknown>;
  emitted_at: string;
}

export interface PendingApprovalItem {
  approval_id: string;
  category: string;
  requesting_agent: string;
  command_id: string;
  summary: string;
  status: string;
  requested_at: string;
}
