"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import type {
  AutoSurfacePayload,
  CenterpieceView,
  ChatEntry,
  DeckMode,
  DeckTelemetryFrame,
  LayoutBundle,
  PanelGeometry,
  WorkspaceSnapshot,
} from "../lib/deckTypes";
import { useDeckKeyboardNav } from "../lib/keyboardNav";
import {
  fetchSavedLayouts,
  fetchWorkspaceSnapshot,
  LocalDeckSocketClient,
  postDeckCommand,
  postWorkspaceAction,
} from "../lib/wsClient";
import { AgentMatrixPanel } from "./AgentMatrixPanel";
import { BottomStatusStrip } from "./BottomStatusStrip";
import { CommandDeckDock } from "./CommandDeckDock";
import { DualModeRail } from "./DualModeRail";
import { EarthGlobeCanvas } from "./EarthGlobeCanvas";
import { LayoutManagerDrawer } from "./LayoutManagerDrawer";
import { NeuralNetworkCanvas, type StimulusPulseSignal } from "./NeuralNetworkCanvas";
import { OrbitalTelemetryCards } from "./OrbitalTelemetryCards";
import { SecurityAirlockCard } from "./SecurityAirlockCard";
import { TopStatusCapsule } from "./TopStatusCapsule";
import { WorkspaceStageOverlay } from "./workspaces/WorkspaceStageOverlay";

async function invokeTauriSurface(reason: string): Promise<void> {
  const win = window as unknown as {
    __TAURI__?: {
      core?: { invoke?: (cmd: string, args?: Record<string, unknown>) => Promise<unknown> };
    };
  };
  if (win.__TAURI__?.core?.invoke) {
    try {
      await win.__TAURI__.core.invoke("surface_command_deck", { reason });
    } catch {
      // Standalone browser mode
    }
  }
}

export function CommandDeckChrome() {
  const [connected, setConnected] = useState(false);
  const [wsLatencyMs, setWsLatencyMs] = useState<number | null>(null);
  const [telemetry, setTelemetry] = useState<DeckTelemetryFrame | null>(null);
  const [localEnergy, setLocalEnergy] = useState(0.16);
  const [micReactive, setMicReactive] = useState(false);
  const [loadHistory, setLoadHistory] = useState<number[]>([]);
  const [localCenterpiece, setLocalCenterpiece] = useState<CenterpieceView>("neural_network");
  const [chatHistory, setChatHistory] = useState<ChatEntry[]>([]);
  const [traceLines, setTraceLines] = useState<string[]>([]);
  const [activeSlug, setActiveSlug] = useState<string>("command_deck");
  const [workspaceSnap, setWorkspaceSnap] = useState<WorkspaceSnapshot | null>(null);
  const [workspaceLoading, setWorkspaceLoading] = useState(false);
  const [layoutDrawerOpen, setLayoutDrawerOpen] = useState(false);
  const [savedLayouts, setSavedLayouts] = useState<LayoutBundle[]>([]);
  const [activeLayoutId, setActiveLayoutId] = useState<string | null>(null);
  const [pulseSignal, setPulseSignal] = useState<StimulusPulseSignal>({
    seq: 0,
    strength: 0.2,
    shockwave: false,
  });

  const clientRef = useRef<LocalDeckSocketClient | null>(null);
  const pulseSeqRef = useRef(0);
  const commandInputRef = useRef<HTMLInputElement | null>(null);

  const refreshLayouts = useCallback(async () => {
    const res = await fetchSavedLayouts();
    setActiveLayoutId(res.active_layout_id);
    setSavedLayouts(res.layouts);
  }, []);

  const fireStimulus = useCallback((strength: number, shockwave: boolean) => {
    pulseSeqRef.current += 1;
    setLocalEnergy((prev) => Math.min(1.0, Math.max(prev, strength)));
    setPulseSignal({ seq: pulseSeqRef.current, strength, shockwave });
  }, []);

  const loadWorkspace = useCallback(async (slug: string) => {
    setActiveSlug(slug);
    if (slug === "command_deck" || slug === "globe_3d") {
      setWorkspaceSnap(null);
      return;
    }
    setWorkspaceLoading(true);
    try {
      const snap = await fetchWorkspaceSnapshot(slug);
      setWorkspaceSnap(snap);
    } catch {
      setWorkspaceSnap(null);
    } finally {
      setWorkspaceLoading(false);
    }
  }, []);

  const handleWorkspaceAction = useCallback(
    async (action: string, payload: Record<string, unknown> = {}) => {
      fireStimulus(0.72, true);
      try {
        const res = await postWorkspaceAction(activeSlug, action, payload);
        await loadWorkspace(activeSlug);
        return res;
      } catch {
        return null;
      }
    },
    [activeSlug, fireStimulus, loadWorkspace]
  );

  useEffect(() => {
    const client = new LocalDeckSocketClient({
      onTelemetry: (frame) => {
        setTelemetry(frame);
        setLocalEnergy(frame.situational.stimulus_energy);
        setLocalCenterpiece(frame.visual_state.centerpiece);

        const loadVal =
          frame.host_vitals.cpu_load_pct ??
          frame.host_vitals.ram_used_pct ??
          frame.host_vitals.disk_used_pct;
        if (typeof loadVal === "number") {
          setLoadHistory((prev) => [...prev.slice(-19), loadVal]);
        }
      },
      onAutoSurface: (ev: AutoSurfacePayload) => {
        fireStimulus(Math.max(0.9, ev.stimulus_energy), true);
        setTraceLines((prev) => [...prev.slice(-19), `[surface] ${ev.reason} (${ev.trigger})`]);
        void invokeTauriSurface(ev.reason);
      },
      onBusEvent: (channel, payload) => {
        const evType = typeof payload.event_type === "string" ? payload.event_type : channel;
        setTraceLines((prev) => [...prev.slice(-19), `[${channel}] ${evType}`]);
        if (channel === "voice_events" || channel === "task_lifecycle") {
          fireStimulus(0.55, false);
        }
      },
      onCommandAck: (ack) => {
        if (ack.command_type === "submit_utterance" && typeof ack.message === "string") {
          setChatHistory((prev) => [
            ...prev.slice(-19),
            {
              id: `jarvis_${Date.now()}`,
              role: "jarvis",
              text: ack.message as string,
              timestamp: new Date().toISOString(),
            },
          ]);
        }
      },
      onLatencySample: (ms) => setWsLatencyMs(ms),
      onConnectionChange: (isUp) => setConnected(isUp),
    });
    clientRef.current = client;
    client.connect();

    return () => {
      client.disconnect();
    };
  }, [fireStimulus]);

  useDeckKeyboardNav({
    onF9Silence: () => {
      fireStimulus(0.12, false);
      void dispatchCommand("trigger_silence", { source: "global_f9" });
    },
    onFocusCommandBar: () => {
      commandInputRef.current?.focus();
    },
    onToggleDeckMode: () => {
      const next: DeckMode =
        telemetry?.visual_state.deck_mode === "command_deck" ? "focus_neural" : "command_deck";
      void dispatchCommand("set_deck_mode", { deck_mode: next });
    },
    onToggleCenterpiece: () => {
      switchCenterpiece(localCenterpiece === "earth_globe" ? "neural_network" : "earth_globe");
    },
    onToggleLayoutDrawer: () => {
      setLayoutDrawerOpen((prev) => {
        const next = !prev;
        if (next) void refreshLayouts();
        return next;
      });
    },
    onToggleHighContrast: () => {
      const nextContrast = !(telemetry?.visual_state.high_contrast ?? false);
      void dispatchCommand("set_theme", {
        accent_hex: telemetry?.visual_state.accent_hex ?? "#00D4FF",
        high_contrast: nextContrast,
      });
    },
    onEscapeClose: () => {
      if (layoutDrawerOpen) {
        setLayoutDrawerOpen(false);
      } else if (activeSlug !== "command_deck" && activeSlug !== "globe_3d") {
        void loadWorkspace("command_deck");
        void dispatchCommand("switch_workspace", { workspace_slug: "command_deck" });
      }
    },
  });

  async function dispatchCommand(commandType: string, payload: Record<string, unknown> = {}) {
    const sent = clientRef.current?.sendCommand(commandType, payload) ?? false;
    if (!sent) {
      try {
        await postDeckCommand(commandType, payload);
      } catch {
        // Offline retry handled by LocalDeckSocketClient
      }
    }
  }

  function submitUtterance(text: string) {
    fireStimulus(0.96, true);
    setChatHistory((prev) => [
      ...prev.slice(-19),
      { id: `user_${Date.now()}`, role: "user", text, timestamp: new Date().toISOString() },
    ]);
    void dispatchCommand("submit_utterance", { text, speak_response: false });
  }

  function switchCenterpiece(nextView: CenterpieceView) {
    setLocalCenterpiece(nextView);
    fireStimulus(0.65, true);
    void dispatchCommand("set_centerpiece", { centerpiece: nextView });
  }

  function handleQuickTool(toolId: string) {
    fireStimulus(0.55, true);
    if (toolId === "globe") {
      switchCenterpiece(localCenterpiece === "earth_globe" ? "neural_network" : "earth_globe");
      return;
    }
    const toolUtterances: Record<string, string> = {
      screenshot: "Take a screenshot",
      timer: "Set a 5 minute focus timer",
      notes: "List my saved ideas",
      calculator: "Open calculator",
      search: "Run a full diagnostics check",
    };
    if (toolUtterances[toolId]) {
      submitUtterance(toolUtterances[toolId]);
    }
  }

  function handleDecideApproval(approvalId: string, approve: boolean) {
    fireStimulus(approve ? 0.85 : 0.35, approve);
    void dispatchCommand("decide_approval", { approval_id: approvalId, approve });
  }

  const visual = telemetry?.visual_state;
  const sit = telemetry?.situational;
  const accentHex = visual?.accent_hex ?? "#00D4FF";
  const deckMode: DeckMode = visual?.deck_mode ?? "focus_neural";
  const activeCenterpiece: CenterpieceView = visual?.centerpiece ?? localCenterpiece;
  const pendingApprovals = telemetry?.pending_approvals ?? [];
  const firstApproval = pendingApprovals[0] ?? null;

  return (
    <main
      data-high-contrast={visual?.high_contrast ? "true" : "false"}
      onMouseEnter={() => {
        fireStimulus(0.45, false);
        void dispatchCommand("hover_reveal", { hovered: true });
        void invokeTauriSurface("pointer_hover");
      }}
      onMouseLeave={() => {
        void dispatchCommand("hover_reveal", { hovered: false, collapse_on_leave: false });
      }}
      className="relative h-screen w-screen overflow-hidden bg-black text-slate-100 font-mono select-none"
    >
      {/* Dual 3D Centerpiece */}
      {activeCenterpiece === "earth_globe" ? (
        <EarthGlobeCanvas
          accentHex={accentHex}
          stimulusEnergy={localEnergy}
          lockdownActive={telemetry?.lockdown_active ?? false}
          reducedMotion={visual?.reduced_motion ?? false}
        />
      ) : (
        <NeuralNetworkCanvas
          accentHex={accentHex}
          posture={sit?.posture ?? "relaxed_idle"}
          voiceState={telemetry?.voice_state ?? "idle_listening"}
          stimulusEnergy={localEnergy}
          activeAgentsCount={telemetry?.active_agents_count ?? 0}
          lockdownActive={telemetry?.lockdown_active ?? false}
          reducedMotion={visual?.reduced_motion ?? false}
          micReactive={micReactive}
          pulseSignal={pulseSignal}
        />
      )}

      {/* Subtle radial edge vignette */}
      <div
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(circle at 50% 50%, transparent 40%, rgba(0, 0, 0, 0.72) 100%)",
        }}
      />

      {activeCenterpiece === "earth_globe" && (
        <OrbitalTelemetryCards
          telemetry={telemetry}
          wsLatencyMs={wsLatencyMs}
          loadHistory={loadHistory}
          accentHex={accentHex}
          onRefreshFeeds={() => {
            fireStimulus(0.7, true);
            void dispatchCommand("poll_live_feeds", { force: true });
          }}
        />
      )}

      <TopStatusCapsule
        connected={connected}
        wsLatencyMs={wsLatencyMs}
        telemetry={telemetry}
        accentHex={accentHex}
        onSwitchDeckMode={(mode) => {
          fireStimulus(0.5, false);
          void dispatchCommand("set_deck_mode", { deck_mode: mode });
        }}
        onToggleAmbient={() => {
          setMicReactive((m) => !m);
          fireStimulus(0.6, true);
          void dispatchCommand("toggle_ambient_buffer");
        }}
        onToggleCamera={() => void dispatchCommand("toggle_camera")}
        onTriggerF9={() => {
          fireStimulus(0.12, false);
          void dispatchCommand("trigger_silence", { source: "global_f9" });
        }}
      />

      {/* Stage Switcher Pill (Neural Core <-> 3D Globe) */}
      <div
        className={`fixed left-1/2 z-20 flex -translate-x-1/2 items-center gap-1 rounded-full border border-cyan-400/20 bg-[#050A14]/80 p-1 text-[10px] tracking-widest uppercase backdrop-blur-xl transition-all ${
          deckMode === "command_deck" ? "bottom-56" : "bottom-16"
        }`}
      >
        <button
          type="button"
          onClick={() => switchCenterpiece("neural_network")}
          className="rounded-full px-3 py-1 transition"
          style={{
            backgroundColor:
              activeCenterpiece === "neural_network" ? `${accentHex}26` : "transparent",
            color: activeCenterpiece === "neural_network" ? accentHex : "#94A3B8",
          }}
        >
          Neural Core
        </button>
        <button
          type="button"
          onClick={() => switchCenterpiece("earth_globe")}
          className="rounded-full px-3 py-1 transition"
          style={{
            backgroundColor:
              activeCenterpiece === "earth_globe" ? `${accentHex}26` : "transparent",
            color: activeCenterpiece === "earth_globe" ? accentHex : "#94A3B8",
          }}
        >
          3D Globe
        </button>
      </div>

      <DualModeRail
        deckMode={deckMode}
        activeWorkspaceSlug={visual?.active_workspace_slug ?? "command_deck"}
        accentHex={accentHex}
        manualLayoutLocked={visual?.manual_layout_locked ?? false}
        onSelectWorkspace={(slug) => {
          if (slug === "globe_3d") setLocalCenterpiece("earth_globe");
          void loadWorkspace(slug);
          fireStimulus(0.55, true);
          void dispatchCommand("switch_workspace", { workspace_slug: slug });
        }}
        onHoverRevealChange={(hovered) => {
          if (hovered) fireStimulus(0.38, false);
          void dispatchCommand("hover_reveal", { hovered });
        }}
      />

      <WorkspaceStageOverlay
        slug={activeSlug}
        snapshot={workspaceSnap}
        loading={workspaceLoading}
        telemetry={telemetry}
        accentHex={accentHex}
        chatHistory={chatHistory}
        onCloseToStage={() => {
          void loadWorkspace("command_deck");
          void dispatchCommand("switch_workspace", { workspace_slug: "command_deck" });
        }}
        onSubmitCommand={submitUtterance}
        onAction={handleWorkspaceAction}
        onDecideApproval={handleDecideApproval}
      />

      <AgentMatrixPanel
        agents={telemetry?.agents_matrix ?? []}
        activeCount={telemetry?.active_agents_count ?? 0}
        totalCount={telemetry?.registered_agents_count || 25}
        recentActivity={telemetry?.recent_activity ?? []}
        accentHex={accentHex}
        deckMode={deckMode}
      />

      {/* Full Command Deck 5-Panel Dock OR Floating Focus-Mode Security Airlock */}
      {deckMode === "command_deck" ? (
        <CommandDeckDock
          telemetry={telemetry}
          accentHex={accentHex}
          chatHistory={chatHistory}
          traceLines={traceLines}
          onSubmitCommand={submitUtterance}
          onQuickTool={handleQuickTool}
          onDecideApproval={handleDecideApproval}
        />
      ) : (
        firstApproval && (
          <div className="fixed bottom-28 left-1/2 z-30 -translate-x-1/2">
            <SecurityAirlockCard
              approval={firstApproval}
              pendingCount={pendingApprovals.length}
              lockdownActive={telemetry?.lockdown_active ?? false}
              variant="modal"
              onDecide={handleDecideApproval}
            />
          </div>
        )
      )}

      <LayoutManagerDrawer
        open={layoutDrawerOpen}
        accentHex={accentHex}
        snapToGrid={visual?.snap_to_grid ?? true}
        manualLayoutLocked={visual?.manual_layout_locked ?? false}
        activeLayoutId={visual?.active_layout_id ?? activeLayoutId}
        layouts={savedLayouts}
        panels={(visual?.panels as PanelGeometry[]) ?? []}
        onClose={() => setLayoutDrawerOpen(false)}
        onSaveLayout={(name) => {
          void dispatchCommand("save_layout", { name }).then(() => refreshLayouts());
        }}
        onLoadLayout={(layoutId) => {
          void dispatchCommand("load_layout", { layout_id: layoutId }).then(() => refreshLayouts());
        }}
        onDeleteLayout={(layoutId) => {
          void dispatchCommand("delete_layout", { layout_id: layoutId }).then(() => refreshLayouts());
        }}
        onToggleLock={() => void dispatchCommand("toggle_layout_lock")}
        onToggleSnapToGrid={() => void dispatchCommand("toggle_snap_to_grid")}
        onUpdatePanel={(panelId, patch) => {
          void dispatchCommand("update_panel_layout", { panel_id: panelId, ...patch });
        }}
        onResetPanels={() => void dispatchCommand("reset_panel_layout")}
      />

      <BottomStatusStrip
        telemetry={telemetry}
        accentHex={accentHex}
        wsLatencyMs={wsLatencyMs}
        inputRef={commandInputRef}
        onOpenLayouts={() => {
          setLayoutDrawerOpen(true);
          void refreshLayouts();
        }}
        onSubmitCommand={submitUtterance}
        onKeystrokeStimulus={() => fireStimulus(0.28, false)}
        onToggleLock={() => void dispatchCommand("toggle_layout_lock")}
        onTriggerSilence={() => {
          fireStimulus(0.12, false);
          void dispatchCommand("trigger_silence", { source: "global_f9" });
        }}
      />
    </main>
  );
}
