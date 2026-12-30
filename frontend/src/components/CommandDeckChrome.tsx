"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import type {
  AutoSurfacePayload,
  CenterpieceView,
  DeckMode,
  DeckTelemetryFrame,
} from "../lib/deckTypes";
import { LocalDeckSocketClient, postDeckCommand } from "../lib/wsClient";
import { BottomStatusStrip } from "./BottomStatusStrip";
import { DualModeRail } from "./DualModeRail";
import { EarthGlobeCanvas } from "./EarthGlobeCanvas";
import { NeuralNetworkCanvas, type StimulusPulseSignal } from "./NeuralNetworkCanvas";
import { OrbitalTelemetryCards } from "./OrbitalTelemetryCards";
import { TopStatusCapsule } from "./TopStatusCapsule";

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
      // Running in standalone browser rather than Tauri desktop shell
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
  const [pulseSignal, setPulseSignal] = useState<StimulusPulseSignal>({
    seq: 0,
    strength: 0.2,
    shockwave: false,
  });

  const clientRef = useRef<LocalDeckSocketClient | null>(null);
  const pulseSeqRef = useRef(0);

  const fireStimulus = useCallback((strength: number, shockwave: boolean) => {
    pulseSeqRef.current += 1;
    setLocalEnergy((prev) => Math.min(1.0, Math.max(prev, strength)));
    setPulseSignal({ seq: pulseSeqRef.current, strength, shockwave });
  }, []);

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
        void invokeTauriSurface(ev.reason);
      },
      onBusEvent: (channel) => {
        if (channel === "voice_events" || channel === "task_lifecycle") {
          fireStimulus(0.55, false);
        }
      },
      onLatencySample: (ms) => setWsLatencyMs(ms),
      onConnectionChange: (isUp) => setConnected(isUp),
    });
    clientRef.current = client;
    client.connect();

    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "F9") {
        ev.preventDefault();
        fireStimulus(0.12, false);
        void dispatchCommand("trigger_silence", { source: "global_f9" });
      } else if (ev.key === "Tab" && ev.altKey) {
        ev.preventDefault();
        const next: DeckMode =
          telemetry?.visual_state.deck_mode === "command_deck"
            ? "focus_neural"
            : "command_deck";
        void dispatchCommand("set_deck_mode", { deck_mode: next });
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      client.disconnect();
    };
  }, [fireStimulus, telemetry?.visual_state.deck_mode]);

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

  function switchCenterpiece(nextView: CenterpieceView) {
    setLocalCenterpiece(nextView);
    fireStimulus(0.65, true);
    void dispatchCommand("set_centerpiece", { centerpiece: nextView });
  }

  const visual = telemetry?.visual_state;
  const sit = telemetry?.situational;
  const accentHex = visual?.accent_hex ?? "#00D4FF";
  const deckMode: DeckMode = visual?.deck_mode ?? "focus_neural";
  const activeCenterpiece: CenterpieceView = visual?.centerpiece ?? localCenterpiece;
  const topAgents = (telemetry?.agents_matrix ?? []).slice(0, 5);
  const recent = (telemetry?.recent_activity ?? []).slice(0, 4);

  return (
    <main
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
      {/* Dual 3D Centerpiece: Living Vibrating Neural Network (6.2) <-> Holographic Earth Globe (6.3) */}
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

      {/* Floating Orbital Telemetry Cards (shown in 3D Globe view) */}
      {activeCenterpiece === "earth_globe" && (
        <OrbitalTelemetryCards
          telemetry={telemetry}
          wsLatencyMs={wsLatencyMs}
          loadHistory={loadHistory}
          accentHex={accentHex}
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

      {/* Floating Stage Switcher Pill (Neural Core <-> 3D Globe) */}
      <div className="fixed bottom-16 left-1/2 z-20 flex -translate-x-1/2 items-center gap-1 rounded-full border border-cyan-400/20 bg-[#050A14]/80 p-1 text-[10px] tracking-widest uppercase backdrop-blur-xl">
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
          if (slug === "globe_3d") {
            setLocalCenterpiece("earth_globe");
          }
          fireStimulus(0.55, true);
          void dispatchCommand("switch_workspace", { workspace_slug: slug });
        }}
        onHoverRevealChange={(hovered) => {
          if (hovered) fireStimulus(0.38, false);
          void dispatchCommand("hover_reveal", { hovered });
        }}
      />

      {/* Right Glass Column: Agent Matrix (25) + Recent Activity */}
      <aside className="fixed top-20 right-4 z-20 hidden w-72 flex-col gap-3 xl:flex">
        <section className="rounded-2xl border border-cyan-400/20 bg-[#050A14]/80 p-3.5 backdrop-blur-xl">
          <div className="mb-2.5 flex items-center justify-between text-[10px] tracking-[0.2em]">
            <span className="font-semibold text-slate-200">AGENT MATRIX</span>
            <span style={{ color: accentHex }}>
              {telemetry?.active_agents_count ?? 0}/{telemetry?.registered_agents_count || 25} ACTIVE
            </span>
          </div>
          <div className="flex flex-col gap-1.5">
            {topAgents.map((agent) => (
              <div
                key={agent.agent_id}
                className="flex items-center justify-between rounded-lg border border-white/5 bg-black/50 px-2.5 py-1.5 text-[11px]"
              >
                <span className="truncate text-slate-200">
                  {String(agent.index).padStart(2, "0")} {agent.display_name}
                </span>
                <span
                  className="text-[10px] uppercase tracking-wider"
                  style={{
                    color:
                      agent.status === "EXECUTING"
                        ? accentHex
                        : agent.status === "LISTENING"
                          ? "#FBBF24"
                          : "#64748B",
                  }}
                >
                  {agent.status}
                </span>
              </div>
            ))}
          </div>
        </section>

        <section className="rounded-2xl border border-cyan-400/20 bg-[#050A14]/80 p-3.5 backdrop-blur-xl">
          <p className="mb-2 text-[10px] font-semibold tracking-[0.2em] text-slate-200">
            RECENT ACTIVITY
          </p>
          <div className="flex flex-col gap-1.5 text-[11px] text-slate-300">
            {recent.length === 0 ? (
              <p className="text-slate-500">No recent audit activity yet.</p>
            ) : (
              recent.map((item) => (
                <div
                  key={item.activity_id}
                  className="truncate rounded border-l-2 border-cyan-400/60 bg-black/45 px-2.5 py-1"
                >
                  {item.title}
                </div>
              ))
            )}
          </div>
        </section>
      </aside>

      <BottomStatusStrip
        telemetry={telemetry}
        accentHex={accentHex}
        wsLatencyMs={wsLatencyMs}
        onSubmitCommand={(text) => {
          fireStimulus(0.96, true);
          void dispatchCommand("submit_utterance", { text, speak_response: false });
        }}
        onKeystrokeStimulus={() => {
          fireStimulus(0.28, false);
        }}
        onToggleLock={() => void dispatchCommand("toggle_layout_lock")}
        onTriggerSilence={() => {
          fireStimulus(0.12, false);
          void dispatchCommand("trigger_silence", { source: "global_f9" });
        }}
      />
    </main>
  );
}
