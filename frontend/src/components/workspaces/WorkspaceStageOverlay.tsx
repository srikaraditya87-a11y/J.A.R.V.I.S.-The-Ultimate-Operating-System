"use client";

import React, { useEffect } from "react";
import type { ChatEntry, DeckTelemetryFrame, WorkspaceSnapshot } from "../../lib/deckTypes";
import {
  CodingStudioWorkspace,
  CustomCommandsWorkspace,
  EngineeringWorkshopWorkspace,
  LiveAgentMatrixWorkspace,
  SecurityAirlockWorkspace,
  type WorkspaceActionHandler,
} from "./KernelWorkspaces";
import {
  CognitiveChatWorkspace,
  MemoryVaultWorkspace,
  ReportsWorkspace,
  ResearchWorkspace,
} from "./MindWorkspaces";

interface WorkspaceStageOverlayProps {
  slug: string;
  snapshot: WorkspaceSnapshot | null;
  loading: boolean;
  telemetry: DeckTelemetryFrame | null;
  accentHex: string;
  chatHistory: ChatEntry[];
  onCloseToStage: () => void;
  onSubmitCommand: (text: string) => void;
  onAction: WorkspaceActionHandler;
  onDecideApproval: (approvalId: string, approve: boolean) => void;
}

export function WorkspaceStageOverlay({
  slug,
  snapshot,
  loading,
  telemetry,
  accentHex,
  chatHistory,
  onCloseToStage,
  onSubmitCommand,
  onAction,
  onDecideApproval,
}: WorkspaceStageOverlayProps) {
  useEffect(() => {
    if (slug === "command_deck" || slug === "globe_3d") return;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") onCloseToStage();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onCloseToStage, slug]);

  if (slug === "command_deck" || slug === "globe_3d") {
    return null;
  }

  return (
    <div className="fixed top-28 right-88 bottom-20 left-68 z-25 flex flex-col rounded-2xl border border-cyan-400/25 bg-[#040912]/88 p-4 shadow-[0_0_40px_rgba(0,212,255,0.14)] backdrop-blur-xl">
      <div className="mb-3 flex items-center justify-between border-b border-white/10 pb-2.5">
        <div>
          <span className="text-[10px] uppercase tracking-[0.22em]" style={{ color: accentHex }}>
            {snapshot?.pillar ?? "WORKSPACE"}
          </span>
          <h2 className="text-sm font-semibold tracking-wider text-white">
            {snapshot?.title ?? slug.replaceAll("_", " ").toUpperCase()}
          </h2>
        </div>
        <button
          type="button"
          onClick={onCloseToStage}
          className="rounded-lg border border-white/15 px-3 py-1 text-[10px] uppercase tracking-wider text-slate-300 hover:border-cyan-400/60 hover:text-white"
        >
          Return to 3D Stage [Esc]
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-hidden">
        {loading || !snapshot ? (
          <p className="text-xs text-slate-400">Loading local workspace telemetry...</p>
        ) : slug === "live_agent_matrix" ? (
          <LiveAgentMatrixWorkspace
            snapshot={snapshot}
            telemetry={telemetry}
            accentHex={accentHex}
            onAction={onAction}
            onDecideApproval={onDecideApproval}
          />
        ) : slug === "custom_commands" ? (
          <CustomCommandsWorkspace
            snapshot={snapshot}
            telemetry={telemetry}
            accentHex={accentHex}
            onAction={onAction}
            onDecideApproval={onDecideApproval}
          />
        ) : slug === "engineering_workshop" ? (
          <EngineeringWorkshopWorkspace
            snapshot={snapshot}
            telemetry={telemetry}
            accentHex={accentHex}
            onAction={onAction}
            onDecideApproval={onDecideApproval}
          />
        ) : slug === "coding_studio" ? (
          <CodingStudioWorkspace
            snapshot={snapshot}
            telemetry={telemetry}
            accentHex={accentHex}
            onAction={onAction}
            onDecideApproval={onDecideApproval}
          />
        ) : slug === "security_airlock" ? (
          <SecurityAirlockWorkspace
            snapshot={snapshot}
            telemetry={telemetry}
            accentHex={accentHex}
            onAction={onAction}
            onDecideApproval={onDecideApproval}
          />
        ) : slug === "cognitive_chat" ? (
          <CognitiveChatWorkspace
            snapshot={snapshot}
            accentHex={accentHex}
            chatHistory={chatHistory}
            onSubmitCommand={onSubmitCommand}
            onAction={onAction}
          />
        ) : slug === "research" ? (
          <ResearchWorkspace
            snapshot={snapshot}
            accentHex={accentHex}
            chatHistory={chatHistory}
            onSubmitCommand={onSubmitCommand}
            onAction={onAction}
          />
        ) : slug === "memory_vault" ? (
          <MemoryVaultWorkspace
            snapshot={snapshot}
            accentHex={accentHex}
            chatHistory={chatHistory}
            onSubmitCommand={onSubmitCommand}
            onAction={onAction}
          />
        ) : slug === "reports" ? (
          <ReportsWorkspace
            snapshot={snapshot}
            accentHex={accentHex}
            chatHistory={chatHistory}
            onSubmitCommand={onSubmitCommand}
            onAction={onAction}
          />
        ) : (
          <div className="space-y-2 rounded-xl border border-white/10 bg-black/60 p-4 text-xs">
            <p className="text-slate-200">{snapshot.summary}</p>
            <pre className="overflow-x-auto text-[11px] text-slate-400">
              {JSON.stringify(snapshot.data, null, 2)}
            </pre>
          </div>
        )}
      </div>
    </div>
  );
}
