"use client";

import React, { useState } from "react";
import type { WorkspaceSnapshot } from "../../lib/deckTypes";
import type { WorkspaceActionHandler } from "./KernelWorkspaces";

interface WorldProps {
  snapshot: WorkspaceSnapshot;
  accentHex: string;
  onAction: WorkspaceActionHandler;
}

export function NewsWorkspace({ snapshot, accentHex, onAction }: WorldProps) {
  const freshness = String(snapshot.data.freshness ?? "unavailable");
  const sources = (snapshot.data.configured_sources as string[]) ?? [];

  return (
    <div className="flex h-full flex-col gap-3">
      <div className="flex items-center justify-between gap-2 rounded-xl border border-white/10 bg-black/60 p-3 text-xs">
        <div>
          <p className="font-semibold text-white">Verified Global &amp; India Feed</p>
          <p className="mt-0.5 text-[11px] text-slate-400">{snapshot.summary}</p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void onAction("refresh_feeds", {})}
            className="rounded border border-cyan-400/35 px-2.5 py-1 text-[10px] uppercase tracking-wider text-cyan-300 hover:border-cyan-400"
          >
            Refresh Feeds
          </button>
          <span
            className="rounded border px-2 py-0.5 text-[10px] uppercase tracking-wider"
            style={{
              borderColor: freshness === "live" ? "#34D399" : "rgba(255,255,255,0.2)",
              color: freshness === "live" ? "#34D399" : "#94A3B8",
            }}
          >
            {freshness}
          </span>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2 text-[11px]">
        {sources.map((src) => (
          <span
            key={src}
            className="rounded-full border border-white/10 bg-black/70 px-3 py-1 text-slate-300"
          >
            {src}
          </span>
        ))}
        <span
          className="ml-auto rounded-full border px-2.5 py-0.5 text-[10px] uppercase"
          style={{ borderColor: `${accentHex}55`, color: accentHex }}
        >
          Prompt-Injection Shield Active
        </span>
      </div>

      <div className="flex flex-1 items-center justify-center rounded-xl border border-dashed border-white/10 bg-black/45 p-6 text-center text-xs text-slate-400">
        {freshness === "live"
          ? "Live headlines synced from verified RSS endpoints."
          : "Live RSS feeds are currently offline/unpolled. No mock headlines are fabricated."}
      </div>
    </div>
  );
}

export function MarketsWorkspace({ snapshot, accentHex, onAction }: WorldProps) {
  const [amount, setAmount] = useState("");
  const [category, setCategory] = useState("study");
  const [description, setDescription] = useState("");
  const [paymentMethod, setPaymentMethod] = useState("UPI");
  const [feedback, setFeedback] = useState<string | null>(null);

  const freshness = String(snapshot.data.freshness ?? "unavailable");
  const watchlist = (snapshot.data.watchlist as string[]) ?? [];
  const totalsByCurrency = (snapshot.data.totals_by_currency as Record<string, string>) ?? {};
  const expenses = (snapshot.data.expenses as Array<Record<string, unknown>>) ?? [];

  async function submitExpense(ev: React.FormEvent) {
    ev.preventDefault();
    if (!amount.trim() || !description.trim()) return;
    const res = await onAction("log_expense", {
      amount: amount.trim(),
      currency: "INR",
      category,
      description: description.trim(),
      payment_method: paymentMethod,
    });
    if (res && typeof res.message === "string") setFeedback(res.message);
    setAmount("");
    setDescription("");
  }

  return (
    <div className="grid h-full grid-cols-1 gap-3 overflow-y-auto md:grid-cols-2">
      <div className="flex flex-col gap-3">
        <div className="rounded-xl border border-white/10 bg-black/60 p-3.5 text-xs">
          <div className="flex items-center justify-between gap-2">
            <span className="font-semibold uppercase tracking-wider text-slate-200">
              Market Watchlist
            </span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => void onAction("refresh_feeds", {})}
                className="rounded border border-cyan-400/35 px-2 py-0.5 text-[9px] uppercase tracking-wider text-cyan-300 hover:border-cyan-400"
              >
                Refresh Feeds
              </button>
              <span className="rounded border border-white/15 px-1.5 py-0.5 text-[9px] uppercase text-slate-400">
                {freshness}
              </span>
            </div>
          </div>
          <div className="mt-2.5 space-y-1.5">
            {watchlist.map((item) => (
              <div
                key={item}
                className="flex items-center justify-between rounded-lg border border-white/5 bg-black/70 px-3 py-2 text-[11px]"
              >
                <span className="text-slate-200">{item}</span>
                <span className="text-[10px] uppercase text-slate-500">{freshness}</span>
              </div>
            ))}
          </div>
          <p className="mt-2.5 rounded border border-amber-400/30 bg-amber-950/20 px-2.5 py-1.5 text-[10px] text-amber-200">
            Security Policy: Autonomous trading &amp; money transfers are permanently disabled.
          </p>
        </div>

        <div className="rounded-xl border border-white/10 bg-black/60 p-3.5 text-xs">
          <p className="font-semibold uppercase tracking-wider text-cyan-300">
            Personal Spend Totals
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            {Object.keys(totalsByCurrency).length === 0 ? (
              <span className="text-[11px] text-slate-500">No expenses logged yet.</span>
            ) : (
              Object.entries(totalsByCurrency).map(([cur, total]) => (
                <span
                  key={cur}
                  className="rounded-lg border border-cyan-400/30 bg-cyan-950/20 px-3 py-1 text-xs font-semibold text-white"
                >
                  {cur === "INR" ? "₹" : `${cur} `}
                  {total}
                </span>
              ))
            )}
          </div>
        </div>
      </div>

      <div className="flex flex-col gap-2.5">
        <form
          onSubmit={submitExpense}
          className="space-y-2 rounded-xl border border-white/10 bg-black/60 p-3.5 text-xs"
        >
          <p className="font-semibold uppercase tracking-wider text-cyan-300">
            Log Personal Expense (INR)
          </p>
          <div className="grid grid-cols-2 gap-2">
            <input
              type="number"
              step="0.01"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              placeholder="Amount (₹)"
              className="rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
            />
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
            >
              <option value="study">Study</option>
              <option value="food">Food</option>
              <option value="transport">Transport</option>
              <option value="hardware">Hardware</option>
              <option value="general">General</option>
            </select>
          </div>
          <div className="grid grid-cols-3 gap-2">
            <input
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Description (e.g. Physics books)"
              className="col-span-2 rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
            />
            <select
              value={paymentMethod}
              onChange={(e) => setPaymentMethod(e.target.value)}
              className="rounded border border-white/15 bg-black px-2 py-1.5 text-white"
            >
              <option value="UPI">UPI</option>
              <option value="Card">Card</option>
              <option value="Cash">Cash</option>
            </select>
          </div>
          <button
            type="submit"
            className="w-full rounded-lg border py-1.5 text-[11px] uppercase tracking-wider"
            style={{ borderColor: accentHex, color: accentHex }}
          >
            Log ₹ Expense
          </button>
          {feedback && <p className="text-[11px] text-emerald-300">{feedback}</p>}
        </form>

        <div className="flex-1 space-y-1.5 overflow-y-auto rounded-xl border border-white/10 bg-black/60 p-3 text-xs">
          <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            Recent Entries ({expenses.length})
          </p>
          {expenses.map((exp, idx) => (
            <div
              key={String(exp.expense_id ?? idx)}
              className="flex items-center justify-between rounded border border-white/5 bg-black/75 px-2.5 py-1.5 text-[11px]"
            >
              <div className="min-w-0">
                <p className="truncate text-white">{String(exp.description)}</p>
                <p className="text-[10px] uppercase text-slate-500">
                  {String(exp.category)} · {String(exp.payment_method ?? "UPI")}
                </p>
              </div>
              <span className="shrink-0 font-semibold text-cyan-300">
                {exp.currency === "INR" ? "₹" : `${String(exp.currency)} `}
                {String(exp.amount)}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function SportsLiveWorkspace({ snapshot, accentHex, onAction }: WorldProps) {
  const [selectedSport, setSelectedSport] = useState("all");
  const [checkMsg, setCheckMsg] = useState<string | null>(null);
  const sports = (snapshot.data.supported_sports as string[]) ?? [
    "all",
    "cricket",
    "football",
    "basketball",
    "tennis",
    "f1",
  ];
  const freshness = String(snapshot.data.freshness ?? "unavailable");

  async function selectSport(sport: string) {
    setSelectedSport(sport);
    const res = await onAction("track_sport", { sport });
    if (res && typeof res.message === "string") setCheckMsg(res.message);
  }

  return (
    <div className="flex h-full flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        {sports.map((sp) => (
          <button
            key={sp}
            type="button"
            onClick={() => void selectSport(sp)}
            className="rounded-full border px-3 py-1 text-[11px] uppercase tracking-wider transition"
            style={{
              borderColor: selectedSport === sp ? accentHex : "rgba(255,255,255,0.12)",
              color: selectedSport === sp ? accentHex : "#94A3B8",
              backgroundColor: selectedSport === sp ? `${accentHex}1A` : "transparent",
            }}
          >
            {sp}
          </button>
        ))}
        <div className="ml-auto flex items-center gap-2">
          <button
            type="button"
            onClick={() => void onAction("refresh_feeds", {})}
            className="rounded border border-cyan-400/35 px-2.5 py-0.5 text-[10px] uppercase tracking-wider text-cyan-300 hover:border-cyan-400"
          >
            Refresh Feeds
          </button>
          <span className="rounded border border-white/15 px-2 py-0.5 text-[10px] uppercase text-slate-400">
            {freshness}
          </span>
        </div>
      </div>

      <div className="flex flex-1 flex-col items-center justify-center rounded-xl border border-dashed border-white/10 bg-black/50 p-6 text-center text-xs text-slate-400">
        <p className="text-slate-200">{checkMsg ?? snapshot.summary}</p>
        <p className="mt-2 text-[11px] text-slate-500">
          Configure optional FOOTBALL_DATA_API_KEY / CRICAPI_KEY in local .env for live match telemetry.
        </p>
      </div>
    </div>
  );
}

export function WebMediaWorkspace({ snapshot, accentHex, onAction }: WorldProps) {
  const [title, setTitle] = useState("");
  const [url, setUrl] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const bookmarks = (snapshot.data.bookmarks as Array<Record<string, string>>) ?? [];

  async function saveBookmark(ev: React.FormEvent) {
    ev.preventDefault();
    if (!title.trim() || !url.trim()) return;
    const res = await onAction("bookmark_video", { title: title.trim(), url: url.trim() });
    if (res && typeof res.message === "string") setStatus(res.message);
    setTitle("");
    setUrl("");
  }

  return (
    <div className="grid h-full grid-cols-1 gap-3 overflow-y-auto md:grid-cols-2">
      <div className="space-y-3">
        <div className="rounded-xl border border-white/10 bg-black/60 p-3.5 text-xs">
          <p className="font-semibold uppercase tracking-wider text-slate-200">
            Browser &amp; Media Guardrails
          </p>
          <p className="mt-1.5 text-[11px] text-emerald-300">
            SSRF Private-IP Block + Prompt-Injection Shield: ACTIVE
          </p>
          <p className="mt-1 text-[11px] text-slate-400">
            Music Controls: <span className="uppercase text-amber-300">Disabled (v5.2/v5.4)</span>
          </p>
        </div>

        <form
          onSubmit={saveBookmark}
          className="space-y-2 rounded-xl border border-white/10 bg-black/60 p-3.5 text-xs"
        >
          <p className="font-semibold uppercase tracking-wider text-cyan-300">
            Save Reference Video Bookmark
          </p>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Lecture / tutorial title..."
            className="w-full rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
          />
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://..."
            className="w-full rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
          />
          <button
            type="submit"
            className="w-full rounded-lg border py-1.5 text-[11px] uppercase tracking-wider"
            style={{ borderColor: accentHex, color: accentHex }}
          >
            Bookmark Video
          </button>
          {status && <p className="text-[11px] text-emerald-300">{status}</p>}
        </form>
      </div>

      <div className="flex flex-col rounded-xl border border-white/10 bg-black/60 p-3.5 text-xs">
        <p className="mb-2 font-semibold uppercase tracking-wider text-slate-200">
          Saved Non-Music Bookmarks ({bookmarks.length})
        </p>
        <div className="flex-1 space-y-1.5 overflow-y-auto">
          {bookmarks.length === 0 ? (
            <p className="text-slate-500">No saved video bookmarks yet.</p>
          ) : (
            bookmarks.map((bm, i) => (
              <div
                key={`${bm.url}_${i}`}
                className="rounded border border-white/5 bg-black/75 px-2.5 py-2 text-[11px]"
              >
                <p className="font-medium text-white">{bm.title}</p>
                <p className="truncate text-[10px] text-cyan-300/80">{bm.url}</p>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
