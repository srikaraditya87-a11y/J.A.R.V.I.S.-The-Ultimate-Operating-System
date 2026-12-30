"use client";

import React, { useEffect, useState } from "react";
import type { ChatEntry, DeckTelemetryFrame } from "../lib/deckTypes";
import { SIX_CONTINENT_HUBS } from "../lib/globeGeometry";
import { SecurityAirlockCard } from "./SecurityAirlockCard";

interface CommandDeckDockProps {
  telemetry: DeckTelemetryFrame | null;
  accentHex: string;
  chatHistory: ChatEntry[];
  traceLines: string[];
  onSubmitCommand: (text: string) => void;
  onQuickTool: (toolId: string) => void;
  onDecideApproval: (approvalId: string, approve: boolean) => void;
}

const WORLD_CLOCK_HUBS = SIX_CONTINENT_HUBS.slice(0, 6);

const QUICK_TOOLS = [
  { id: "screenshot", label: "Screenshot", glyph: "▣" },
  { id: "timer", label: "Timer", glyph: "◷" },
  { id: "notes", label: "Notes", glyph: "▤" },
  { id: "calculator", label: "Calculator", glyph: "⊞" },
  { id: "search", label: "Search", glyph: "⌕" },
  { id: "globe", label: "3D Globe", glyph: "⊕" },
];

function formatZoneTime(date: Date, timeZone: string): string {
  try {
    return new Intl.DateTimeFormat("en-IN", {
      timeZone,
      hour: "2-digit",
      minute: "2-digit",
      hour12: true,
    }).format(date);
  } catch {
    return "--:--";
  }
}

export function CommandDeckDock({
  telemetry,
  accentHex,
  chatHistory,
  traceLines,
  onSubmitCommand,
  onQuickTool,
  onDecideApproval,
}: CommandDeckDockProps) {
  const [focusTab, setFocusTab] = useState<"chat" | "memory" | "trace">("chat");
  const [draft, setDraft] = useState("");
  const [now, setNow] = useState<Date>(() => new Date());

  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);

  const steps = telemetry?.orchestrator_steps ?? [
    { step_name: "Planning", status: "pending", duration_ms: null },
    { step_name: "Researching", status: "pending", duration_ms: null },
    { step_name: "Analysing", status: "pending", duration_ms: null },
    { step_name: "Generating", status: "pending", duration_ms: null },
  ];
  const pendingApprovals = telemetry?.pending_approvals ?? [];
  const firstApproval = pendingApprovals[0] ?? null;

  function submitDraft(ev: React.FormEvent) {
    ev.preventDefault();
    const text = draft.trim();
    if (!text) return;
    setDraft("");
    onSubmitCommand(text);
  }

  return (
    <section className="fixed right-4 bottom-14 left-68 z-20 hidden h-40 grid-cols-12 gap-2.5 lg:grid">
      {/* 1. FOCUS DECK (Chat | Memory | Trace) */}
      <div className="col-span-3 flex flex-col justify-between rounded-2xl border border-cyan-400/20 bg-[#050A14]/85 p-3 backdrop-blur-xl">
        <div className="flex items-center justify-between text-[10px]">
          <span className="font-semibold tracking-[0.18em] text-slate-200">FOCUS DECK</span>
          <div className="flex gap-1">
            {(["chat", "memory", "trace"] as const).map((tab) => (
              <button
                key={tab}
                type="button"
                onClick={() => setFocusTab(tab)}
                className="rounded px-1.5 py-0.5 uppercase tracking-wider transition"
                style={{
                  color: focusTab === tab ? accentHex : "#64748B",
                  backgroundColor: focusTab === tab ? `${accentHex}1F` : "transparent",
                }}
              >
                {tab}
              </button>
            ))}
          </div>
        </div>

        <div className="my-1.5 flex-1 overflow-y-auto text-[11px] leading-snug text-slate-300">
          {focusTab === "chat" && (
            <div className="space-y-1">
              {chatHistory.length === 0 ? (
                <p className="text-slate-400">
                  J.A.R.V.I.S.: Ready to help. Say a wake word or type a command.
                </p>
              ) : (
                chatHistory.slice(-2).map((msg) => (
                  <p key={msg.id} className="truncate">
                    <span
                      className="font-semibold uppercase"
                      style={{ color: msg.role === "jarvis" ? accentHex : "#CBD5E1" }}
                    >
                      {msg.role === "jarvis" ? "J.A.R.V.I.S." : "You"}:
                    </span>{" "}
                    {msg.text}
                  </p>
                ))
              )}
            </div>
          )}

          {focusTab === "memory" && (
            <div className="space-y-1 text-[10px] text-slate-400">
              <p>
                Ambient RAM Buffer:{" "}
                <span className="text-cyan-300">
                  {telemetry?.situational.ambient_buffer_enabled
                    ? `${telemetry.situational.ambient_window_seconds}s volatile`
                    : "OFF"}
                </span>
              </p>
              <p>
                Posture:{" "}
                <span className="uppercase text-slate-200">
                  {telemetry?.situational.posture.replaceAll("_", " ") ?? "relaxed idle"}
                </span>
              </p>
            </div>
          )}

          {focusTab === "trace" && (
            <div className="space-y-0.5 text-[10px] text-slate-400">
              {traceLines.length === 0 ? (
                <p>Awaiting live bus events...</p>
              ) : (
                traceLines.slice(-3).map((line, i) => (
                  <p key={i} className="truncate">
                    {line}
                  </p>
                ))
              )}
            </div>
          )}
        </div>

        <form onSubmit={submitDraft} className="flex items-center gap-1.5">
          <input
            type="text"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Say anything..."
            className="w-full rounded-lg border border-white/10 bg-black/70 px-2.5 py-1 text-[11px] text-white placeholder-slate-500 focus:border-cyan-400/60 focus:outline-none"
          />
          <button
            type="submit"
            className="rounded-lg border px-2 py-1 text-[10px]"
            style={{ borderColor: `${accentHex}66`, color: accentHex }}
          >
            ▶
          </button>
        </form>
      </div>

      {/* 2. TASK ORCHESTRATOR */}
      <div className="col-span-3 flex flex-col justify-between rounded-2xl border border-cyan-400/20 bg-[#050A14]/85 p-3 backdrop-blur-xl">
        <div className="flex items-center justify-between text-[10px] tracking-[0.18em]">
          <span className="font-semibold text-slate-200">TASK ORCHESTRATOR</span>
          <span className="text-slate-400">{telemetry?.active_tasks_count ?? 0} QUEUED</span>
        </div>

        <div className="mt-1.5 space-y-1">
          {steps.map((step) => {
            const color =
              step.status === "completed"
                ? "#34D399"
                : step.status === "running"
                  ? accentHex
                  : "#475569";
            return (
              <div
                key={step.step_name}
                className="flex items-center justify-between text-[11px]"
              >
                <span className="flex items-center gap-2 text-slate-200">
                  <span
                    className="h-2 w-2 rounded-full"
                    style={{ backgroundColor: color }}
                  />
                  {step.step_name}
                </span>
                <span className="text-[10px] text-slate-400">
                  {step.duration_ms != null ? `${step.duration_ms}ms` : "--"}
                </span>
              </div>
            );
          })}
        </div>
      </div>

      {/* 3. QUICK TOOLS */}
      <div className="col-span-2 flex flex-col justify-between rounded-2xl border border-cyan-400/20 bg-[#050A14]/85 p-3 backdrop-blur-xl">
        <span className="text-[10px] font-semibold tracking-[0.18em] text-slate-200">
          QUICK TOOLS
        </span>
        <div className="mt-1.5 grid grid-cols-3 gap-1.5">
          {QUICK_TOOLS.map((tool) => (
            <button
              key={tool.id}
              type="button"
              onClick={() => onQuickTool(tool.id)}
              className="flex flex-col items-center justify-center rounded-lg border border-white/10 bg-black/55 py-1.5 text-slate-300 transition hover:border-cyan-400/50 hover:text-white"
            >
              <span className="text-xs" style={{ color: accentHex }}>
                {tool.glyph}
              </span>
              <span className="mt-0.5 text-[9px]">{tool.label}</span>
            </button>
          ))}
        </div>
      </div>

      {/* 4. 6-CONTINENT IANA WORLD CLOCK */}
      <div className="col-span-2 flex flex-col justify-between rounded-2xl border border-cyan-400/20 bg-[#050A14]/85 p-3 backdrop-blur-xl">
        <span className="text-[10px] font-semibold tracking-[0.18em] text-slate-200">
          WORLD CLOCK
        </span>
        <div className="mt-1 space-y-0.5 text-[10px]">
          {WORLD_CLOCK_HUBS.map((hub) => (
            <div key={hub.id} className="flex items-center justify-between">
              <span className={hub.isHome ? "font-semibold text-cyan-300" : "text-slate-400"}>
                {hub.city}
              </span>
              <span className="text-slate-200">{formatZoneTime(now, hub.timezone)}</span>
            </div>
          ))}
        </div>
      </div>

      {/* 5. SECURITY AIRLOCK */}
      <div className="col-span-2">
        <SecurityAirlockCard
          approval={firstApproval}
          pendingCount={pendingApprovals.length}
          lockdownActive={telemetry?.lockdown_active ?? false}
          variant="dock"
          onDecide={onDecideApproval}
        />
      </div>
    </section>
  );
}
