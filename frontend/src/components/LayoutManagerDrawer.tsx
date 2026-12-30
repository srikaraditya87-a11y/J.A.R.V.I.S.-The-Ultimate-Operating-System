"use client";

import React, { useEffect, useRef, useState } from "react";
import type { LayoutBundle, PanelGeometry } from "../lib/deckTypes";
import { KEYBOARD_SHORTCUT_LEGEND } from "../lib/keyboardNav";

interface LayoutManagerDrawerProps {
  open: boolean;
  accentHex: string;
  snapToGrid: boolean;
  manualLayoutLocked: boolean;
  activeLayoutId: string | null;
  layouts: LayoutBundle[];
  panels: PanelGeometry[];
  onClose: () => void;
  onSaveLayout: (name: string) => void;
  onLoadLayout: (layoutId: string) => void;
  onDeleteLayout: (layoutId: string) => void;
  onToggleLock: () => void;
  onToggleSnapToGrid: () => void;
  onUpdatePanel: (panelId: string, patch: Partial<PanelGeometry>) => void;
  onResetPanels: () => void;
}

const CANVAS_W = 1440;
const CANVAS_H = 900;
const PREVIEW_W = 360;
const PREVIEW_H = 225;
const SCALE = CANVAS_W / PREVIEW_W;

function snapPx(val: number, snapOn: boolean): number {
  return snapOn ? Math.round(val / 8) * 8 : Math.round(val);
}

export function LayoutManagerDrawer({
  open,
  accentHex,
  snapToGrid,
  manualLayoutLocked,
  activeLayoutId,
  layouts,
  panels,
  onClose,
  onSaveLayout,
  onLoadLayout,
  onDeleteLayout,
  onToggleLock,
  onToggleSnapToGrid,
  onUpdatePanel,
  onResetPanels,
}: LayoutManagerDrawerProps) {
  const [layoutName, setLayoutName] = useState("Focus Workshop");
  const [selectedPanelId, setSelectedPanelId] = useState<string>("agent_matrix");
  const dragRef = useRef<{ panelId: string; offsetX: number; offsetY: number } | null>(null);
  const previewRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) dragRef.current = null;
  }, [open]);

  if (!open) return null;

  const selectedPanel = panels.find((p) => p.panel_id === selectedPanelId) ?? panels[0] ?? null;

  function handleSave(ev: React.FormEvent) {
    ev.preventDefault();
    const cleaned = layoutName.trim();
    if (!cleaned) return;
    onSaveLayout(cleaned);
  }

  function handlePointerMove(ev: React.PointerEvent<HTMLDivElement>) {
    if (!dragRef.current || !previewRef.current) return;
    const rect = previewRef.current.getBoundingClientRect();
    const rawX = (ev.clientX - rect.left) * SCALE - dragRef.current.offsetX;
    const rawY = (ev.clientY - rect.top) * SCALE - dragRef.current.offsetY;
    onUpdatePanel(dragRef.current.panelId, {
      x: Math.max(0, snapPx(rawX, snapToGrid)),
      y: Math.max(0, snapPx(rawY, snapToGrid)),
    });
  }

  function nudgeSelected(dx: number, dy: number) {
    if (!selectedPanel) return;
    const step = snapToGrid ? 8 : 4;
    onUpdatePanel(selectedPanel.panel_id, {
      x: Math.max(0, selectedPanel.x + dx * step),
      y: Math.max(0, selectedPanel.y + dy * step),
    });
  }

  return (
    <div
      className="fixed top-20 right-4 bottom-16 z-40 flex w-[410px] max-w-[94vw] flex-col rounded-2xl border border-cyan-400/35 bg-[#040912]/95 p-4 shadow-[0_0_40px_rgba(0,212,255,0.2)] backdrop-blur-xl"
      role="dialog"
      aria-label="Persistent Command Deck Layout Manager"
    >
      <div className="mb-3 flex items-center justify-between border-b border-white/10 pb-2.5">
        <div>
          <p className="text-[10px] uppercase tracking-[0.22em]" style={{ color: accentHex }}>
            LAYOUT MANAGER
          </p>
          <h2 className="text-xs font-semibold tracking-wider text-white">
            DeckLayoutSnapshot &amp; 8px Snap Grid
          </h2>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg border border-white/15 px-2.5 py-1 text-[10px] uppercase text-slate-300 hover:border-cyan-400/60"
        >
          Close [Esc]
        </button>
      </div>

      {/* Lock & Snap Controls */}
      <div className="mb-3 flex gap-2 text-[11px]">
        <button
          type="button"
          onClick={onToggleLock}
          className="flex-1 rounded-lg border border-white/15 bg-black/70 px-2.5 py-1.5 uppercase tracking-wider"
          style={{ color: manualLayoutLocked ? "#FBBF24" : "#94A3B8" }}
        >
          {manualLayoutLocked ? "Manual Lock: ON" : "Manual Lock: OFF"}
        </button>
        <button
          type="button"
          onClick={onToggleSnapToGrid}
          className="flex-1 rounded-lg border border-white/15 bg-black/70 px-2.5 py-1.5 uppercase tracking-wider"
          style={{ color: snapToGrid ? accentHex : "#94A3B8" }}
        >
          {snapToGrid ? "8px Snap: ON" : "8px Snap: FREE"}
        </button>
      </div>

      {/* Interactive 1440x900 Mini-Grid Drag & Keyboard Nudge Canvas */}
      <div className="mb-3">
        <div className="mb-1.5 flex items-center justify-between text-[10px] text-slate-400">
          <span>Drag or arrow-nudge HUD panels</span>
          <button
            type="button"
            onClick={onResetPanels}
            className="text-cyan-300 hover:underline"
          >
            Reset Defaults
          </button>
        </div>

        <div
          ref={previewRef}
          onPointerMove={handlePointerMove}
          onPointerUp={() => {
            dragRef.current = null;
          }}
          onPointerLeave={() => {
            dragRef.current = null;
          }}
          className="relative mx-auto overflow-hidden rounded-xl border border-cyan-400/25 bg-black"
          style={{
            width: PREVIEW_W,
            height: PREVIEW_H,
            backgroundImage: snapToGrid
              ? "radial-gradient(rgba(0,212,255,0.22) 1px, transparent 1px)"
              : undefined,
            backgroundSize: "16px 16px",
          }}
        >
          {panels.map((panel) => {
            const isSel = panel.panel_id === selectedPanelId;
            return (
              <div
                key={panel.panel_id}
                role="button"
                tabIndex={0}
                onClick={() => setSelectedPanelId(panel.panel_id)}
                onPointerDown={(ev) => {
                  setSelectedPanelId(panel.panel_id);
                  if (!previewRef.current) return;
                  const rect = previewRef.current.getBoundingClientRect();
                  const clickX = (ev.clientX - rect.left) * SCALE;
                  const clickY = (ev.clientY - rect.top) * SCALE;
                  dragRef.current = {
                    panelId: panel.panel_id,
                    offsetX: clickX - panel.x,
                    offsetY: clickY - panel.y,
                  };
                }}
                onKeyDown={(ev) => {
                  if (ev.key === "ArrowLeft") {
                    ev.preventDefault();
                    nudgeSelected(-1, 0);
                  } else if (ev.key === "ArrowRight") {
                    ev.preventDefault();
                    nudgeSelected(1, 0);
                  } else if (ev.key === "ArrowUp") {
                    ev.preventDefault();
                    nudgeSelected(0, -1);
                  } else if (ev.key === "ArrowDown") {
                    ev.preventDefault();
                    nudgeSelected(0, 1);
                  }
                }}
                className="absolute flex cursor-grab items-center justify-center rounded border text-[9px] select-none active:cursor-grabbing"
                style={{
                  left: panel.x / SCALE,
                  top: panel.y / SCALE,
                  width: Math.max(24, panel.width / SCALE),
                  height: Math.max(16, panel.height / SCALE),
                  borderColor: isSel ? accentHex : "rgba(255,255,255,0.25)",
                  backgroundColor: panel.visible ? `${accentHex}22` : "rgba(100,116,139,0.12)",
                  color: panel.visible ? "#FFFFFF" : "#64748B",
                }}
                title={`${panel.label} (${panel.x}, ${panel.y})`}
              >
                <span className="truncate px-1">{panel.label}</span>
              </div>
            );
          })}
        </div>

        {selectedPanel && (
          <div className="mt-2 flex items-center justify-between rounded-lg border border-white/10 bg-black/70 px-2.5 py-1.5 text-[10px]">
            <span className="text-slate-200">
              {selectedPanel.label}: ({selectedPanel.x}px, {selectedPanel.y}px)
            </span>
            <button
              type="button"
              onClick={() =>
                onUpdatePanel(selectedPanel.panel_id, { visible: !selectedPanel.visible })
              }
              className="text-cyan-300 hover:underline"
            >
              {selectedPanel.visible ? "Hide" : "Show"}
            </button>
          </div>
        )}
      </div>

      {/* Save Named Layout Snapshot */}
      <form onSubmit={handleSave} className="mb-3 flex gap-2">
        <input
          value={layoutName}
          onChange={(e) => setLayoutName(e.target.value)}
          placeholder="Layout snapshot name..."
          className="flex-1 rounded-lg border border-white/15 bg-black/80 px-2.5 py-1.5 text-xs text-white"
        />
        <button
          type="submit"
          className="rounded-lg border px-3 py-1.5 text-[11px] uppercase tracking-wider"
          style={{ borderColor: accentHex, color: accentHex }}
        >
          Save
        </button>
      </form>

      {/* Saved Layout Snapshots List */}
      <div className="min-h-0 flex-1 space-y-1.5 overflow-y-auto pr-1">
        <p className="text-[10px] uppercase tracking-[0.18em] text-slate-400">
          Saved Layouts ({layouts.length})
        </p>
        {layouts.length === 0 ? (
          <p className="text-[11px] text-slate-500">
            No saved layouts yet. Save your current panel arrangement above.
          </p>
        ) : (
          layouts.map((b) => {
            const isActive = b.layout_id === activeLayoutId;
            return (
              <div
                key={b.layout_id}
                className="flex items-center justify-between gap-2 rounded-lg border bg-black/65 px-2.5 py-2 text-[11px]"
                style={{
                  borderColor: isActive ? `${accentHex}88` : "rgba(255,255,255,0.1)",
                }}
              >
                <div className="min-w-0">
                  <p className="truncate font-medium text-white">
                    {b.name} <span className="text-slate-400">v{b.version}</span>
                  </p>
                  <p className="text-[10px] text-slate-500">
                    {b.deck_mode} · {b.snap_to_grid ? "8px grid" : "free"}
                  </p>
                </div>
                <div className="flex shrink-0 gap-1.5">
                  <button
                    type="button"
                    onClick={() => onLoadLayout(b.layout_id)}
                    className="rounded border border-cyan-400/40 px-2 py-0.5 text-[10px] text-cyan-300"
                  >
                    Load
                  </button>
                  <button
                    type="button"
                    onClick={() => onDeleteLayout(b.layout_id)}
                    className="rounded border border-rose-500/40 px-2 py-0.5 text-[10px] text-rose-300"
                  >
                    Delete
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Keyboard Accessibility Legend */}
      <div className="mt-3 border-t border-white/10 pt-2">
        <p className="mb-1 text-[9px] uppercase tracking-[0.2em] text-slate-400">
          Keyboard Shortcuts
        </p>
        <div className="grid grid-cols-2 gap-x-2 gap-y-0.5 text-[9px] text-slate-400">
          {KEYBOARD_SHORTCUT_LEGEND.slice(0, 6).map((item) => (
            <p key={item.keys} className="truncate">
              <strong className="text-cyan-300">{item.keys}</strong> {item.action}
            </p>
          ))}
        </div>
      </div>
    </div>
  );
}
