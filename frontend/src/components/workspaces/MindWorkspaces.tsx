"use client";

import React, { useState } from "react";
import type { ChatEntry, WorkspaceSnapshot } from "../../lib/deckTypes";
import type { WorkspaceActionHandler } from "./KernelWorkspaces";

interface MindProps {
  snapshot: WorkspaceSnapshot;
  accentHex: string;
  chatHistory: ChatEntry[];
  onSubmitCommand: (text: string) => void;
  onAction: WorkspaceActionHandler;
}

export function CognitiveChatWorkspace({
  snapshot,
  accentHex,
  chatHistory,
  onSubmitCommand,
}: MindProps) {
  const [text, setText] = useState("");

  function send(ev: React.FormEvent) {
    ev.preventDefault();
    const cleaned = text.trim();
    if (!cleaned) return;
    setText("");
    onSubmitCommand(cleaned);
  }

  return (
    <div className="flex h-full flex-col gap-3">
      <p className="text-xs text-slate-400">{snapshot.summary}</p>
      <div className="flex-1 space-y-2 overflow-y-auto rounded-xl border border-white/10 bg-black/60 p-3.5 text-xs">
        {chatHistory.length === 0 ? (
          <p className="text-slate-400">
            J.A.R.V.I.S.: Ready, sir. Ask a question, invoke a voice macro, or paste a problem.
          </p>
        ) : (
          chatHistory.map((m) => (
            <div
              key={m.id}
              className={`rounded-lg border p-2.5 ${
                m.role === "jarvis"
                  ? "border-cyan-400/25 bg-cyan-950/15 text-slate-100"
                  : "border-white/10 bg-white/[0.03] text-slate-200"
              }`}
            >
              <span
                className="text-[10px] font-semibold uppercase tracking-wider"
                style={{ color: m.role === "jarvis" ? accentHex : "#94A3B8" }}
              >
                {m.role === "jarvis" ? "J.A.R.V.I.S." : "You"}
              </span>
              <p className="mt-1">{m.text}</p>
            </div>
          ))
        )}
      </div>
      <form onSubmit={send} className="flex gap-2">
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Message J.A.R.V.I.S...."
          className="flex-1 rounded-xl border border-white/15 bg-black/80 px-3.5 py-2 text-xs text-white focus:border-cyan-400/60 focus:outline-none"
        />
        <button
          type="submit"
          className="rounded-xl border px-4 py-2 text-xs uppercase tracking-wider"
          style={{ borderColor: accentHex, color: accentHex }}
        >
          Send
        </button>
      </form>
    </div>
  );
}

export function ResearchWorkspace({ snapshot, accentHex, onAction }: MindProps) {
  const [topic, setTopic] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const jobs = (snapshot.data.overnight_jobs as Array<Record<string, unknown>>) ?? [];

  async function queueJob(ev: React.FormEvent) {
    ev.preventDefault();
    const cleaned = topic.trim();
    if (!cleaned) return;
    setTopic("");
    const res = await onAction("queue_overnight", { topic: cleaned, briefing_time_local: "08:00" });
    if (res && typeof res.message === "string") setStatusMsg(res.message);
  }

  return (
    <div className="flex h-full flex-col gap-3">
      <p className="text-xs text-slate-400">{String(snapshot.data.citation_policy ?? "")}</p>

      <form onSubmit={queueJob} className="flex gap-2">
        <input
          value={topic}
          onChange={(e) => setTopic(e.target.value)}
          placeholder="Queue an overnight research topic for the 08:00 AM briefing..."
          className="flex-1 rounded-xl border border-white/15 bg-black/80 px-3.5 py-2 text-xs text-white focus:border-cyan-400/60 focus:outline-none"
        />
        <button
          type="submit"
          className="rounded-xl border px-4 py-2 text-xs uppercase tracking-wider"
          style={{ borderColor: accentHex, color: accentHex }}
        >
          Queue Overnight
        </button>
      </form>

      {statusMsg && (
        <p className="rounded-lg border border-cyan-400/30 bg-cyan-950/20 px-3 py-1.5 text-xs text-cyan-200">
          {statusMsg}
        </p>
      )}

      <div className="flex-1 space-y-2 overflow-y-auto">
        {jobs.length === 0 ? (
          <p className="text-xs text-slate-500">No overnight research jobs queued yet.</p>
        ) : (
          jobs.map((job) => (
            <div
              key={String(job.task_id)}
              className="rounded-xl border border-white/10 bg-black/60 p-3 text-xs"
            >
              <div className="flex items-center justify-between">
                <span className="font-semibold text-white">{String(job.request_text)}</span>
                <span className="rounded border border-cyan-400/40 px-2 py-0.5 text-[10px] uppercase text-cyan-300">
                  {String(job.state)}
                </span>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}

export function MemoryVaultWorkspace({ snapshot, accentHex, onAction }: MindProps) {
  const [ideaTitle, setIdeaTitle] = useState("");
  const [ideaBody, setIdeaBody] = useState("");
  const ideas = (snapshot.data.ideas as Array<Record<string, unknown>>) ?? [];
  const memories = (snapshot.data.memories as Array<Record<string, unknown>>) ?? [];

  async function saveIdea(ev: React.FormEvent) {
    ev.preventDefault();
    if (!ideaTitle.trim()) return;
    await onAction("capture_idea", { title: ideaTitle.trim(), body: ideaBody.trim(), priority: 4 });
    setIdeaTitle("");
    setIdeaBody("");
  }

  return (
    <div className="grid h-full grid-cols-1 gap-3 overflow-y-auto md:grid-cols-2">
      <div className="flex flex-col gap-2.5">
        <form
          onSubmit={saveIdea}
          className="space-y-2 rounded-xl border border-white/10 bg-black/60 p-3 text-xs"
        >
          <p className="font-semibold uppercase tracking-wider text-cyan-300">Idea Capture Bank</p>
          <input
            value={ideaTitle}
            onChange={(e) => setIdeaTitle(e.target.value)}
            placeholder="Idea title..."
            className="w-full rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
          />
          <textarea
            value={ideaBody}
            onChange={(e) => setIdeaBody(e.target.value)}
            rows={2}
            placeholder="Details or project link..."
            className="w-full rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
          />
          <button
            type="submit"
            className="w-full rounded-lg border py-1.5 text-[11px] uppercase tracking-wider"
            style={{ borderColor: accentHex, color: accentHex }}
          >
            Capture Idea
          </button>
        </form>

        <div className="flex-1 space-y-1.5 overflow-y-auto">
          {ideas.map((idea) => (
            <div
              key={String(idea.idea_id)}
              className="rounded-lg border border-white/10 bg-black/60 p-2.5 text-xs"
            >
              <p className="font-semibold text-white">{String(idea.title)}</p>
              <p className="mt-0.5 text-[11px] text-slate-400">{String(idea.body ?? "")}</p>
            </div>
          ))}
        </div>
      </div>

      <div className="flex flex-col rounded-xl border border-white/10 bg-black/60 p-3 text-xs">
        <p className="mb-2 font-semibold uppercase tracking-wider text-slate-200">
          5-Layer Memory Records ({memories.length})
        </p>
        <div className="flex-1 space-y-1.5 overflow-y-auto">
          {memories.map((m) => (
            <div
              key={String(m.memory_id)}
              className="rounded border border-white/5 bg-black/75 p-2 text-[11px]"
            >
              <div className="flex justify-between">
                <span className="font-medium text-white">{String(m.title)}</span>
                <span className="text-[9px] uppercase text-cyan-300">{String(m.layer)}</span>
              </div>
              <p className="mt-0.5 truncate text-slate-400">
                {m.is_sensitive ? "[Encrypted in CredentialVault]" : String(m.content)}
              </p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function ReportsWorkspace({ snapshot }: MindProps) {
  const reports = (snapshot.data.reports as Array<Record<string, unknown>>) ?? [];
  return (
    <div className="flex h-full flex-col gap-2.5 overflow-y-auto">
      <p className="text-xs text-slate-400">{snapshot.summary}</p>
      {reports.length === 0 ? (
        <p className="rounded-xl border border-white/10 bg-black/60 p-4 text-xs text-slate-500">
          No archived reports yet. Run a Research or Archive Project command to populate this vault.
        </p>
      ) : (
        reports.map((r) => (
          <div
            key={String(r.memory_id)}
            className="rounded-xl border border-white/10 bg-black/60 p-3.5 text-xs"
          >
            <p className="font-semibold text-white">{String(r.title)}</p>
            <p className="mt-1 text-[11px] text-slate-300">{String(r.content)}</p>
          </div>
        ))
      )}
    </div>
  );
}
