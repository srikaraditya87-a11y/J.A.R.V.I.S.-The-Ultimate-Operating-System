"use client";

import React, { useMemo, useState } from "react";
import type { DeckTelemetryFrame, PendingApprovalDetail, WorkspaceSnapshot } from "../../lib/deckTypes";
import { SecurityAirlockCard } from "../SecurityAirlockCard";

export interface WorkspaceActionHandler {
  (action: string, payload?: Record<string, unknown>): Promise<Record<string, unknown> | null>;
}

interface KernelProps {
  snapshot: WorkspaceSnapshot;
  telemetry: DeckTelemetryFrame | null;
  accentHex: string;
  onAction: WorkspaceActionHandler;
  onDecideApproval: (approvalId: string, approve: boolean) => void;
}

export function LiveAgentMatrixWorkspace({ snapshot, accentHex }: KernelProps) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const agents = (snapshot.data.agents as Array<Record<string, unknown>>) ?? [];

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return agents;
    return agents.filter(
      (a) =>
        String(a.display_name).toLowerCase().includes(q) ||
        String(a.role).toLowerCase().includes(q)
    );
  }, [agents, query]);

  return (
    <div className="flex h-full flex-col gap-3">
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-slate-300">{snapshot.summary}</p>
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Filter 25 agents..."
          className="w-56 rounded-lg border border-white/15 bg-black/70 px-3 py-1.5 text-xs text-white focus:border-cyan-400/60 focus:outline-none"
        />
      </div>

      <div className="grid flex-1 grid-cols-1 gap-2 overflow-y-auto pr-1 md:grid-cols-2">
        {filtered.map((a) => {
          const id = String(a.agent_id);
          const subs = (a.subagents as Array<Record<string, string>>) ?? [];
          const isOpen = expandedId === id;
          return (
            <div key={id} className="rounded-xl border border-white/10 bg-black/60 p-3 text-xs">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="font-semibold text-white">
                    {String(a.index).padStart(2, "0")} · {String(a.display_name)}
                  </p>
                  <p className="mt-0.5 text-[11px] text-slate-400">{String(a.role)}</p>
                </div>
                <span
                  className="shrink-0 rounded border px-1.5 py-0.5 text-[9px] uppercase"
                  style={{ borderColor: `${accentHex}55`, color: accentHex }}
                >
                  {String(a.default_routing)}
                </span>
              </div>

              <button
                type="button"
                onClick={() => setExpandedId(isOpen ? null : id)}
                className="mt-2 text-[10px] uppercase tracking-wider text-cyan-300 hover:underline"
              >
                {isOpen ? "Hide" : "Inspect"} {subs.length} subagents
              </button>

              {isOpen && (
                <ul className="mt-2 space-y-1 border-t border-white/10 pt-2 text-[11px] text-slate-300">
                  {subs.map((s) => (
                    <li key={s.subagent_id}>
                      <span className="text-cyan-300">{s.name}:</span> {s.role}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function CustomCommandsWorkspace({ snapshot, accentHex, onAction }: KernelProps) {
  const [search, setSearch] = useState("");
  const [lastResult, setLastResult] = useState<string | null>(null);
  const macros = (snapshot.data.macros as Array<Record<string, unknown>>) ?? [];

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return macros;
    return macros.filter(
      (m) =>
        String(m.name).toLowerCase().includes(q) ||
        String(m.category).toLowerCase().includes(q) ||
        String((m.triggers as string[])?.join(" ")).toLowerCase().includes(q)
    );
  }, [macros, search]);

  async function runMacro(trigger: string) {
    const res = await onAction("run_macro", { trigger_text: trigger, speak_response: false });
    if (res && typeof res.message === "string") {
      setLastResult(res.message);
    }
  }

  return (
    <div className="flex h-full flex-col gap-3">
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-slate-300">{snapshot.summary}</p>
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search 30 voice macros..."
          className="w-60 rounded-lg border border-white/15 bg-black/70 px-3 py-1.5 text-xs text-white focus:border-cyan-400/60 focus:outline-none"
        />
      </div>

      {lastResult && (
        <div className="rounded-lg border border-cyan-400/30 bg-cyan-950/20 px-3 py-2 text-xs text-cyan-200">
          {lastResult}
        </div>
      )}

      <div className="grid flex-1 grid-cols-1 gap-2 overflow-y-auto pr-1 md:grid-cols-2">
        {filtered.map((m) => {
          const triggers = (m.triggers as string[]) ?? [];
          const primaryTrigger = triggers[0] ?? "";
          const hasSlot = primaryTrigger.includes("{");
          const approval = m.approval_category as string | null;
          return (
            <div
              key={String(m.command_id)}
              className="flex flex-col justify-between rounded-xl border border-white/10 bg-black/60 p-3 text-xs"
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-white">{String(m.name)}</span>
                  <span className="rounded border border-white/15 px-1.5 py-0.5 text-[9px] uppercase text-slate-400">
                    {String(m.category)}
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-slate-400">{String(m.description)}</p>
                <p className="mt-1.5 text-[10px] text-cyan-300">&ldquo;{primaryTrigger}&rdquo;</p>
              </div>

              <div className="mt-2.5 flex items-center justify-between">
                {approval ? (
                  <span className="text-[10px] uppercase text-rose-300">Airlock: {approval}</span>
                ) : (
                  <span className="text-[10px] text-emerald-300">Direct local</span>
                )}
                {!hasSlot && (
                  <button
                    type="button"
                    onClick={() => void runMacro(primaryTrigger)}
                    className="rounded border px-2.5 py-1 text-[10px] uppercase tracking-wider hover:bg-white/5"
                    style={{ borderColor: `${accentHex}66`, color: accentHex }}
                  >
                    Trigger
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function EngineeringWorkshopWorkspace({ accentHex, onAction }: KernelProps) {
  const [turns, setTurns] = useState("100");
  const [deltaFlux, setDeltaFlux] = useState("0.02");
  const [deltaT, setDeltaT] = useState("0.1");
  const [voltage, setVoltage] = useState("12");
  const [resistors, setResistors] = useState("100, 220");
  const [topology, setTopology] = useState<"series" | "parallel">("series");
  const [output, setOutput] = useState<Record<string, unknown> | null>(null);

  async function runFaraday(ev: React.FormEvent) {
    ev.preventDefault();
    const res = await onAction("physics_faraday", {
      turns: Number(turns),
      delta_flux_wb: Number(deltaFlux),
      delta_t_s: Number(deltaT),
    });
    setOutput(res);
  }

  async function runCircuit(ev: React.FormEvent) {
    ev.preventDefault();
    const vals = resistors
      .split(",")
      .map((s) => Number(s.trim()))
      .filter((n) => Number.isFinite(n) && n > 0);
    const res = await onAction("electronics_circuit", {
      voltage_v: Number(voltage),
      resistors_ohm: vals.length > 0 ? vals : [100],
      topology,
    });
    setOutput(res);
  }

  return (
    <div className="grid h-full grid-cols-1 gap-3 overflow-y-auto md:grid-cols-2">
      <form
        onSubmit={runFaraday}
        className="space-y-2.5 rounded-xl border border-white/10 bg-black/60 p-3.5 text-xs"
      >
        <p className="font-semibold uppercase tracking-wider text-cyan-300">
          Faraday Electromagnetic Induction
        </p>
        <label className="block text-[11px] text-slate-400">
          Coil Turns (N)
          <input
            value={turns}
            onChange={(e) => setTurns(e.target.value)}
            className="mt-1 w-full rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
          />
        </label>
        <label className="block text-[11px] text-slate-400">
          Flux Change (Wb)
          <input
            value={deltaFlux}
            onChange={(e) => setDeltaFlux(e.target.value)}
            className="mt-1 w-full rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
          />
        </label>
        <label className="block text-[11px] text-slate-400">
          Time Interval (s)
          <input
            value={deltaT}
            onChange={(e) => setDeltaT(e.target.value)}
            className="mt-1 w-full rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
          />
        </label>
        <button
          type="submit"
          className="w-full rounded-lg border py-1.5 text-[11px] uppercase tracking-wider"
          style={{ borderColor: accentHex, color: accentHex }}
        >
          Compute Induced EMF
        </button>
      </form>

      <form
        onSubmit={runCircuit}
        className="space-y-2.5 rounded-xl border border-white/10 bg-black/60 p-3.5 text-xs"
      >
        <p className="font-semibold uppercase tracking-wider text-cyan-300">
          Ohm&apos;s Law Circuit Solver
        </p>
        <label className="block text-[11px] text-slate-400">
          Voltage (V)
          <input
            value={voltage}
            onChange={(e) => setVoltage(e.target.value)}
            className="mt-1 w-full rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
          />
        </label>
        <label className="block text-[11px] text-slate-400">
          Resistors (Ohm, comma-separated)
          <input
            value={resistors}
            onChange={(e) => setResistors(e.target.value)}
            className="mt-1 w-full rounded border border-white/15 bg-black px-2.5 py-1.5 text-white"
          />
        </label>
        <div className="flex gap-2">
          {(["series", "parallel"] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              onClick={() => setTopology(mode)}
              className="flex-1 rounded border py-1 text-[11px] uppercase"
              style={{
                borderColor: topology === mode ? accentHex : "rgba(255,255,255,0.12)",
                color: topology === mode ? accentHex : "#94A3B8",
              }}
            >
              {mode}
            </button>
          ))}
        </div>
        <button
          type="submit"
          className="w-full rounded-lg border py-1.5 text-[11px] uppercase tracking-wider"
          style={{ borderColor: accentHex, color: accentHex }}
        >
          Solve Circuit
        </button>
      </form>

      {output && (
        <pre className="col-span-full overflow-x-auto rounded-xl border border-cyan-400/30 bg-black/80 p-3 text-[11px] text-cyan-200">
          {JSON.stringify(output.data ?? output, null, 2)}
        </pre>
      )}
    </div>
  );
}

export function CodingStudioWorkspace({ accentHex, onAction }: KernelProps) {
  const [sourceCode, setSourceCode] = useState(
    "def compute(x):\n    try:\n        return eval(x)\n    except:\n        return None\n"
  );
  const [auditResult, setAuditResult] = useState<Record<string, unknown> | null>(null);

  async function runAudit() {
    const res = await onAction("ast_review", { source_code: sourceCode });
    setAuditResult(res);
  }

  const findings =
    ((auditResult?.data as Record<string, unknown> | undefined)?.data as Record<string, unknown> | undefined)
      ?.findings as Array<Record<string, unknown>> | undefined;

  return (
    <div className="flex h-full flex-col gap-3">
      <textarea
        value={sourceCode}
        onChange={(e) => setSourceCode(e.target.value)}
        rows={7}
        className="w-full rounded-xl border border-white/15 bg-black/80 p-3 font-mono text-xs text-cyan-100 focus:border-cyan-400/60 focus:outline-none"
        placeholder="Paste Python source code for static AST blind-spot audit..."
      />
      <div className="flex items-center justify-between">
        <span className="text-[11px] text-slate-400">
          Checks: syntax errors, hardcoded secrets, eval/exec, bare except
        </span>
        <button
          type="button"
          onClick={() => void runAudit()}
          className="rounded-lg border px-4 py-1.5 text-xs uppercase tracking-wider"
          style={{ borderColor: accentHex, color: accentHex }}
        >
          Run AST Audit
        </button>
      </div>

      {findings && (
        <div className="flex-1 space-y-1.5 overflow-y-auto">
          {findings.length === 0 ? (
            <p className="rounded-lg border border-emerald-400/30 bg-emerald-950/30 p-3 text-xs text-emerald-300">
              Clean AST scan — 0 blind spots detected.
            </p>
          ) : (
            findings.map((f, idx) => (
              <div
                key={idx}
                className="rounded-lg border border-rose-500/40 bg-rose-950/25 p-2.5 text-xs"
              >
                <span className="font-semibold uppercase text-rose-300">
                  [{String(f.severity)}] {String(f.rule)}
                </span>
                {f.line != null && <span className="ml-2 text-slate-400">line {String(f.line)}</span>}
                <p className="mt-1 text-slate-200">{String(f.message)}</p>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}

export function SecurityAirlockWorkspace({
  snapshot,
  telemetry,
  onAction,
  onDecideApproval,
}: KernelProps) {
  const pending = (snapshot.data.pending_approvals as PendingApprovalDetail[]) ?? [];
  const audits = (snapshot.data.recent_audit_events as Array<Record<string, unknown>>) ?? [];
  const lockdown = Boolean(snapshot.data.lockdown_active || telemetry?.lockdown_active);

  return (
    <div className="grid h-full grid-cols-1 gap-3 overflow-y-auto md:grid-cols-2">
      <div className="space-y-3">
        <div className="rounded-xl border border-white/10 bg-black/60 p-3.5 text-xs">
          <p className="font-semibold uppercase tracking-wider text-slate-200">
            Local Vault & Perimeter
          </p>
          <p className="mt-1 text-[11px] text-emerald-300">
            Vault: {String(snapshot.data.cipher_suite ?? "AES-256-GCM")} (Healthy)
          </p>
          <p className="mt-0.5 text-[11px] text-slate-400">
            Denied Events: {String(snapshot.data.denied_count ?? 0)}
          </p>
          <button
            type="button"
            disabled={lockdown}
            onClick={() =>
              void onAction("activate_lockdown", {
                reason: "Manual Emergency Lockdown triggered from Security Airlock workspace.",
              })
            }
            className="mt-3 w-full rounded-lg border border-rose-500/70 bg-rose-950/40 py-2 text-[11px] font-semibold uppercase tracking-wider text-rose-200 disabled:opacity-50"
          >
            {lockdown ? "Emergency Lockdown Active" : "Protect the Core (Activate Lockdown)"}
          </button>
        </div>

        <SecurityAirlockCard
          approval={pending[0] ?? null}
          pendingCount={pending.length}
          lockdownActive={lockdown}
          variant="dock"
          onDecide={onDecideApproval}
        />
      </div>

      <div className="flex flex-col rounded-xl border border-white/10 bg-black/60 p-3.5 text-xs">
        <p className="mb-2 font-semibold uppercase tracking-wider text-slate-200">
          Immutable Audit Trail
        </p>
        <div className="flex-1 space-y-1.5 overflow-y-auto">
          {audits.map((ev, i) => (
            <div
              key={String(ev.event_id ?? i)}
              className="rounded border border-white/5 bg-black/70 px-2.5 py-1.5 text-[11px]"
            >
              <div className="flex justify-between">
                <span className="text-slate-200">{String(ev.action)}</span>
                <span
                  className={
                    ev.outcome === "denied"
                      ? "text-rose-400"
                      : ev.outcome === "failed"
                        ? "text-amber-300"
                        : "text-emerald-300"
                  }
                >
                  {String(ev.outcome)}
                </span>
              </div>
              <p className="truncate text-[10px] text-slate-500">{String(ev.resource)}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
