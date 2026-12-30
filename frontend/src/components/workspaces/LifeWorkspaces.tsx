"use client";

import React, { useState } from "react";
import type { WorkspaceSnapshot } from "../../lib/deckTypes";
import type { WorkspaceActionHandler } from "./KernelWorkspaces";

interface LifeProps {
  snapshot: WorkspaceSnapshot;
  accentHex: string;
  onAction: WorkspaceActionHandler;
}

const ACCENT_PRESETS = [
  { label: "Electric Cyan", hex: "#00D4FF" },
  { label: "Cobalt Blue", hex: "#38BDF8" },
  { label: "Emerald", hex: "#00E699" },
  { label: "Amber", hex: "#FFB300" },
  { label: "Violet", hex: "#A855F7" },
];

export function CommsCalendarWorkspace({ snapshot, accentHex, onAction }: LifeProps) {
  const [tab, setTab] = useState<"calendar" | "reminders" | "comms">("calendar");
  const [eventTitle, setEventTitle] = useState("");
  const [eventStart, setEventStart] = useState("2026-12-31T08:00:00+05:30");
  const [reminderMsg, setReminderMsg] = useState("");
  const [recipient, setRecipient] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const events = (snapshot.data.events as Array<Record<string, string>>) ?? [];
  const reminders = (snapshot.data.reminders as Array<Record<string, string>>) ?? [];
  const routines = (snapshot.data.routines as Array<Record<string, unknown>>) ?? [];

  async function addEvent(ev: React.FormEvent) {
    ev.preventDefault();
    if (!eventTitle.trim()) return;
    const res = await onAction("add_event", {
      title: eventTitle.trim(),
      starts_at: eventStart.trim(),
      timezone: "Asia/Kolkata",
    });
    if (res && typeof res.message === "string") setStatusMsg(res.message);
    setEventTitle("");
  }

  async function addReminder(ev: React.FormEvent) {
    ev.preventDefault();
    if (!reminderMsg.trim()) return;
    const res = await onAction("add_reminder", { message: reminderMsg.trim() });
    if (res && typeof res.message === "string") setStatusMsg(res.message);
    setReminderMsg("");
  }

  async function stageSendMessage(ev: React.FormEvent) {
    ev.preventDefault();
    if (!recipient.trim() || !body.trim()) return;
    const res = await onAction("send_message", {
      recipient: recipient.trim(),
      subject: subject.trim(),
      body: body.trim(),
      channel: "email",
    });
    if (res && typeof res.message === "string") setStatusMsg(res.message);
    setBody("");
  }

  return (
    <div className="flex h-full flex-col gap-3">
      <div className="flex items-center gap-2">
        {(["calendar", "reminders", "comms"] as const).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className="rounded-full border px-3 py-1 text-[11px] uppercase tracking-wider"
            style={{
              borderColor: tab === t ? accentHex : "rgba(255,255,255,0.12)",
              color: tab === t ? accentHex : "#94A3B8",
              backgroundColor: tab === t ? `${accentHex}1A` : "transparent",
            }}
          >
            {t === "comms" ? "Outbound (Airlock)" : t}
          </button>
        ))}
        {statusMsg && (
          <span className="ml-auto truncate text-[11px] text-cyan-300">{statusMsg}</span>
        )}
      </div>

      {tab === "calendar" && (
        <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 overflow-y-auto md:grid-cols-2">
          <form
            onSubmit={addEvent}
            className="space-y-2 rounded-xl border border-white/10 bg-black/60 p-3.5 text-xs"
          >
            <p className="font-semibold uppercase tracking-wider text-cyan-300">
              Schedule Local Event (IST)
            </p>
            <input
              value={eventTitle}
              onChange={(e) => setEventTitle(e.target.value)}
              placeholder="Event title..."
              className="w-full rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
            />
            <input
              value={eventStart}
              onChange={(e) => setEventStart(e.target.value)}
              placeholder="ISO timestamp"
              className="w-full rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
            />
            <button
              type="submit"
              className="w-full rounded-lg border py-1.5 text-[11px] uppercase tracking-wider"
              style={{ borderColor: accentHex, color: accentHex }}
            >
              Add Event
            </button>
            <div className="pt-2">
              <p className="text-[10px] uppercase tracking-wider text-slate-400">
                Built-In Proactive Routines ({routines.length})
              </p>
              <div className="mt-1 space-y-1">
                {routines.map((rt, i) => (
                  <div
                    key={String(rt.routine_id ?? i)}
                    className="rounded border border-white/5 bg-black/75 px-2 py-1 text-[10px] text-slate-300"
                  >
                    {String(rt.name)} ({String(rt.schedule_expr)})
                  </div>
                ))}
              </div>
            </div>
          </form>

          <div className="space-y-1.5 overflow-y-auto rounded-xl border border-white/10 bg-black/60 p-3.5 text-xs">
            <p className="font-semibold uppercase tracking-wider text-slate-200">
              Upcoming Events ({events.length})
            </p>
            {events.length === 0 ? (
              <p className="text-slate-500">No scheduled events yet.</p>
            ) : (
              events.map((ev) => (
                <div
                  key={ev.event_id}
                  className="rounded border border-white/5 bg-black/75 p-2 text-[11px]"
                >
                  <p className="font-medium text-white">{ev.title}</p>
                  <p className="text-[10px] text-cyan-300">{ev.starts_at}</p>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {tab === "reminders" && (
        <div className="flex min-h-0 flex-1 flex-col gap-3">
          <form onSubmit={addReminder} className="flex gap-2">
            <input
              value={reminderMsg}
              onChange={(e) => setReminderMsg(e.target.value)}
              placeholder="Remind me to revise Electrostatics at 4:00 PM..."
              className="flex-1 rounded-xl border border-white/15 bg-black/80 px-3 py-2 text-xs text-white"
            />
            <button
              type="submit"
              className="rounded-xl border px-4 py-2 text-xs uppercase tracking-wider"
              style={{ borderColor: accentHex, color: accentHex }}
            >
              Add Reminder
            </button>
          </form>
          <div className="flex-1 space-y-1.5 overflow-y-auto">
            {reminders.map((r) => (
              <div
                key={r.reminder_id}
                className="rounded-lg border border-white/10 bg-black/60 px-3 py-2 text-xs text-slate-200"
              >
                {r.message}
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === "comms" && (
        <form
          onSubmit={stageSendMessage}
          className="space-y-2.5 rounded-xl border border-rose-500/35 bg-black/65 p-4 text-xs"
        >
          <div className="flex items-center justify-between">
            <p className="font-semibold uppercase tracking-wider text-rose-300">
              Airlock-Gated Outbound Message
            </p>
            <span className="text-[10px] uppercase text-slate-400">
              Requires Click &amp; Hold Approval
            </span>
          </div>
          <input
            value={recipient}
            onChange={(e) => setRecipient(e.target.value)}
            placeholder="Recipient (email or contact)"
            className="w-full rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
          />
          <input
            value={subject}
            onChange={(e) => setSubject(e.target.value)}
            placeholder="Subject"
            className="w-full rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
          />
          <textarea
            value={body}
            onChange={(e) => setBody(e.target.value)}
            rows={3}
            placeholder="Message body..."
            className="w-full rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
          />
          <button
            type="submit"
            className="rounded-lg border border-rose-500/70 bg-rose-950/40 px-4 py-2 text-[11px] uppercase tracking-wider text-rose-200"
          >
            Stage in Security Airlock
          </button>
        </form>
      )}
    </div>
  );
}

export function SettingsWorkspace({ snapshot, accentHex, onAction }: LifeProps) {
  const a11y = (snapshot.data.accessibility as Record<string, unknown>) ?? {};
  const voice = (snapshot.data.voice as Record<string, unknown>) ?? {};
  const [ambientSec, setAmbientSec] = useState<number>(
    Number(snapshot.data.ambient_window_seconds ?? 45)
  );
  const [rate, setRate] = useState<number>(Number(voice.speaking_rate ?? 1.0));
  const [volume, setVolume] = useState<number>(Number(voice.volume_pct ?? 80));
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  async function runSetting(action: string, payload: Record<string, unknown>) {
    const res = await onAction(action, payload);
    if (res && typeof res.message === "string") setSavedNotice(res.message);
  }

  const ambientEnabled = Boolean(snapshot.data.ambient_buffer_enabled);
  const reducedMotion = Boolean(a11y.reduced_motion);
  const highContrast = Boolean(a11y.high_contrast);
  const convMode = String(snapshot.data.conversation_mode ?? "companion_talk_first");

  return (
    <div className="grid h-full grid-cols-1 gap-3 overflow-y-auto md:grid-cols-2">
      <div className="space-y-3 rounded-xl border border-white/10 bg-black/60 p-3.5 text-xs">
        <p className="font-semibold uppercase tracking-wider text-cyan-300">
          Visual Theme &amp; Accessibility
        </p>
        <div className="flex flex-wrap gap-2">
          {ACCENT_PRESETS.map((p) => (
            <button
              key={p.hex}
              type="button"
              onClick={() => void runSetting("update_theme", { accent_hex: p.hex })}
              className="flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[10px]"
              style={{
                borderColor: accentHex.toUpperCase() === p.hex ? p.hex : "rgba(255,255,255,0.12)",
                color: "#E2E8F0",
              }}
            >
              <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: p.hex }} />
              {p.label}
            </button>
          ))}
        </div>

        <div className="space-y-2 border-t border-white/10 pt-2.5">
          <button
            type="button"
            onClick={() =>
              void runSetting("update_accessibility", { reduced_motion: !reducedMotion })
            }
            className="flex w-full items-center justify-between rounded-lg border border-white/10 bg-black/70 px-3 py-2"
          >
            <span>Reduced Motion (3D Shaders)</span>
            <span className={reducedMotion ? "text-emerald-300" : "text-slate-500"}>
              {reducedMotion ? "ON" : "OFF"}
            </span>
          </button>

          <button
            type="button"
            onClick={() =>
              void runSetting("update_accessibility", { high_contrast: !highContrast })
            }
            className="flex w-full items-center justify-between rounded-lg border border-white/10 bg-black/70 px-3 py-2"
          >
            <span>High Contrast HUD</span>
            <span className={highContrast ? "text-emerald-300" : "text-slate-500"}>
              {highContrast ? "ON" : "OFF"}
            </span>
          </button>
        </div>
      </div>

      <div className="space-y-3 rounded-xl border border-white/10 bg-black/60 p-3.5 text-xs">
        <p className="font-semibold uppercase tracking-wider text-cyan-300">
          Voice &amp; Situational Awareness
        </p>

        <div className="flex gap-1.5">
          {(["companion_talk_first", "proactive", "quiet"] as const).map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => void runSetting("update_conversation_mode", { mode: m })}
              className="flex-1 rounded-lg border py-1.5 text-[10px] uppercase"
              style={{
                borderColor: convMode === m ? accentHex : "rgba(255,255,255,0.12)",
                color: convMode === m ? accentHex : "#94A3B8",
              }}
            >
              {m === "companion_talk_first" ? "Companion" : m}
            </button>
          ))}
        </div>

        <div className="space-y-1.5 border-t border-white/10 pt-2">
          <div className="flex items-center justify-between">
            <span>Pre-Wake Ambient RAM Buffer</span>
            <button
              type="button"
              onClick={() =>
                void runSetting("update_ambient", {
                  enabled: !ambientEnabled,
                  window_seconds: ambientSec,
                })
              }
              className="rounded border border-white/15 px-2.5 py-0.5 text-[10px] uppercase"
              style={{ color: ambientEnabled ? accentHex : "#94A3B8" }}
            >
              {ambientEnabled ? `ON (${ambientSec}s)` : "OFF (PURGED)"}
            </button>
          </div>
          <input
            type="range"
            min={15}
            max={60}
            step={5}
            value={ambientSec}
            onChange={(e) => setAmbientSec(Number(e.target.value))}
            onMouseUp={() =>
              void runSetting("update_ambient", {
                enabled: ambientEnabled,
                window_seconds: ambientSec,
              })
            }
            className="w-full accent-cyan-400"
          />
        </div>

        <div className="space-y-1.5 border-t border-white/10 pt-2">
          <div className="flex justify-between text-[11px] text-slate-300">
            <span>Speaking Rate: {rate.toFixed(2)}x</span>
            <span>Volume: {volume}%</span>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <input
              type="range"
              min={0.75}
              max={1.5}
              step={0.05}
              value={rate}
              onChange={(e) => setRate(Number(e.target.value))}
              className="accent-cyan-400"
            />
            <input
              type="range"
              min={0}
              max={100}
              step={5}
              value={volume}
              onChange={(e) => setVolume(Number(e.target.value))}
              className="accent-cyan-400"
            />
          </div>
          <button
            type="button"
            onClick={() =>
              void runSetting("update_voice_settings", {
                speaking_rate: rate,
                volume_pct: volume,
              })
            }
            className="w-full rounded-lg border py-1.5 text-[11px] uppercase tracking-wider"
            style={{ borderColor: accentHex, color: accentHex }}
          >
            Save Voice Parameters
          </button>
        </div>

        {savedNotice && <p className="text-[11px] text-emerald-300">{savedNotice}</p>}
      </div>
    </div>
  );
}
