"use client";

import React, { useEffect, useRef, useState } from "react";
import type { PendingApprovalDetail } from "../lib/deckTypes";

interface SecurityAirlockCardProps {
  approval: PendingApprovalDetail | null;
  pendingCount: number;
  lockdownActive: boolean;
  variant: "dock" | "modal";
  onDecide: (approvalId: string, approve: boolean) => void;
}

const HOLD_DURATION_MS = 1200;

export function SecurityAirlockCard({
  approval,
  pendingCount,
  lockdownActive,
  variant,
  onDecide,
}: SecurityAirlockCardProps) {
  const [holdPct, setHoldPct] = useState(0);
  const [holding, setHolding] = useState(false);
  const rafRef = useRef<number | null>(null);
  const startedAtRef = useRef<number>(0);
  const committedRef = useRef<boolean>(false);

  const stopHold = () => {
    setHolding(false);
    if (rafRef.current !== null) {
      window.cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (!committedRef.current) {
      setHoldPct(0);
    }
  };

  useEffect(() => {
    committedRef.current = false;
    setHoldPct(0);
    setHolding(false);
    return () => {
      if (rafRef.current !== null) window.cancelAnimationFrame(rafRef.current);
    };
  }, [approval?.approval_id]);

  function startHold() {
    if (!approval || committedRef.current) return;
    setHolding(true);
    startedAtRef.current = performance.now();

    const tick = (now: number) => {
      const elapsed = now - startedAtRef.current;
      const pct = Math.min(100, (elapsed / HOLD_DURATION_MS) * 100);
      setHoldPct(pct);

      if (pct >= 100) {
        committedRef.current = true;
        setHolding(false);
        rafRef.current = null;
        onDecide(approval.approval_id, true);
        return;
      }
      rafRef.current = window.requestAnimationFrame(tick);
    };

    rafRef.current = window.requestAnimationFrame(tick);
  }

  if (!approval) {
    if (variant === "modal") return null;
    return (
      <section className="flex h-full flex-col justify-between rounded-2xl border border-rose-500/30 bg-[#0C0508]/85 p-3 backdrop-blur-xl">
        <div className="flex items-center justify-between text-[10px] font-semibold tracking-[0.18em] text-rose-300">
          <span>SECURITY AIRLOCK</span>
          <span className="rounded border border-emerald-400/30 bg-emerald-950/40 px-1.5 py-0.5 text-[9px] text-emerald-300">
            {lockdownActive ? "LOCKDOWN" : "ARMED"}
          </span>
        </div>
        <p className="text-[11px] text-slate-400">
          {lockdownActive
            ? "Emergency Lockdown active. Outbound traffic and elevated approvals frozen."
            : "0 pending owner approvals. Destructive & external actions pause here."}
        </p>
        <div className="rounded-lg border border-white/10 bg-black/50 px-2.5 py-1.5 text-[10px] text-slate-500">
          Layer 2 HMAC Gate · Local Owner Only
        </div>
      </section>
    );
  }

  const preview = approval.exact_action_preview || {};
  const targetStr = String(
    preview.destination || preview.source || preview.path || preview.url || approval.command_id
  );

  return (
    <section
      className={`flex flex-col justify-between rounded-2xl border border-rose-500/70 bg-[#120408]/92 shadow-[0_0_32px_rgba(255,59,92,0.28)] backdrop-blur-xl ${
        variant === "modal" ? "w-[520px] max-w-[92vw] p-4" : "h-full p-3"
      }`}
      role="alertdialog"
      aria-label="Security Airlock Approval Required"
    >
      <div>
        <div className="flex items-center justify-between gap-2">
          <span className="flex items-center gap-1.5 text-[11px] font-semibold tracking-[0.18em] text-rose-400">
            <span aria-hidden="true">▲</span>
            SECURITY AIRLOCK
          </span>
          <span className="rounded border border-rose-400/40 bg-rose-950/60 px-1.5 py-0.5 text-[9px] uppercase text-rose-200">
            {approval.category} {pendingCount > 1 ? `(+${pendingCount - 1})` : ""}
          </span>
        </div>

        <div className="mt-2 space-y-0.5 text-[11px]">
          <p className="truncate text-slate-200">
            <span className="text-slate-400">Tool:</span> {approval.command_id}
          </p>
          <p className="truncate text-slate-200" title={targetStr}>
            <span className="text-slate-400">Target:</span> {targetStr}
          </p>
          <p className="truncate text-rose-200/90">{approval.summary}</p>
        </div>
      </div>

      <div className="mt-3 flex items-center gap-2">
        <button
          type="button"
          onClick={() => onDecide(approval.approval_id, false)}
          className="rounded-lg border border-white/15 bg-black/70 px-3 py-2 text-[11px] uppercase tracking-wider text-slate-300 transition hover:border-rose-400/60 hover:text-white"
        >
          Deny
        </button>

        <button
          type="button"
          onPointerDown={startHold}
          onPointerUp={stopHold}
          onPointerLeave={stopHold}
          onPointerCancel={stopHold}
          onKeyDown={(ev) => {
            if ((ev.key === " " || ev.key === "Enter") && !holding) {
              ev.preventDefault();
              startHold();
            }
          }}
          onKeyUp={(ev) => {
            if (ev.key === " " || ev.key === "Enter") {
              stopHold();
            }
          }}
          className="relative flex-1 overflow-hidden rounded-lg border border-rose-500/70 bg-rose-950/50 px-3 py-2 text-[11px] font-medium text-rose-100 select-none"
        >
          <span
            className="pointer-events-none absolute inset-y-0 left-0 transition-[width] duration-75"
            style={{
              width: `${holdPct}%`,
              background:
                holdPct > 80
                  ? "linear-gradient(90deg, rgba(255,59,92,0.55), rgba(52,211,153,0.75))"
                  : "rgba(255, 59, 92, 0.48)",
            }}
          />
          <span className="relative z-10">
            {holding ? `Holding... ${Math.round(holdPct)}%` : "Click & Hold to Approve"}
          </span>
        </button>
      </div>
    </section>
  );
}
