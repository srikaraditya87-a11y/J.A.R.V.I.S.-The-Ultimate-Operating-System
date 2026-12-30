"use client";

import React, { useEffect, useRef, useState } from "react";
import type { AutoSurfacePayload, DeckMode, DeckTelemetryFrame } from "../lib/deckTypes";
import { LocalDeckSocketClient, postDeckCommand } from "../lib/wsClient";
import { BottomStatusStrip } from "./BottomStatusStrip";
import { DualModeRail } from "./DualModeRail";
import { TopStatusCapsule } from "./TopStatusCapsule";

async function invokeTauriSurface(reason: string): Promise<void> {
  const win = window as unknown as {
    __TAURI__?: { core?: { invoke?: (cmd: string, args?: Record<string, unknown>) => Promise<unknown> } };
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
  const [localEnergy, setLocalEnergy] = useState(0.15);
  const clientRef = useRef<LocalDeckSocketClient | null>(null);

  useEffect(() => {
    const client = new LocalDeckSocketClient({
      onTelemetry: (frame) => {
        setTelemetry(frame);
        setLocalEnergy(frame.situational.stimulus_energy);
      },
      onAutoSurface: (ev: AutoSurfacePayload) => {
        setLocalEnergy(ev.stimulus_energy);
        void invokeTauriSurface(ev.reason);
      },
      onLatencySample: (ms) => setWsLatencyMs(ms),
      onConnectionChange: (isUp) => setConnected(isUp),
    });
    clientRef.current = client;
    client.connect();

    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "F9") {
        ev.preventDefault();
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
  }, [telemetry?.visual_state.deck_mode]);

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

  const visual = telemetry?.visual_state;
  const accentHex = visual?.accent_hex ?? "#00D4FF";
  const deckMode: DeckMode = visual?.deck_mode ?? "focus_neural";
  const topAgents = (telemetry?.agents_matrix ?? []).slice(0, 5);
  const recent = (telemetry?.recent_activity ?? []).slice(0, 4);

  return (
    <main
      onMouseEnter={() => {
        setLocalEnergy((e) => Math.max(e, 0.42));
        void dispatchCommand("hover_reveal", { hovered: true });
        void invokeTauriSurface("pointer_hover");
      }}
      onMouseLeave={() => {
        void dispatchCommand("hover_reveal", { hovered: false, collapse_on_leave: false });
      }}
      className="relative h-screen w-screen overflow-hidden bg-black text-slate-100 font-mono select-none"
    >
      {/* Pure-black radial atmospheric backdrop + Drop 6.2 Vibrating 3D Neural Stage mount */}
      <div
        className="pointer-events-none absolute inset-0 transition-opacity duration-300"
        style={{
          background: `radial-gradient(circle at 50% 48%, ${accentHex}${Math.round(
            18 + localEnergy * 30
          )
            .toString(16)
            .padStart(2, "0")} 0%, #020612 42%, #000000 78%)`,
        }}
      />

      {/* Center Stage Anchor (replaced by Vibrating 3D Neural Network in Drop 6.2 & Globe in Drop 6.3) */}
      <section className="relative z-10 flex h-full w-full items-center justify-center">
        <div
          className="flex h-64 w-64 flex-col items-center justify-center rounded-full border text-center transition-transform duration-150"
          style={{
            borderColor: `${accentHex}55`,
            boxShadow: `0 0 ${Math.round(28 + localEnergy * 55)}px ${accentHex}33`,
            transform: `scale(${1 + localEnergy * 0.06})`,
          }}
        >
          <span className="text-[10px] tracking-[0.26em] uppercase" style={{ color: accentHex }}>
            {visual?.centerpiece === "earth_globe" ? "3D EARTH GLOBE STAGE" : "NEURAL RESONANCE CORE"}
          </span>
          <span className="mt-2 text-xs text-slate-400">
            Stimulus: {Math.round(localEnergy * 100)}%
          </span>
        </div>
      </section>

      <TopStatusCapsule
        connected={connected}
        wsLatencyMs={wsLatencyMs}
        telemetry={telemetry}
        accentHex={accentHex}
        onSwitchDeckMode={(mode) => void dispatchCommand("set_deck_mode", { deck_mode: mode })}
        onToggleAmbient={() => void dispatchCommand("toggle_ambient_buffer")}
        onToggleCamera={() => void dispatchCommand("toggle_camera")}
        onTriggerF9={() => void dispatchCommand("trigger_silence", { source: "global_f9" })}
      />

      <DualModeRail
        deckMode={deckMode}
        activeWorkspaceSlug={visual?.active_workspace_slug ?? "command_deck"}
        accentHex={accentHex}
        manualLayoutLocked={visual?.manual_layout_locked ?? false}
        onSelectWorkspace={(slug) =>
          void dispatchCommand("switch_workspace", { workspace_slug: slug })
        }
        onHoverRevealChange={(hovered) =>
          void dispatchCommand("hover_reveal", { hovered })
        }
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
          setLocalEnergy(0.95);
          void dispatchCommand("submit_utterance", { text, speak_response: false });
        }}
        onKeystrokeStimulus={() => {
          setLocalEnergy((e) => Math.min(0.85, Math.max(e, 0.35) + 0.06));
        }}
        onToggleLock={() => void dispatchCommand("toggle_layout_lock")}
        onTriggerSilence={() => void dispatchCommand("trigger_silence", { source: "global_f9" })}
      />
    </main>
  );
}
