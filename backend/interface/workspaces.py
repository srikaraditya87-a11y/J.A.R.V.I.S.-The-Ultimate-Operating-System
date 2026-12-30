from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
import re
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from jarvis_contracts import (
    AgentDomain,
    ApprovalCategory,
    ConversationMode,
    MemoryLayer,
    VoiceProvider,
)

from backend.agents import AgentRuntime
from backend.commands import VoiceMacroMatcher
from backend.orchestrator import PersonalityEngine, ProactiveCircumstanceEngine
from backend.security import SecurityRuntime
from backend.storage import StorageContainer
from backend.voice import AmbientAudioRingBuffer, VoicePipelineCoordinator, VoiceTTSRouter

from .models import FeedWidgetStatus

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class WorkspaceSnapshot(BaseModel):
    """Live backend payload powering each of the 17 Command Deck workspaces."""

    model_config = ConfigDict(frozen=True)

    slug: str
    title: str
    pillar: str
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    actions_available: tuple[str, ...] = ()
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


_WORKSPACE_META: dict[str, tuple[str, str]] = {
    "command_deck": ("Command Deck", "KERNEL"),
    "cognitive_chat": ("Cognitive Chat", "MIND"),
    "live_agent_matrix": ("Live Agent Matrix", "KERNEL"),
    "globe_3d": ("3D Globe", "WORLD"),
    "news": ("Global & India News", "WORLD"),
    "markets": ("Global & Indian Markets", "WORLD"),
    "research": ("Research Intelligence", "MIND"),
    "memory_vault": ("Memory Vault & Idea Bank", "MIND"),
    "custom_commands": ("Custom Commands & Voice Macros", "KERNEL"),
    "reports": ("Research Reports & Archives", "MIND"),
    "comms_calendar": ("Comms & Calendar", "LIFE"),
    "web_media": ("Web & Non-Music Media", "WORLD"),
    "engineering_workshop": ("Engineering Workshop", "KERNEL"),
    "coding_studio": ("Coding Studio (AST Auditor)", "KERNEL"),
    "sports_live": ("Universal Live Sports", "WORLD"),
    "security_airlock": ("Security Airlock & Perimeter", "KERNEL"),
    "settings": ("System & Voice Settings", "LIFE"),
}


class WorkspaceDataService:
    """Layer 6 data and interactive action service across all 17 HUD workspaces."""

    def __init__(
        self,
        *,
        storage: StorageContainer,
        security: SecurityRuntime,
        agents: AgentRuntime | None = None,
        personality: PersonalityEngine | None = None,
        voice_pipeline: VoicePipelineCoordinator | None = None,
        ambient_buffer: AmbientAudioRingBuffer | None = None,
        circumstance_engine: ProactiveCircumstanceEngine | None = None,
        tts: VoiceTTSRouter | None = None,
        macro_matcher: VoiceMacroMatcher | None = None,
    ) -> None:
        self._storage = storage
        self._security = security
        self._agents = agents
        self._personality = personality
        self._voice_pipeline = voice_pipeline
        self._ambient_buffer = ambient_buffer
        self._circumstance = circumstance_engine
        self._tts = tts
        self._macros = macro_matcher or VoiceMacroMatcher.from_yaml()

    async def get_snapshot(
        self,
        slug: str,
        *,
        feed_widgets: dict[str, FeedWidgetStatus] | None = None,
    ) -> WorkspaceSnapshot:
        cleaned = slug.strip().lower()
        if cleaned not in _WORKSPACE_META:
            raise ValueError(f"Unknown workspace slug '{slug}'.")
        title, pillar = _WORKSPACE_META[cleaned]
        widgets = feed_widgets or {}

        if cleaned == "live_agent_matrix":
            return await self._snapshot_agent_matrix(title, pillar)
        if cleaned == "custom_commands":
            return self._snapshot_custom_commands(title, pillar)
        if cleaned == "engineering_workshop":
            return self._snapshot_engineering(title, pillar)
        if cleaned == "coding_studio":
            return self._snapshot_coding(title, pillar)
        if cleaned == "security_airlock":
            return await self._snapshot_security_airlock(title, pillar)

        if cleaned == "cognitive_chat":
            return await self._snapshot_cognitive_chat(title, pillar)
        if cleaned == "research":
            return await self._snapshot_research(title, pillar)
        if cleaned == "memory_vault":
            return await self._snapshot_memory_vault(title, pillar)
        if cleaned == "reports":
            return await self._snapshot_reports(title, pillar)

        if cleaned == "news":
            return self._snapshot_news(title, pillar, widgets.get("news_global"))
        if cleaned == "markets":
            return await self._snapshot_markets(title, pillar, widgets.get("markets_universal"))
        if cleaned == "sports_live":
            return self._snapshot_sports(title, pillar, widgets.get("sports_universal"))
        if cleaned == "web_media":
            return await self._snapshot_web_media(title, pillar)

        if cleaned == "comms_calendar":
            return await self._snapshot_comms_calendar(title, pillar)
        if cleaned == "settings":
            return await self._snapshot_settings(title, pillar)

        return WorkspaceSnapshot(
            slug=cleaned,
            title=title,
            pillar=pillar,
            summary=f"3D spatial stage active ({title}).",
            data={"stage_view": cleaned},
            actions_available=(),
        )

    async def execute_action(
        self,
        slug: str,
        action: str,
        payload: dict[str, Any],
        *,
        actor: str = "local_owner",
    ) -> dict[str, Any]:
        """Executes typed interactive actions across KERNEL, MIND, WORLD, and LIFE workspaces."""
        ws = slug.strip().lower()
        act = action.strip().lower()

        if ws == "memory_vault":
            if act == "capture_idea":
                return await self._run_agent(
                    AgentDomain.MEMORY,
                    f"Capture idea: {payload.get('title', 'Untitled')}",
                    {
                        "action": "capture_idea",
                        "title": str(payload["title"]).strip(),
                        "body": str(payload.get("body", "")).strip(),
                        "domain_tags": list(payload.get("domain_tags", [])),
                        "related_project": payload.get("related_project"),
                        "priority": int(payload.get("priority", 3)),
                    },
                )
            if act == "store_memory":
                return await self._run_agent(
                    AgentDomain.MEMORY,
                    str(payload.get("title", "Saved Note")),
                    {
                        "action": "store_memory",
                        "layer": str(payload.get("layer", MemoryLayer.KNOWLEDGE.value)),
                        "title": str(payload.get("title", "Saved Note")).strip(),
                        "content": str(payload.get("content", "")).strip(),
                        "tags": list(payload.get("tags", [])),
                        "user_approved": True,
                        "is_sensitive": bool(payload.get("is_sensitive", False)),
                    },
                )
            if act == "search_memories":
                return await self._run_agent(
                    AgentDomain.MEMORY,
                    f"Search memory: {payload.get('query', '')}",
                    {
                        "action": "search",
                        "query": str(payload.get("query", "")).strip(),
                        "limit": int(payload.get("limit", 15)),
                    },
                )

        if ws == "coding_studio":
            if act == "ast_review":
                return await self._run_agent(
                    AgentDomain.CODING,
                    "AST static blind-spot review",
                    {"action": "review", "source_code": str(payload.get("source_code", ""))},
                )
            if act == "test_plan":
                return await self._run_agent(
                    AgentDomain.CODING,
                    "Generate AST unit test targets",
                    {"action": "test_plan", "source_code": str(payload.get("source_code", ""))},
                )
            if act == "debug_traceback":
                return await self._run_agent(
                    AgentDomain.CODING,
                    "Isolate traceback root cause",
                    {"action": "debug", "traceback": str(payload.get("traceback", ""))},
                )

        if ws == "engineering_workshop":
            if act == "physics_faraday":
                return await self._run_agent(
                    AgentDomain.ENGINEERING,
                    "Compute Faraday electromagnetic induction",
                    {
                        "action": "physics",
                        "physics_model": "faraday_induction",
                        "turns": int(payload.get("turns", 100)),
                        "delta_flux_wb": float(payload.get("delta_flux_wb", 0.02)),
                        "delta_t_s": float(payload.get("delta_t_s", 0.1)),
                    },
                )
            if act == "electronics_circuit":
                raw_res = payload.get("resistors_ohm", [100.0])
                return await self._run_agent(
                    AgentDomain.ENGINEERING,
                    "Solve Ohm's law circuit",
                    {
                        "action": "electronics",
                        "voltage_v": float(payload.get("voltage_v", 5.0)),
                        "resistors_ohm": [float(r) for r in raw_res],
                        "topology": str(payload.get("topology", "series")),
                    },
                )
            if act == "cad_explode":
                return await self._run_agent(
                    AgentDomain.ENGINEERING,
                    "Build conceptual exploded CAD assembly",
                    {
                        "action": "cad",
                        "components": list(payload.get("components", ["frame", "coil", "sensor"])),
                        "explode_factor": float(payload.get("explode_factor", 1.5)),
                    },
                )

        if ws == "research":
            if act == "queue_overnight":
                topic = str(payload.get("topic", "")).strip()
                if not topic:
                    raise ValueError("Overnight research requires a non-empty topic.")
                return await self._run_agent(
                    AgentDomain.RESEARCH,
                    f"Queue overnight research: {topic}",
                    {
                        "overnight": True,
                        "topic": topic,
                        "focus_questions": list(payload.get("focus_questions", [])),
                        "briefing_time_local": str(payload.get("briefing_time_local", "08:00")),
                    },
                )

        if ws == "custom_commands":
            if act == "run_macro":
                trigger_text = str(payload.get("trigger_text", "")).strip()
                if not trigger_text:
                    raise ValueError("trigger_text is required to run a voice macro.")
                if self._voice_pipeline is None:
                    raise RuntimeError("VoicePipelineCoordinator is not wired.")
                outcome = await self._voice_pipeline.handle_utterance(
                    trigger_text, speak_response=bool(payload.get("speak_response", False))
                )
                return {
                    "succeeded": True,
                    "summary": outcome.response_text or "Macro executed.",
                    "data": outcome.model_dump(mode="json"),
                }

        if ws == "security_airlock":
            if act == "threat_sweep":
                return await self._run_agent(
                    AgentDomain.SECURITY_PRIVACY,
                    "Run local security perimeter sweep",
                    {"action": "perimeter"},
                )
            if act == "activate_lockdown":
                if actor != "local_owner":
                    raise PermissionError("Only local_owner may activate Emergency Lockdown.")
                reason = str(payload.get("reason", "Activated via Security Airlock workspace."))
                state = await self._security.lockdown.activate(actor=actor, reason=reason)
                if self._ambient_buffer is not None:
                    self._ambient_buffer.purge("emergency_lockdown")
                return {
                    "succeeded": True,
                    "summary": "Emergency Lockdown activated; outbound traffic frozen & ambient RAM purged.",
                    "data": state.model_dump(mode="json"),
                }

        if ws == "markets":
            if act == "log_expense":
                return await self._run_agent(
                    AgentDomain.FINANCE,
                    f"Log expense: {payload.get('description', 'Expense')}",
                    {
                        "action": "log_expense",
                        "amount": payload["amount"],
                        "currency": str(payload.get("currency", "INR")).upper(),
                        "category": str(payload.get("category", "general")).lower(),
                        "description": str(payload.get("description", "Logged expense")).strip(),
                        "payment_method": payload.get("payment_method", "UPI"),
                        "logged_via": str(payload.get("logged_via", "workspace_ui")),
                    },
                )
            if act == "evaluate_alerts":
                return await self._run_agent(
                    AgentDomain.FINANCE,
                    "Evaluate market price alerts",
                    {
                        "quotes": list(payload.get("quotes", [])),
                        "threshold_pct": float(payload.get("threshold_pct", 3.0)),
                    },
                )
            if act == "attempt_trade":
                return await self._run_agent(
                    AgentDomain.FINANCE,
                    str(payload.get("instruction", "Execute trade order")),
                    {"action": "execute_trade", "autonomous_transaction": True},
                )

        if ws == "news":
            if act == "digest":
                return await self._run_agent(
                    AgentDomain.NEWS,
                    str(payload.get("topic", "Global and India news digest")),
                    {
                        "topic": str(payload.get("topic", "")),
                        "articles": list(payload.get("articles", [])),
                    },
                )

        if ws == "sports_live":
            if act == "track_sport":
                return await self._run_agent(
                    AgentDomain.SPORTS,
                    f"Track live {payload.get('sport', 'all')} fixtures",
                    {
                        "sport": str(payload.get("sport", "all")).lower(),
                        "matches": list(payload.get("matches", [])),
                    },
                )

        if ws == "web_media":
            if act == "bookmark_video":
                title_val = str(payload.get("title", "")).strip()
                url_val = str(payload.get("url", "")).strip()
                if not title_val or not url_val:
                    raise ValueError("Both 'title' and 'url' are required to bookmark a video.")
                return await self._run_agent(
                    AgentDomain.MEDIA_UTILITIES,
                    f"Bookmark video: {title_val}",
                    {"action": "bookmark", "title": title_val, "url": url_val},
                )
            if act == "video_query":
                query_text = str(payload.get("query", "")).strip()
                if not query_text:
                    raise ValueError("Video search query must be non-empty.")
                return await self._run_agent(
                    AgentDomain.MEDIA_UTILITIES,
                    query_text,
                    {
                        "action": "video",
                        "query": query_text,
                        "media_type": payload.get("media_type"),
                    },
                )

        if ws == "comms_calendar":
            if act == "add_event":
                title_val = str(payload.get("title", "")).strip()
                starts_at = str(payload.get("starts_at", "")).strip()
                if not title_val or not starts_at:
                    raise ValueError("Both 'title' and 'starts_at' are required for calendar events.")
                return await self._run_agent(
                    AgentDomain.SCHEDULER,
                    f"Schedule event: {title_val}",
                    {
                        "action": "add_event",
                        "title": title_val,
                        "starts_at": starts_at,
                        "timezone": str(payload.get("timezone", "Asia/Kolkata")),
                    },
                )
            if act == "add_reminder":
                msg = str(payload.get("message", "")).strip()
                if not msg:
                    raise ValueError("Reminder 'message' is required.")
                return await self._run_agent(
                    AgentDomain.SCHEDULER,
                    f"Add reminder: {msg}",
                    {
                        "action": "add_reminder",
                        "message": msg,
                        "due_at": str(payload.get("due_at", "")),
                    },
                )
            if act == "draft_message":
                return await self._run_agent(
                    AgentDomain.COMMUNICATIONS,
                    f"Draft message to {payload.get('recipient', 'recipient')}",
                    {
                        "action": "draft",
                        "recipient": str(payload.get("recipient", "")).strip(),
                        "subject": str(payload.get("subject", "")).strip(),
                        "body": str(payload.get("body", "")).strip(),
                        "channel": str(payload.get("channel", "email")),
                    },
                )
            if act == "send_message":
                recipient = str(payload.get("recipient", "")).strip()
                body_text = str(payload.get("body", "")).strip()
                if not recipient or not body_text:
                    raise ValueError("Outbound message requires 'recipient' and 'body'.")
                channel = str(payload.get("channel", "email"))
                subject = str(payload.get("subject", "")).strip()
                apv = await self._security.approvals.request_approval(
                    category=ApprovalCategory.SEND_MESSAGE,
                    requesting_agent=AgentDomain.COMMUNICATIONS,
                    command_id="comms.send_message",
                    summary=f"Send {channel} message to {recipient}",
                    exact_action_preview={
                        "channel": channel,
                        "recipient": recipient,
                        "subject": subject,
                        "body_preview": body_text[:280],
                    },
                    idempotency_key=f"ws_send:{uuid4().hex}",
                    lockdown_blocks_elevated=self._security.lockdown.state.elevated_approvals_blocked,
                )
                return {
                    "succeeded": True,
                    "requires_approval": True,
                    "approval_id": str(apv.approval_id),
                    "summary": f"Outbound message to {recipient} staged in Security Airlock for approval.",
                    "data": {
                        "approval_id": str(apv.approval_id),
                        "category": ApprovalCategory.SEND_MESSAGE.value,
                        "recipient": recipient,
                    },
                }

        if ws == "settings":
            if act == "update_theme":
                accent = str(payload.get("accent_hex", "")).strip()
                if not _HEX_COLOR_RE.match(accent):
                    raise ValueError(f"Invalid accent_hex '{accent}'; expected #RRGGBB.")
                accent_up = accent.upper()
                theme = {"background_hex": "#000000", "accent_hex": accent_up}
                await self._storage.settings.set_setting("deck.theme", theme)
                return {
                    "succeeded": True,
                    "summary": f"Accent colour updated to {accent_up}.",
                    "data": {"theme": theme, "accent_hex": accent_up},
                }
            if act == "update_accessibility":
                return await self._run_agent(
                    AgentDomain.WELLBEING,
                    "Update accessibility preferences",
                    {"action": "accessibility", **payload},
                )
            if act == "update_ambient":
                enabled = bool(payload.get("enabled", True))
                window_sec = max(15, min(60, int(payload.get("window_seconds", 45))))
                await self._storage.settings.set_setting(
                    "situational.ambient_buffer",
                    {"enabled": enabled, "window_seconds": window_sec},
                )
                if self._ambient_buffer is not None:
                    self._ambient_buffer.configure(enabled=enabled, window_seconds=window_sec)
                return {
                    "succeeded": True,
                    "summary": f"Ambient RAM buffer {'enabled' if enabled else 'purged & disabled'} ({window_sec}s).",
                    "data": {"enabled": enabled, "window_seconds": window_sec},
                }
            if act == "update_conversation_mode":
                mode = ConversationMode(str(payload["mode"]))
                if self._personality is not None:
                    await self._personality.set_conversation_mode(mode)
                return {
                    "succeeded": True,
                    "summary": f"Conversation mode switched to '{mode.value}'.",
                    "data": {"conversation_mode": mode.value},
                }
            if act == "update_voice_settings":
                if self._tts is None:
                    raise RuntimeError("VoiceTTSRouter is not wired into WorkspaceDataService.")
                primary = (
                    VoiceProvider(str(payload["primary_provider"]))
                    if "primary_provider" in payload and payload["primary_provider"]
                    else None
                )
                state = await self._tts.update_audio_settings(
                    primary_provider=primary,
                    speaking_rate=(
                        float(payload["speaking_rate"]) if "speaking_rate" in payload else None
                    ),
                    volume_pct=int(payload["volume_pct"]) if "volume_pct" in payload else None,
                    piper_voice_model=(
                        str(payload["piper_voice_model"])
                        if "piper_voice_model" in payload
                        else None
                    ),
                )
                return {
                    "succeeded": True,
                    "summary": (
                        f"Voice settings saved (provider={state.primary_provider.value}, "
                        f"rate={state.speaking_rate}x, vol={state.volume_pct}%)."
                    ),
                    "data": {
                        "voice_state": state.model_dump(mode="json"),
                        "piper_voice_model": self._tts.get_voice_id(VoiceProvider.PIPER_LOCAL),
                    },
                }

        raise ValueError(f"Unsupported workspace action '{action}' for workspace '{slug}'.")

    async def _run_agent(
        self, domain: AgentDomain, request_text: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        if self._agents is None:
            raise RuntimeError("AgentRuntime is not wired into WorkspaceDataService.")
        task = await self._agents.submit_task(
            owner_agent=domain, request_text=request_text, payload=payload
        )
        res = await self._agents.execute_task(task.task_id)
        return {
            "succeeded": res.succeeded,
            "task_id": str(task.task_id),
            "summary": res.summary,
            "requires_approval": res.requires_approval,
            "approval_id": str(res.approval_id) if res.approval_id else None,
            "data": res.data,
            "error": res.error,
        }

    async def _snapshot_agent_matrix(self, title: str, pillar: str) -> WorkspaceSnapshot:
        descriptors = self._agents.list_registered_agents() if self._agents else []
        incomplete = await self._storage.tasks.list_incomplete()
        tasks_by_agent: dict[AgentDomain, int] = {}
        for t in incomplete:
            tasks_by_agent[t.owner_agent] = tasks_by_agent.get(t.owner_agent, 0) + 1

        agents_data = [
            {
                "index": idx,
                "agent_id": d.agent_id.value,
                "display_name": d.display_name,
                "role": d.role,
                "default_routing": d.default_routing.value,
                "active_task_count": tasks_by_agent.get(d.agent_id, 0),
                "allowed_tools": list(d.allowed_tools),
                "subagents": [
                    {"subagent_id": s.subagent_id, "name": s.name, "role": s.role}
                    for s in d.subagents
                ],
            }
            for idx, d in enumerate(descriptors, start=1)
        ]
        total_subs = sum(len(a["subagents"]) for a in agents_data)
        return WorkspaceSnapshot(
            slug="live_agent_matrix",
            title=title,
            pillar=pillar,
            summary=f"{len(agents_data)} Principal Agents and {total_subs} executable subagents online.",
            data={
                "agent_count": len(agents_data),
                "subagent_count": total_subs,
                "agents": agents_data,
            },
            actions_available=(),
        )

    def _snapshot_custom_commands(self, title: str, pillar: str) -> WorkspaceSnapshot:
        macros = [
            {
                "command_id": entry.definition.command_id,
                "name": entry.definition.name,
                "category": entry.category,
                "owner_agent": entry.definition.domain.value,
                "description": entry.definition.description,
                "triggers": list(entry.triggers),
                "approval_category": (
                    entry.definition.approval_category.value
                    if entry.definition.approval_category
                    else None
                ),
            }
            for entry in self._macros.list_macros()
        ]
        return WorkspaceSnapshot(
            slug="custom_commands",
            title=title,
            pillar=pillar,
            summary=f"{len(macros)} Priority-1 Voice Macros loaded from voice_macros.yaml.",
            data={"macro_count": len(macros), "macros": macros},
            actions_available=("run_macro",),
        )

    def _snapshot_engineering(self, title: str, pillar: str) -> WorkspaceSnapshot:
        return WorkspaceSnapshot(
            slug="engineering_workshop",
            title=title,
            pillar=pillar,
            summary="Deterministic Faraday induction, Ohm's law circuits, and conceptual CAD assembly.",
            data={
                "available_solvers": [
                    {"id": "physics_faraday", "label": "Faraday Electromagnetic Induction (EMF = -N dPhi/dt)"},
                    {"id": "electronics_circuit", "label": "Ohm's Law & Series/Parallel Resistance"},
                    {"id": "cad_explode", "label": "Conceptual CAD Exploded-View Assembly"},
                ],
                "approximate_cad_warning": "Conceptual assemblies are always flagged is_approximate_model=true unless a verified CAD file is supplied.",
            },
            actions_available=("physics_faraday", "electronics_circuit", "cad_explode"),
        )

    def _snapshot_coding(self, title: str, pillar: str) -> WorkspaceSnapshot:
        return WorkspaceSnapshot(
            slug="coding_studio",
            title=title,
            pillar=pillar,
            summary="Python AST Blind-Spot Auditor ('What am I missing?'), test planner & traceback debugger.",
            data={
                "rules_checked": [
                    "syntax_error",
                    "hardcoded_secret",
                    "unsafe_dynamic_exec",
                    "bare_except",
                ],
            },
            actions_available=("ast_review", "test_plan", "debug_traceback"),
        )

    async def _snapshot_security_airlock(self, title: str, pillar: str) -> WorkspaceSnapshot:
        pending = await self._storage.approvals.list_pending()
        audits = await self._storage.audit.list_recent(limit=25)
        vault_ok, vault_detail = await self._storage.vault.health_check()
        denied = [a for a in audits if a.outcome == "denied"]
        return WorkspaceSnapshot(
            slug="security_airlock",
            title=title,
            pillar=pillar,
            summary=(
                f"Lockdown={'ACTIVE' if self._security.lockdown.is_active else 'OFF'} · "
                f"{len(pending)} pending approval(s) · {len(denied)} recent denied event(s)."
            ),
            data={
                "lockdown_active": self._security.lockdown.is_active,
                "lockdown_state": self._security.lockdown.state.model_dump(mode="json"),
                "vault_healthy": vault_ok,
                "vault_detail": vault_detail,
                "cipher_suite": self._storage.vault.cipher_suite,
                "pending_approvals": [p.model_dump(mode="json") for p in pending],
                "recent_audit_events": [a.model_dump(mode="json") for a in audits[:12]],
                "denied_count": len(denied),
            },
            actions_available=("threat_sweep", "activate_lockdown"),
        )

    async def _snapshot_cognitive_chat(self, title: str, pillar: str) -> WorkspaceSnapshot:
        latest = self._circumstance.latest_assessment if self._circumstance else None
        mode = self._personality.conversation_mode.value if self._personality else "companion_talk_first"
        profile = self._personality.parameters.profile.value if self._personality else "mature"
        return WorkspaceSnapshot(
            slug="cognitive_chat",
            title=title,
            pillar=pillar,
            summary=f"Mode: {mode} · Profile: {profile} · Ambient RAM buffer ready.",
            data={
                "conversation_mode": mode,
                "personality_profile": profile,
                "latest_circumstance": latest.model_dump(mode="json") if latest else None,
            },
            actions_available=(),
        )

    async def _snapshot_research(self, title: str, pillar: str) -> WorkspaceSnapshot:
        incomplete = await self._storage.tasks.list_incomplete()
        overnight_jobs = [
            {
                "task_id": str(t.task_id),
                "request_text": t.request_text,
                "state": t.state.value,
                "created_at": t.created_at.isoformat(),
                "overnight_job": t.payload.get("overnight_job"),
            }
            for t in incomplete
            if t.is_overnight_job
        ]
        return WorkspaceSnapshot(
            slug="research",
            title=title,
            pillar=pillar,
            summary=f"{len(overnight_jobs)} overnight research job(s) queued for 08:00 morning briefing.",
            data={
                "overnight_jobs": overnight_jobs,
                "citation_policy": "Strict URL verification enabled; uncited claims are flagged, never invented.",
            },
            actions_available=("queue_overnight",),
        )

    async def _snapshot_memory_vault(self, title: str, pillar: str) -> WorkspaceSnapshot:
        ideas = await self._storage.memories.list_ideas(include_archived=False)
        recent_memories = await self._storage.context_queries.query_memories(
            decrypt_sensitive=False, limit=15
        )
        habits = await self._storage.settings.get_setting("memory.adaptive_query_habits", default={})
        return WorkspaceSnapshot(
            slug="memory_vault",
            title=title,
            pillar=pillar,
            summary=f"{len(ideas)} Idea Bank entry(ies) · {len(recent_memories)} stored memory record(s).",
            data={
                "ideas": [i.model_dump(mode="json") for i in ideas],
                "memories": [m.model_dump(mode="json") for m in recent_memories],
                "query_habits": habits,
            },
            actions_available=("capture_idea", "store_memory", "search_memories"),
        )

    async def _snapshot_reports(self, title: str, pillar: str) -> WorkspaceSnapshot:
        knowledge = await self._storage.context_queries.query_memories(
            layers=(MemoryLayer.KNOWLEDGE, MemoryLayer.PROJECT),
            decrypt_sensitive=False,
            limit=20,
        )
        reports = [
            m.model_dump(mode="json")
            for m in knowledge
            if "report" in m.tags or "snapshot" in m.tags
        ]
        return WorkspaceSnapshot(
            slug="reports",
            title=title,
            pillar=pillar,
            summary=f"{len(reports)} persisted research report(s) and project snapshot(s).",
            data={"reports": reports},
            actions_available=(),
        )

    def _snapshot_news(
        self, title: str, pillar: str, widget: FeedWidgetStatus | None
    ) -> WorkspaceSnapshot:
        freshness = widget.freshness.value if widget else "unavailable"
        return WorkspaceSnapshot(
            slug="news",
            title=title,
            pillar=pillar,
            summary=widget.summary if widget else "Unavailable (RSS connectors not yet polled).",
            data={
                "freshness": freshness,
                "widget": widget.model_dump(mode="json") if widget else None,
                "configured_sources": ["BBC World", "BBC Technology", "The Hindu"],
                "prompt_injection_shield": True,
            },
            actions_available=("digest",),
        )

    async def _snapshot_markets(
        self, title: str, pillar: str, widget: FeedWidgetStatus | None
    ) -> WorkspaceSnapshot:
        expenses = await self._storage.memories.list_expenses(limit=50)
        by_cur: dict[str, Decimal] = {}
        by_cat: dict[str, Decimal] = {}
        for exp in expenses:
            by_cur[exp.currency] = by_cur.get(exp.currency, Decimal("0")) + exp.amount
            by_cat[exp.category] = by_cat.get(exp.category, Decimal("0")) + exp.amount

        freshness = widget.freshness.value if widget else "unavailable"
        return WorkspaceSnapshot(
            slug="markets",
            title=title,
            pillar=pillar,
            summary=(
                f"Live market feed: {freshness.upper()} · "
                f"{len(expenses)} personal expense(s) logged in Voice Finance Tracker."
            ),
            data={
                "freshness": freshness,
                "widget": widget.model_dump(mode="json") if widget else None,
                "watchlist": ["NIFTY 50 (NSE)", "S&P 500", "BTC/USDT", "Gold Spot"],
                "autonomous_trading_prohibited": True,
                "default_currency": "INR",
                "expense_count": len(expenses),
                "totals_by_currency": {k: str(v) for k, v in by_cur.items()},
                "totals_by_category": {k: str(v) for k, v in by_cat.items()},
                "expenses": [e.model_dump(mode="json") for e in expenses[:15]],
            },
            actions_available=("log_expense", "evaluate_alerts", "attempt_trade"),
        )

    def _snapshot_sports(
        self, title: str, pillar: str, widget: FeedWidgetStatus | None
    ) -> WorkspaceSnapshot:
        freshness = widget.freshness.value if widget else "unavailable"
        return WorkspaceSnapshot(
            slug="sports_live",
            title=title,
            pillar=pillar,
            summary=widget.summary if widget else "Unavailable (sports connectors offline or API keys unset).",
            data={
                "freshness": freshness,
                "widget": widget.model_dump(mode="json") if widget else None,
                "supported_sports": ["all", "cricket", "football", "basketball", "tennis", "f1"],
            },
            actions_available=("track_sport",),
        )

    async def _snapshot_web_media(self, title: str, pillar: str) -> WorkspaceSnapshot:
        bookmarks = list(
            await self._storage.settings.get_setting("media.video_bookmarks", default=[])
        )
        return WorkspaceSnapshot(
            slug="web_media",
            title=title,
            pillar=pillar,
            summary=f"Non-music video utilities active ({len(bookmarks)} bookmark(s); music disabled per v5.2).",
            data={
                "music_controls_enabled": False,
                "ssrf_guard_active": True,
                "prompt_injection_guard_active": True,
                "bookmarks": bookmarks,
            },
            actions_available=("bookmark_video", "video_query"),
        )

    async def _snapshot_comms_calendar(self, title: str, pillar: str) -> WorkspaceSnapshot:
        events = list(
            await self._storage.settings.get_setting("scheduler.calendar_events", default=[])
        )
        reminders = list(
            await self._storage.settings.get_setting("scheduler.reminders", default=[])
        )
        routines = await self._storage.settings.get_setting("scheduler.routines")
        if routines is None and self._agents is not None:
            res = await self._run_agent(
                AgentDomain.SCHEDULER, "Load built-in proactive routines", {"action": "list_routines"}
            )
            routines = list((res.get("data") or {}).get("routines", []))
        routines = list(routines or [])
        return WorkspaceSnapshot(
            slug="comms_calendar",
            title=title,
            pillar=pillar,
            summary=f"{len(events)} event(s) · {len(reminders)} reminder(s) · {len(routines)} proactive routine(s).",
            data={
                "events": events,
                "reminders": reminders,
                "routines": routines,
                "outbound_airlock_enforced": True,
            },
            actions_available=("add_event", "add_reminder", "draft_message", "send_message"),
        )

    async def _snapshot_settings(self, title: str, pillar: str) -> WorkspaceSnapshot:
        theme = dict(
            await self._storage.settings.get_setting(
                "deck.theme", default={"background_hex": "#000000", "accent_hex": "#00D4FF"}
            )
        )
        a11y = dict(
            await self._storage.settings.get_setting(
                "accessibility.preferences",
                default={
                    "reduced_motion": False,
                    "high_contrast": False,
                    "keyboard_only": False,
                    "text_scale": 1.0,
                    "visual_alerts_for_audio": True,
                },
            )
        )
        voice_data: dict[str, Any] = {
            "primary_provider": "piper_local",
            "speaking_rate": 1.0,
            "volume_pct": 80,
            "piper_voice_model": "en_GB-alan-medium",
        }
        if self._tts is not None:
            st = self._tts.session_state
            voice_data = {
                "primary_provider": st.primary_provider.value,
                "fallback_provider": st.fallback_provider.value,
                "speaking_rate": st.speaking_rate,
                "volume_pct": st.volume_pct,
                "piper_voice_model": self._tts.get_voice_id(VoiceProvider.PIPER_LOCAL),
            }

        conv_mode = (
            self._personality.conversation_mode.value
            if self._personality is not None
            else ConversationMode.COMPANION_TALK_FIRST.value
        )
        profile = (
            self._personality.parameters.profile.value
            if self._personality is not None
            else "mature"
        )
        return WorkspaceSnapshot(
            slug="settings",
            title=title,
            pillar=pillar,
            summary="Local theme, accessibility, voice engine, conversation mode & ambient RAM buffer.",
            data={
                "theme": theme,
                "accessibility": a11y,
                "voice": voice_data,
                "conversation_mode": conv_mode,
                "personality_profile": profile,
                "ambient_buffer_enabled": bool(self._ambient_buffer and self._ambient_buffer.enabled),
                "ambient_window_seconds": (
                    self._ambient_buffer.window_seconds if self._ambient_buffer else 45
                ),
                "lockdown_active": self._security.lockdown.is_active,
            },
            actions_available=(
                "update_theme",
                "update_accessibility",
                "update_ambient",
                "update_conversation_mode",
                "update_voice_settings",
            ),
        )
