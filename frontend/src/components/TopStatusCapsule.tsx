"use client";

import React from "react";
import type { DeckMode, DeckTelemetryFrame } from "../lib/deckTypes";

interface TopStatusCapsuleProps {
  connected: boolean;
  wsLatencyMs: number | null;
  telemetry: DeckTelemetryFrame | null;
  accentHex: string;
  onSwitchDeckMode: (mode: DeckMode) => void;
  onToggleAmbient: () => void;
  onToggleCamera: () => void;
  onTriggerF9: () => void;
}

function formatUptime(sec: number): string {
  const hrs = Math.floor(sec / 3600);
  const mins = Math.floor((sec % 3600) / 60);
  return hrs > 0 ? `${hrs}h ${mins}m` : `${mins}m`;
}

export function TopStatusCapsule({
  connected,
  wsLatencyMs,
  telemetry,
  accentHex,
  onSwitchDeckMode,
  onToggleAmbient,
  onToggleCamera,
  onTriggerF9,
}: TopStatusCapsuleProps) {
  const visual = telemetry?.visual_state;
  const sit = telemetry?.situational;
  const lockdown = telemetry?.lockdown_active ?? false;
  const activeAgents = telemetry?.active_agents_count ?? 0;
  const totalAgents = telemetry?.registered_agents_count || 25;
  const energy = sit?.stimulus_energy ?? 0.12;
  const barHeights = [0.35, 0.7, 1.0, 0.65, 0.9, 0.45, 0.8, 0.4];

  return (
    <header className="pointer-events-none fixed inset-x-0 top-0 z-30 flex flex-col items-center px-5 pt-3">
      <div className="pointer-events-auto flex w-full items-center justify-between gap-4">
        {/* Left Identity + Quick View Tabs */}
        <div className="flex items-center gap-3">
          <div
            className="flex h-9 w-9 items-center justify-center rounded-full border bg-black/80"
            style={{
              borderColor: lockdown ? "#FF3B5C" : accentHex,
              boxShadow: `0 0 14px ${lockdown ? "#FF3B5C55" : `${accentHex}55`}`,
            }}
          >
            <span
              className="h-3.5 w-3.5 rounded-full border-2"
              style={{ borderColor: lockdown ? "#FF3B5C" : accentHex }}
            />
          </div>
          <div className="leading-tight">
            <p className="text-sm font-semibold tracking-[0.22em] text-white">J.A.R.V.I.S.</p>
            <p className="text-[10px] tracking-[0.18em] text-slate-400">v5.4 LOCAL</p>
          </div>

          <div className="ml-3 hidden items-center gap-1.5 rounded-full border border-white/10 bg-[#050A14]/80 p-1 backdrop-blur-md md:flex">
            <button
              type="button"
              onClick={() => onSwitchDeckMode("command_deck")}
              className="rounded-full px-3 py-1 text-[11px] transition"
              style={{
                backgroundColor:
                  visual?.deck_mode === "command_deck" ? `${accentHex}22` : "transparent",
                color: visual?.deck_mode === "command_deck" ? accentHex : "#94A3B8",
              }}
            >
              Command Deck
            </button>
            <button
              type="button"
              onClick={() => onSwitchDeckMode("focus_neural")}
              className="rounded-full px-3 py-1 text-[11px] transition"
              style={{
                backgroundColor:
                  visual?.deck_mode !== "command_deck" ? `${accentHex}22` : "transparent",
                color: visual?.deck_mode !== "command_deck" ? accentHex : "#94A3B8",
              }}
            >
              Neural Focus
            </button>
          </div>
        </div>

        {/* Central Glass Telemetry Capsule */}
        <div className="flex items-center gap-3 rounded-full border border-cyan-400/30 bg-[#050A14]/85 px-4 py-1.5 text-xs shadow-[0_0_24px_rgba(0,212,255,0.14)] backdrop-blur-xl">
          <span className="flex items-center gap-1.5 font-medium uppercase tracking-wider text-emerald-300">
            <span className="h-2 w-2 rounded-full bg-emerald-400 shadow-[0_0_8px_#34D399]" />
            {telemetry?.conversation_mode === "quiet" ? "QUIET" : "COMPANION"}
          </span>

          <span className="text-white/15">|</span>

          <span className="text-slate-200">
            <strong style={{ color: accentHex }}>{activeAgents}</strong>/{totalAgents} Agents
          </span>

          <span className="text-white/15">|</span>

          <button
            type="button"
            onClick={onToggleAmbient}
            className="rounded px-1.5 py-0.5 text-[11px] transition hover:bg-white/5"
            style={{ color: sit?.ambient_buffer_enabled ? accentHex : "#64748B" }}
            title="Volatile RAM-only pre-wake situational buffer"
          >
            AMBIENT {sit?.ambient_buffer_enabled ? `${sit.ambient_window_seconds}s` : "OFF"}
          </button>

          <span className="text-white/15">|</span>

          <button
            type="button"
            onClick={onToggleCamera}
            className="rounded px-1.5 py-0.5 text-[11px] transition hover:bg-white/5"
            style={{ color: sit?.camera_enabled ? "#34D399" : "#94A3B8" }}
          >
            CAMERA {sit?.camera_enabled ? "ON" : "OFF"}
          </button>

          <span className="text-white/15">|</span>

          {/* Reactive Micro-Waveform */}
          <div className="flex h-4 items-center gap-0.5" aria-hidden="true">
            {barHeights.map((h, idx) => (
              <span
                key={idx}
                className="w-0.5 rounded-full transition-all duration-150"
                style={{
                  height: `${Math.max(20, Math.round(h * (35 + energy * 65)))}%`,
                  backgroundColor: lockdown ? "#FF3B5C" : accentHex,
                }}
              />
            ))}
          </div>

          <span className="text-white/15">|</span>

          <button
            type="button"
            onClick={onTriggerF9}
            className="flex items-center gap-1 rounded-full border border-amber-400/40 bg-amber-500/10 px-2.5 py-0.5 text-[11px] font-medium tracking-wider text-amber-300 transition hover:bg-amber-500/20"
          >
            F9 READY
          </button>
        </div>

        {/* Right Local Status & Clock */}
        <div className="hidden items-center gap-3 text-right text-xs text-slate-300 lg:flex">
          <div className="rounded-lg border border-white/10 bg-[#050A14]/75 px-3 py-1 backdrop-blur-md">
            <span className="uppercase tracking-wider text-cyan-300">
              {sit?.posture.replaceAll("_", " ") ?? "RELAXED IDLE"}
            </span>
          </div>
          <span
            className="h-2 w-2 rounded-full"
            style={{ backgroundColor: connected ? "#34D399" : "#F59E0B" }}
            title={connected ? "Connected to 127.0.0.1:8000" : "Reconnecting..."}
          />
        </div>
      </div>

      {/* Health / WS Latency Sub-Pill */}
      <div className="pointer-events-auto mt-1.5 flex items-center gap-3 rounded-full border border-white/10 bg-black/70 px-3.5 py-0.5 text-[10px] tracking-wider text-slate-400 backdrop-blur-md">
        <span className={connected ? "text-emerald-300" : "text-amber-300"}>
          {connected ? `System ${telemetry?.kernel_status ?? "Healthy"}` : "Reconnecting Core"}
        </span>
        <span>|</span>
        <span>WS: {wsLatencyMs != null ? `${wsLatencyMs}ms` : "--"}</span>
        <span>|</span>
        <span>Uptime: {formatUptime(telemetry?.uptime_seconds ?? 0)}</span>
      </div>

      {/* Floating Proactive Spoken-Status Banner */}
      <div className="pointer-events-auto mt-3 flex max-w-xl items-center gap-3 rounded-full border border-cyan-400/25 bg-[#050A14]/80 px-5 py-2 text-xs text-slate-100 shadow-[0_0_24px_rgba(0,212,255,0.12)] backdrop-blur-xl">
        <span
          className="h-2 w-2 shrink-0 rounded-full"
          style={{ backgroundColor: lockdown ? "#FF3B5C" : accentHex }}
        />
        <p className="truncate">
          {lockdown
            ? "Emergency Lockdown active. Outbound connectors frozen until owner passphrase."
            : sit?.proactive_brief ?? "Awaiting local J.A.R.V.I.S. core telemetry..."}
        </p>
      </div>
    </header>
  );
}
