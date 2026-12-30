"use client";

import React, { useEffect, useRef, useState } from "react";
import type { DeckTelemetryFrame, PendingApprovalItem } from "../lib/deckTypes";
import {
  fetchPendingApprovals,
  LocalDeckSocketClient,
  postDeckCommand,
} from "../lib/wsClient";
import { NeuralOrbCanvas } from "./NeuralOrbCanvas";

const QUICK_WORKSPACES = [
  { id: "home", label: "Home Deck" },
  { id: "engineering", label: "Engineering" },
  { id: "research", label: "Research" },
  { id: "coding", label: "Coding" },
  { id: "finance", label: "Markets" },
  { id: "sports", label: "Sports" },
  { id: "security", label: "Security" },
  { id: "diagnostics", label: "Diagnostics" },
];

const QUICK_ENVIRONMENTS = [
  { id: "home_arrival", label: "Home" },
  { id: "engineering_workshop", label: "Workshop" },
  { id: "night", label: "Night" },
];

export function CommandDeckShell() {
  const [connected, setConnected] = useState(false);
  const [telemetry, setTelemetry] = useState<DeckTelemetryFrame | null>(null);
  const [approvals, setApprovals] = useState<PendingApprovalItem[]>([]);
  const [commandInput, setCommandInput] = useState("");
  const [lastAck, setLastAck] = useState<string>("Awaiting local core telemetry (127.0.0.1:8000)...");
  const clientRef = useRef<LocalDeckSocketClient | null>(null);

  useEffect(() => {
    const client = new LocalDeckSocketClient({
      onTelemetry: (frame) => {
        setTelemetry(frame);
        if (frame.pending_approvals_count > 0) {
          void fetchPendingApprovals().then(setApprovals);
        } else {
          setApprovals([]);
        }
      },
      onCommandAck: (ack) => {
        if (typeof ack.message === "string") {
          setLastAck(ack.message);
        }
      },
      onConnectionChange: (isUp) => {
        setConnected(isUp);
        if (isUp) {
          setLastAck("Connected to local J.A.R.V.I.S. Core (127.0.0.1:8000).");
        } else {
          setLastAck("Disconnected from local Core — retrying automatically...");
        }
      },
    });
    clientRef.current = client;
    client.connect();

    // Local browser F9 shortcut parity (native OS global F9 lives in Tauri companion)
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "F9") {
        ev.preventDefault();
        void dispatchCommand("trigger_silence", { source: "global_f9" });
      }
    };
    window.addEventListener("keydown", onKeyDown);

    return () => {
      window.removeEventListener("keydown", onKeyDown);
      client.disconnect();
    };
  }, []);

  async function dispatchCommand(commandType: string, payload: Record<string, unknown> = {}) {
    const sentOverWs = clientRef.current?.sendCommand(commandType, payload) ?? false;
    if (!sentOverWs) {
      try {
        const res = await postDeckCommand(commandType, payload);
        if (typeof res.message === "string") {
          setLastAck(res.message);
        }
      } catch (err) {
        setLastAck(err instanceof Error ? err.message : "Local Core unreachable.");
      }
    }
  }

  async function onSubmitCommand(ev: React.FormEvent) {
    ev.preventDefault();
    const trimmed = commandInput.trim();
    if (!trimmed) return;
    setCommandInput("");
    await dispatchCommand("submit_utterance", { text: trimmed, speak_response: false });
  }

  const visual = telemetry?.visual_state;
  const accentHex = visual?.accent_hex ?? "#00D4FF";
  const lockdown = telemetry?.lockdown_active ?? false;
  const vitals = telemetry?.host_vitals ?? {};

  return (
    <main className="relative h-screen w-screen overflow-hidden bg-black text-slate-100 font-mono select-none">
      {/* 3D Procedural Geometric Neural Core */}
      <NeuralOrbCanvas
        accentHex={accentHex}
        voiceState={telemetry?.voice_state ?? "idle_listening"}
        lockdownActive={lockdown}
        reducedMotion={visual?.reduced_motion ?? false}
      />

      {/* Top HUD Telemetry Bar */}
      <header className="relative z-10 flex items-center justify-between border-b border-white/10 bg-black/75 px-5 py-3 backdrop-blur-md">
        <div className="flex items-center gap-4">
          <span
            className="h-2.5 w-2.5 rounded-full"
            style={{ backgroundColor: lockdown ? "#FF3B5C" : connected ? accentHex : "#64748B" }}
          />
          <span className="text-sm tracking-[0.24em] uppercase text-white">
            J.A.R.V.I.S. // COMMAND DECK
          </span>
          <span className="rounded border border-white/15 px-2 py-0.5 text-[11px] uppercase text-slate-300">
            {telemetry?.conversation_mode ?? "companion_talk_first"}
          </span>
          {lockdown && (
            <span className="rounded border border-rose-500/60 bg-rose-950/60 px-2 py-0.5 text-[11px] uppercase text-rose-300">
              LOCKDOWN ACTIVE
            </span>
          )}
        </div>

        <div className="flex items-center gap-5 text-xs text-slate-300">
          <span>CORES: {vitals.logical_cores ?? "--"}</span>
          <span>DISK: {vitals.disk_used_pct != null ? `${vitals.disk_used_pct}%` : "--"}</span>
          <span>AGENTS: {telemetry?.registered_agents_count ?? 0}/25</span>
          <span>TASKS: {telemetry?.active_tasks_count ?? 0}</span>
          <button
            type="button"
            onClick={() => void dispatchCommand("toggle_layout_lock")}
            className="rounded border border-white/20 px-2.5 py-1 text-[11px] uppercase hover:border-white/50"
          >
            {visual?.manual_layout_locked ? "Layout Locked" : "Layout Unlocked"}
          </button>
          <button
            type="button"
            onClick={() => void dispatchCommand("trigger_silence", { source: "global_f9" })}
            className="rounded border border-rose-400/50 bg-rose-950/40 px-3 py-1 text-[11px] uppercase text-rose-200 hover:bg-rose-900/60"
          >
            Silence [F9]
          </button>
        </div>
      </header>

      {/* Left Workspace & Environment Rail */}
      <aside className="relative z-10 mt-6 ml-5 flex w-56 flex-col gap-4 rounded-xl border border-white/10 bg-black/70 p-4 backdrop-blur-md">
        <div>
          <p className="mb-2 text-[10px] tracking-[0.2em] uppercase text-slate-400">Workspaces</p>
          <div className="flex flex-col gap-1.5">
            {QUICK_WORKSPACES.map((ws) => {
              const active = visual?.active_workspace === ws.id;
              return (
                <button
                  key={ws.id}
                  type="button"
                  onClick={() => void dispatchCommand("switch_workspace", { workspace: ws.id })}
                  className="rounded px-2.5 py-1.5 text-left text-xs transition"
                  style={{
                    border: active ? `1px solid ${accentHex}` : "1px solid rgba(255,255,255,0.08)",
                    color: active ? accentHex : "#CBD5E1",
                    backgroundColor: active ? "rgba(0, 212, 255, 0.08)" : "transparent",
                  }}
                >
                  {ws.label}
                </button>
              );
            })}
          </div>
        </div>

        <div className="border-t border-white/10 pt-3">
          <p className="mb-2 text-[10px] tracking-[0.2em] uppercase text-slate-400">Environment</p>
          <div className="flex gap-1.5">
            {QUICK_ENVIRONMENTS.map((env) => {
              const active = visual?.environment === env.id;
              return (
                <button
                  key={env.id}
                  type="button"
                  onClick={() => void dispatchCommand("switch_environment", { environment: env.id })}
                  className="flex-1 rounded px-2 py-1 text-[11px]"
                  style={{
                    border: active ? `1px solid ${accentHex}` : "1px solid rgba(255,255,255,0.12)",
                    color: active ? accentHex : "#94A3B8",
                  }}
                >
                  {env.label}
                </button>
              );
            })}
          </div>
        </div>
      </aside>

      {/* Right Honest Live Intelligence & Approval Drawer */}
      <aside className="fixed top-20 right-5 z-10 flex w-80 flex-col gap-3">
        <section className="rounded-xl border border-white/10 bg-black/75 p-4 backdrop-blur-md">
          <p className="mb-2 text-[10px] tracking-[0.2em] uppercase text-slate-400">
            Live Intelligence Feeds
          </p>
          <div className="flex flex-col gap-2">
            {(telemetry?.feed_widgets ?? []).map((w) => (
              <div
                key={w.widget_id}
                className="rounded-lg border border-white/10 bg-white/[0.02] p-2.5"
              >
                <div className="flex items-center justify-between text-xs">
                  <span className="text-slate-100">{w.label}</span>
                  <span className="rounded border border-white/15 px-1.5 py-0.5 text-[10px] uppercase text-slate-400">
                    {w.freshness}
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-slate-400">{w.summary}</p>
              </div>
            ))}
          </div>
        </section>

        {approvals.length > 0 && (
          <section className="rounded-xl border border-amber-400/40 bg-black/85 p-4 backdrop-blur-md">
            <p className="mb-2 text-[10px] tracking-[0.2em] uppercase text-amber-300">
              Pending Owner Approvals ({approvals.length})
            </p>
            <div className="flex flex-col gap-2">
              {approvals.map((apv) => (
                <div key={apv.approval_id} className="rounded border border-white/10 p-2.5 text-xs">
                  <p className="text-white">{apv.summary}</p>
                  <p className="mt-0.5 text-[10px] uppercase text-amber-300">{apv.category}</p>
                  <div className="mt-2 flex gap-2">
                    <button
                      type="button"
                      onClick={() =>
                        void dispatchCommand("decide_approval", {
                          approval_id: apv.approval_id,
                          approve: true,
                        })
                      }
                      className="flex-1 rounded border border-emerald-400/50 bg-emerald-950/40 py-1 text-[11px] text-emerald-200"
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        void dispatchCommand("decide_approval", {
                          approval_id: apv.approval_id,
                          approve: false,
                        })
                      }
                      className="flex-1 rounded border border-rose-400/50 bg-rose-950/40 py-1 text-[11px] text-rose-200"
                    >
                      Deny
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}
      </aside>

      {/* Bottom Command Bar */}
      <footer className="fixed right-5 bottom-5 left-5 z-10 mx-auto max-w-3xl rounded-xl border border-white/15 bg-black/80 p-3 backdrop-blur-md">
        <p className="mb-2 truncate text-[11px] text-slate-400">{lastAck}</p>
        <form onSubmit={onSubmitCommand} className="flex gap-2">
          <input
            type="text"
            value={commandInput}
            onChange={(e) => setCommandInput(e.target.value)}
            placeholder="Speak a wake word or type a command (e.g., Run a full diagnostics check)..."
            className="flex-1 rounded-lg border border-white/15 bg-black px-3 py-2 text-xs text-white placeholder-slate-500 focus:border-cyan-400 focus:outline-none"
          />
          <button
            type="submit"
            className="rounded-lg border px-4 py-2 text-xs uppercase tracking-wider"
            style={{ borderColor: accentHex, color: accentHex }}
          >
            Execute
          </button>
        </form>
      </footer>
    </main>
  );
}
