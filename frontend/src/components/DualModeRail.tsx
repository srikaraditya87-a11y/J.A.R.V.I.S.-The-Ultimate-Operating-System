"use client";

import React, { useMemo, useState } from "react";
import { WORKSPACES_17, type DeckMode } from "../lib/deckTypes";

interface DualModeRailProps {
  deckMode: DeckMode;
  activeWorkspaceSlug: string;
  accentHex: string;
  manualLayoutLocked: boolean;
  onSelectWorkspace: (slug: string) => void;
  onHoverRevealChange: (hovered: boolean) => void;
}

const PILLARS: Array<{ id: "KERNEL" | "MIND" | "WORLD" | "LIFE"; glyph: string }> = [
  { id: "KERNEL", glyph: "◈" },
  { id: "MIND", glyph: "◎" },
  { id: "WORLD", glyph: "⊕" },
  { id: "LIFE", glyph: "◇" },
];

export function DualModeRail({
  deckMode,
  activeWorkspaceSlug,
  accentHex,
  manualLayoutLocked,
  onSelectWorkspace,
  onHoverRevealChange,
}: DualModeRailProps) {
  const [railHovered, setRailHovered] = useState(false);
  const [search, setSearch] = useState("");
  const [selectedPillar, setSelectedPillar] = useState<string | null>(null);

  const expanded = deckMode === "command_deck" || railHovered;

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return WORKSPACES_17.filter((w) => {
      if (selectedPillar && w.pillar !== selectedPillar) return false;
      if (!q) return true;
      return w.label.toLowerCase().includes(q) || w.pillar.toLowerCase().includes(q);
    });
  }, [search, selectedPillar]);

  return (
    <aside
      onMouseEnter={() => {
        setRailHovered(true);
        onHoverRevealChange(true);
      }}
      onMouseLeave={() => {
        setRailHovered(false);
        if (!manualLayoutLocked) {
          onHoverRevealChange(false);
        }
      }}
      className={`fixed top-20 left-4 z-20 flex flex-col rounded-2xl border border-cyan-400/20 bg-[#050A14]/80 backdrop-blur-xl transition-all duration-300 ${
        deckMode === "command_deck" ? "bottom-56" : "bottom-16"
      } ${expanded ? "w-60 p-3.5" : "w-16 items-center py-4"}`}
    >
      {!expanded ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-6">
          {PILLARS.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => {
                setSelectedPillar(p.id);
                setRailHovered(true);
              }}
              className="group flex flex-col items-center gap-1 text-slate-400 transition hover:text-cyan-300"
            >
              <span
                className="flex h-10 w-10 items-center justify-center rounded-xl border border-white/10 bg-black/60 text-base group-hover:border-cyan-400/50"
                style={{ color: accentHex }}
              >
                {p.glyph}
              </span>
              <span className="text-[9px] tracking-[0.18em]">{p.id}</span>
            </button>
          ))}
        </div>
      ) : (
        <>
          <div className="mb-2 flex items-center justify-between">
            <span className="text-[10px] font-semibold tracking-[0.2em] text-slate-300">
              WORKSPACES ({WORKSPACES_17.length})
            </span>
            {selectedPillar && (
              <button
                type="button"
                onClick={() => setSelectedPillar(null)}
                className="text-[10px] text-cyan-300 hover:underline"
              >
                All
              </button>
            )}
          </div>

          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter workspaces..."
            className="mb-2.5 rounded-lg border border-white/10 bg-black/70 px-2.5 py-1.5 text-[11px] text-white placeholder-slate-500 focus:border-cyan-400/60 focus:outline-none"
          />

          <nav className="flex flex-1 flex-col gap-1 overflow-y-auto pr-1">
            {filtered.map((ws) => {
              const active = activeWorkspaceSlug === ws.slug;
              return (
                <button
                  key={ws.slug}
                  type="button"
                  onClick={() => onSelectWorkspace(ws.slug)}
                  className="flex items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs transition"
                  style={{
                    border: active ? `1px solid ${accentHex}88` : "1px solid transparent",
                    backgroundColor: active ? `${accentHex}1A` : "transparent",
                    color: active ? "#FFFFFF" : "#94A3B8",
                  }}
                >
                  <span className="truncate">{ws.label}</span>
                  <span className="text-[9px] tracking-widest text-slate-500">{ws.pillar}</span>
                </button>
              );
            })}
          </nav>
        </>
      )}
    </aside>
  );
}
