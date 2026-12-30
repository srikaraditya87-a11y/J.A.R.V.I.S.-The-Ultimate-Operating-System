"use client";

import React, { useState } from "react";
import type { DeckTelemetryFrame } from "../lib/deckTypes";

interface BottomStatusStripProps {
  telemetry: DeckTelemetryFrame | null;
  accentHex: string;
  wsLatencyMs: number | null;
  inputRef?: React.RefObject<HTMLInputElement | null>;
  onOpenLayouts?: () => void;
  onSubmitCommand: (text: string) => void;
  onKeystrokeStimulus: () => void;
  onToggleLock: () => void;
  onTriggerSilence: () => void;
}

export function BottomStatusStrip({
  telemetry,
  accentHex,
  wsLatencyMs,
  inputRef,
  onOpenLayouts,
  onSubmitCommand,
  onKeystrokeStimulus,
  onToggleLock,
  onTriggerSilence,
}: BottomStatusStripProps) {
  const [input, setInput] = useState("");
  const locked = telemetry?.visual_state.manual_layout_locked ?? false;
  const pendingCount = telemetry?.pending_approvals_count ?? 0;
  const voiceState = telemetry?.voice_state ?? "idle_listening";
  const energy = telemetry?.situational.stimulus_energy ?? 0.12;

  function handleSubmit(ev: React.FormEvent) {
    ev.preventDefault();
    const cleaned = input.trim();
    if (!cleaned) return;
    setInput("");
    onSubmitCommand(cleaned);
  }

  return (
    <footer className="fixed inset-x-4 bottom-3 z-30 flex items-center justify-between gap-4">
      {/* Left Security & Pending Approvals Pill */}
      <div className="hidden items-center gap-3 rounded-full border border-white/10 bg-[#050A14]/85 px-4 py-1.5 text-[11px] text-slate-300 backdrop-blur-xl lg:flex">
        <span className="text-emerald-300">
          Security: {telemetry?.lockdown_active ? "LOCKDOWN" : "Active"}
        </span>
        <span className="text-white/15">|</span>
        <span>Local Mode</span>
        <span className="text-white/15">|</span>
        <span className={pendingCount > 0 ? "text-amber-300" : "text-slate-400"}>
          {pendingCount} PENDING
        </span>
        <span className="text-white/15">|</span>
        <button
          type="button"
          onClick={onToggleLock}
          className="text-[10px] uppercase tracking-wider text-cyan-300 hover:underline"
        >
          {locked ? "Locked" : "Auto-Reveal"}
        </button>
        {onOpenLayouts && (
          <>
            <span className="text-white/15">|</span>
            <button
              type="button"
              onClick={onOpenLayouts}
              className="text-[10px] uppercase tracking-wider text-slate-200 hover:text-cyan-300"
            >
              Layouts
            </button>
          </>
        )}
      </div>

      {/* Center Command Input Pill */}
      <form
        onSubmit={handleSubmit}
        className="flex flex-1 max-w-xl items-center gap-2 rounded-full border border-white/15 bg-[#050A14]/85 px-4 py-1.5 backdrop-blur-xl focus-within:border-cyan-400/60"
      >
        <input
          ref={inputRef}
          type="text"
          value={input}
          onChange={(e) => {
            setInput(e.target.value);
            onKeystrokeStimulus();
          }}
          placeholder="Say 'Jarvis' or type a command ( / )..."
          className="w-full bg-transparent text-xs text-white placeholder-slate-500 focus:outline-none"
        />
        <button
          type="submit"
          className="rounded-full border px-3 py-0.5 text-[10px] uppercase tracking-widest transition hover:bg-white/5"
          style={{ borderColor: `${accentHex}80`, color: accentHex }}
        >
          Send
        </button>
      </form>

      {/* Right HUSHED / Voice Waveform Pill (replaces music player per v5.2/v5.4) */}
      <button
        type="button"
        onClick={onTriggerSilence}
        className="flex items-center gap-3 rounded-full border border-cyan-400/25 bg-[#050A14]/85 px-4 py-1.5 text-[11px] text-slate-200 backdrop-blur-xl transition hover:border-cyan-400/60"
        title="Click or press F9 to silence speech immediately"
      >
        <span className="uppercase tracking-wider text-slate-300">
          {voiceState === "speaking" ? "SPEAKING" : "HUSHED"} ({wsLatencyMs ?? 0} ms)
        </span>
        <span className="flex h-3.5 items-center gap-0.5" aria-hidden="true">
          {[0.4, 0.85, 0.6, 1.0, 0.5, 0.75].map((h, i) => (
            <span
              key={i}
              className="w-0.5 rounded-full transition-all duration-150"
              style={{
                height: `${Math.max(20, Math.round(h * (25 + energy * 75)))}%`,
                backgroundColor: accentHex,
              }}
            />
          ))}
        </span>
      </button>
    </footer>
  );
}
