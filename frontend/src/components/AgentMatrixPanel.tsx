"use client";

import React, { useState } from "react";
import type { AgentMatrixRow, DeckMode, RecentActivityItem } from "../lib/deckTypes";

interface AgentMatrixPanelProps {
  agents: AgentMatrixRow[];
  activeCount: number;
  totalCount: number;
  recentActivity: RecentActivityItem[];
  accentHex: string;
  deckMode: DeckMode;
}

function AgentMiniWave({
  level,
  color,
  active,
}: {
  level: number;
  color: string;
  active: boolean;
}) {
  const amp = active ? Math.max(4, Math.min(9, level * 10)) : 2;
  const pts = [0, 4, 8, 12, 16, 20, 24, 28, 32, 36]
    .map((x, idx) => {
      const sign = idx % 2 === 0 ? -1 : 1;
      const env = Math.sin((idx / 9) * Math.PI);
      const y = 10 + sign * env * amp;
      return `${x},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <svg width={36} height={20} className="shrink-0" aria-hidden="true">
      <polyline
        fill="none"
        stroke={color}
        strokeWidth={active ? 1.5 : 1}
        strokeOpacity={active ? 0.95 : 0.35}
        strokeLinecap="round"
        strokeLinejoin="round"
        points={pts}
      />
    </svg>
  );
}

function formatRelativeTime(iso: string): string {
  const deltaSec = Math.max(0, Math.floor((Date.now() - Date.parse(iso)) / 1000));
  if (Number.isNaN(deltaSec) || deltaSec < 10) return "now";
  if (deltaSec < 60) return `${deltaSec}s ago`;
  const mins = Math.floor(deltaSec / 60);
  if (mins < 60) return `${mins}m ago`;
  return `${Math.floor(mins / 60)}h ago`;
}

export function AgentMatrixPanel({
  agents,
  activeCount,
  totalCount,
  recentActivity,
  accentHex,
  deckMode,
}: AgentMatrixPanelProps) {
  const [expanded, setExpanded] = useState(false);
  const visibleAgents = expanded ? agents : agents.slice(0, 5);
  const hiddenCount = Math.max(0, agents.length - 5);

  return (
    <aside
      className={`fixed top-20 right-4 z-20 hidden w-80 flex-col gap-3 xl:flex ${
        deckMode === "command_deck" ? "bottom-56" : "bottom-16"
      }`}
    >
      {/* AGENT MATRIX (25 Principal Agents) */}
      <section className="flex min-h-0 flex-1 flex-col rounded-2xl border border-cyan-400/20 bg-[#050A14]/82 p-3.5 shadow-[0_0_24px_rgba(0,212,255,0.08)] backdrop-blur-xl">
        <div className="mb-2.5 flex items-center justify-between text-[10px] tracking-[0.2em]">
          <span className="font-semibold text-slate-200">AGENT MATRIX</span>
          <span style={{ color: accentHex }}>
            {activeCount}/{totalCount || 25} ACTIVE
          </span>
        </div>

        <div className="flex flex-1 flex-col gap-1.5 overflow-y-auto pr-1">
          {visibleAgents.map((agent) => {
            const isExec = agent.status === "EXECUTING";
            const isListen = agent.status === "LISTENING";
            const statusColor = isExec ? accentHex : isListen ? "#FBBF24" : "#64748B";

            return (
              <div
                key={agent.agent_id}
                className="flex items-center justify-between gap-2 rounded-lg border border-white/5 bg-black/55 px-2.5 py-1.5 text-[11px]"
              >
                <div className="flex min-w-0 items-center gap-2">
                  <span
                    className="h-2 w-2 shrink-0 rounded-full"
                    style={{
                      backgroundColor: statusColor,
                      boxShadow: isExec ? `0 0 8px ${accentHex}` : "none",
                    }}
                  />
                  <span className="text-[10px] text-slate-500">
                    {String(agent.index).padStart(2, "0")}
                  </span>
                  <span className="truncate text-slate-200">{agent.display_name}</span>
                </div>

                <div className="flex shrink-0 items-center gap-2">
                  <AgentMiniWave
                    level={agent.activity_level}
                    color={statusColor}
                    active={isExec || isListen}
                  />
                  <span
                    className="w-16 text-right text-[9px] font-medium uppercase tracking-wider"
                    style={{ color: statusColor }}
                  >
                    {agent.status}
                  </span>
                </div>
              </div>
            );
          })}
        </div>

        {hiddenCount > 0 && (
          <button
            type="button"
            onClick={() => setExpanded((e) => !e)}
            className="mt-2 rounded-lg border border-white/10 py-1 text-[10px] tracking-wider text-slate-400 transition hover:border-cyan-400/40 hover:text-cyan-300"
          >
            {expanded ? "Show top 5 agents" : `+${hiddenCount} more agents`}
          </button>
        )}
      </section>

      {/* RECENT ACTIVITY */}
      <section className="rounded-2xl border border-cyan-400/20 bg-[#050A14]/82 p-3.5 shadow-[0_0_24px_rgba(0,212,255,0.08)] backdrop-blur-xl">
        <div className="mb-2 flex items-center justify-between text-[10px] tracking-[0.2em]">
          <span className="font-semibold text-slate-200">RECENT ACTIVITY</span>
          <span className="text-cyan-300/80">AUDIT LIVE</span>
        </div>

        <div className="flex flex-col gap-1.5 text-[11px]">
          {recentActivity.length === 0 ? (
            <p className="text-slate-500">No recent audit events recorded yet.</p>
          ) : (
            recentActivity.slice(0, 4).map((item) => {
              const borderHex =
                item.outcome === "denied"
                  ? "#FF3B5C"
                  : item.outcome === "failed"
                    ? "#F59E0B"
                    : "#34D399";
              return (
                <div
                  key={item.activity_id}
                  className="flex items-center justify-between gap-2 rounded bg-black/50 px-2.5 py-1.5"
                  style={{ borderLeft: `2px solid ${borderHex}` }}
                >
                  <span className="truncate text-slate-200">{item.title}</span>
                  <span className="shrink-0 text-[10px] text-slate-500">
                    {formatRelativeTime(item.timestamp)}
                  </span>
                </div>
              );
            })
          )}
        </div>
      </section>
    </aside>
  );
}
