import type {
  AutoSurfacePayload,
  DeckTelemetryFrame,
  DeckWSMessage,
  LayoutBundle,
  WorkspaceSnapshot,
} from "./deckTypes";

export const LOCAL_API_BASE = "http://127.0.0.1:8000";
export const LOCAL_WS_URL = "ws://127.0.0.1:8000/ws/v1/deck";

export interface DeckSocketCallbacks {
  onTelemetry: (frame: DeckTelemetryFrame) => void;
  onAutoSurface?: (payload: AutoSurfacePayload) => void;
  onBusEvent?: (channel: string, payload: Record<string, unknown>) => void;
  onCommandAck?: (payload: Record<string, unknown>) => void;
  onLatencySample?: (ms: number) => void;
  onConnectionChange: (connected: boolean) => void;
}

export class LocalDeckSocketClient {
  private socket: WebSocket | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private pingTimer: ReturnType<typeof setInterval> | null = null;
  private stopped = false;

  constructor(private readonly callbacks: DeckSocketCallbacks) {}

  connect(): void {
    this.stopped = false;
    this.openSocket();
  }

  disconnect(): void {
    this.stopped = true;
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.pingTimer !== null) {
      clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
    if (this.socket !== null) {
      this.socket.close();
      this.socket = null;
    }
  }

  sendCommand(commandType: string, payload: Record<string, unknown> = {}): boolean {
    if (this.socket === null || this.socket.readyState !== WebSocket.OPEN) {
      return false;
    }
    this.socket.send(
      JSON.stringify({
        command_type: commandType,
        actor: "local_owner",
        payload,
      })
    );
    return true;
  }

  private openSocket(): void {
    if (this.stopped || typeof WebSocket === "undefined") {
      return;
    }
    const ws = new WebSocket(LOCAL_WS_URL);
    this.socket = ws;

    ws.onopen = () => {
      this.callbacks.onConnectionChange(true);
      this.pingTimer = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "ping", sent_at: performance.now() }));
        }
      }, 4000);
    };

    ws.onmessage = (event) => {
      try {
        const raw = JSON.parse(String(event.data)) as Record<string, unknown>;
        if (raw.type === "pong" && typeof raw.sent_at === "number") {
          const rtt = Math.max(1, Math.round(performance.now() - raw.sent_at));
          this.callbacks.onLatencySample?.(rtt);
          return;
        }
        const msg = raw as unknown as DeckWSMessage;
        if (msg.message_type === "telemetry_frame") {
          this.callbacks.onTelemetry(msg.payload as unknown as DeckTelemetryFrame);
        } else if (msg.message_type === "auto_surface" && this.callbacks.onAutoSurface) {
          this.callbacks.onAutoSurface(msg.payload as unknown as AutoSurfacePayload);
        } else if (msg.message_type === "bus_event" && this.callbacks.onBusEvent) {
          this.callbacks.onBusEvent(msg.channel, msg.payload);
        } else if (msg.message_type === "command_ack" && this.callbacks.onCommandAck) {
          this.callbacks.onCommandAck(msg.payload);
        }
      } catch {
        // Ignore malformed packets without interrupting the HUD loop
      }
    };

    ws.onclose = () => {
      this.callbacks.onConnectionChange(false);
      if (this.pingTimer !== null) {
        clearInterval(this.pingTimer);
        this.pingTimer = null;
      }
      if (!this.stopped) {
        this.reconnectTimer = setTimeout(() => this.openSocket(), 2000);
      }
    };

    ws.onerror = () => {
      ws.close();
    };
  }
}

export async function postDeckCommand(
  commandType: string,
  payload: Record<string, unknown> = {}
): Promise<Record<string, unknown>> {
  const res = await fetch(`${LOCAL_API_BASE}/api/v1/deck/command`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      command_type: commandType,
      actor: "local_owner",
      payload,
    }),
  });
  if (!res.ok) {
    throw new Error(`Command '${commandType}' failed (${res.status})`);
  }
  return (await res.json()) as Record<string, unknown>;
}

export async function fetchSavedLayouts(): Promise<{
  active_layout_id: string | null;
  layouts: LayoutBundle[];
}> {
  const res = await fetch(`${LOCAL_API_BASE}/api/v1/deck/layouts`);
  if (!res.ok) {
    return { active_layout_id: null, layouts: [] };
  }
  const body = (await res.json()) as {
    data?: { active_layout_id?: string | null; layouts?: LayoutBundle[] };
  };
  return {
    active_layout_id: body.data?.active_layout_id ?? null,
    layouts: body.data?.layouts ?? [],
  };
}

export async function fetchWorkspaceSnapshot(slug: string): Promise<WorkspaceSnapshot> {
  const res = await fetch(`${LOCAL_API_BASE}/api/v1/deck/workspace/${encodeURIComponent(slug)}`);
  if (!res.ok) {
    throw new Error(`Workspace '${slug}' failed (${res.status})`);
  }
  return (await res.json()) as WorkspaceSnapshot;
}

export async function postWorkspaceAction(
  slug: string,
  action: string,
  payload: Record<string, unknown> = {}
): Promise<Record<string, unknown>> {
  const res = await fetch(
    `${LOCAL_API_BASE}/api/v1/deck/workspace/${encodeURIComponent(slug)}/action`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actor: "local_owner", action, payload }),
    }
  );
  if (!res.ok) {
    throw new Error(`Workspace action '${slug}.${action}' failed (${res.status})`);
  }
  return (await res.json()) as Record<string, unknown>;
}

export async function fetchSavedLayouts(): Promise<{
  active_layout_id: string | null;
  layouts: LayoutBundle[];
}> {
  const res = await fetch(`${LOCAL_API_BASE}/api/v1/deck/layouts`);
  if (!res.ok) {
    return { active_layout_id: null, layouts: [] };
  }
  const body = (await res.json()) as {
    data?: { active_layout_id?: string | null; layouts?: LayoutBundle[] };
  };
  return {
    active_layout_id: body.data?.active_layout_id ?? null,
    layouts: body.data?.layouts ?? [],
  };
}
