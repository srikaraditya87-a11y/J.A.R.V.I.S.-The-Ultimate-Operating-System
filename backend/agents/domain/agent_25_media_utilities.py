from __future__ import annotations

import re
from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult

_MUSIC_REQUEST_RE = re.compile(
    r"\b(play\s+music|play\s+song|playlist|music\s+player|album|track\s+playback)\b",
    re.IGNORECASE,
)


class VideoControllerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="media_video_controller",
            name="Video Controller",
            parent_domain=AgentDomain.MEDIA_UTILITIES,
            role="Handles non-music video search and playback intents (e.g. YouTube tutorials/lectures).",
            allowed_tools=("media.video_control",),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        query = str(payload.get("query") or ctx.task.request_text).strip()
        op = str(payload.get("video_op", "search_and_open")).lower()
        out = await ctx.invoke_tool(
            "media.video_control",
            {"operation": op, "query": query},
            resource="media:video",
            subagent=self.descriptor,
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Video operation '{op}' dispatched for '{query[:50]}'.",
            data=out,
        )


class MediaLibrarySubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="media_library",
            name="Media Library",
            parent_domain=AgentDomain.MEDIA_UTILITIES,
            role="Indexes local non-music media bookmarks (lectures, reference clips, recordings).",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        bookmarks: list[dict[str, Any]] = list(
            await ctx.storage.settings.get_setting("media.video_bookmarks", default=[])
        )
        if payload.get("action") == "bookmark":
            entry = {"title": str(payload["title"]), "url": str(payload["url"])}
            bookmarks.append(entry)
            await ctx.storage.settings.set_setting("media.video_bookmarks", bookmarks)
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Bookmarked video reference '{entry['title']}'.",
                data={"bookmark": entry, "total_bookmarks": len(bookmarks)},
            )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Loaded {len(bookmarks)} saved media bookmark(s).",
            data={"bookmarks": bookmarks},
        )


class PlaybackCoordinatorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="media_playback_coordinator",
            name="Playback Coordinator",
            parent_domain=AgentDomain.MEDIA_UTILITIES,
            role="Coordinates non-music video playback state with voice ducking/interruption.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        state = str(payload.get("state", "idle"))
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Non-music playback state: {state}.",
            data={"playback_state": state, "music_controls_enabled": False},
        )


class MediaUtilitiesAgent(BaseAgent):
    """AGENT 25 — Non-Music Media Utilities (3 subagents; music disabled per v5.2)."""

    def __init__(self, *, music_controls_enabled: bool = False) -> None:
        self._music_controls_enabled = music_controls_enabled
        subs: list[BaseSubagent] = [
            VideoControllerSubagent(),
            MediaLibrarySubagent(),
            PlaybackCoordinatorSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.MEDIA_UTILITIES,
            display_name="Media Utilities Agent (Non-Music)",
            role="Handles video search, local media bookmarks, and playback coordination with music controls disabled.",
            default_routing=ModelRoutingProfile.FAST,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=("media.video_control",),
            memory_scopes=("session",),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        if not self._music_controls_enabled and (
            ctx.task.payload.get("media_type") == "music"
            or _MUSIC_REQUEST_RE.search(ctx.task.request_text)
        ):
            return AgentTaskResult(
                succeeded=False,
                summary="Music controls are disabled by configuration (FEATURE_MUSIC_CONTROLS=false).",
                data={"music_controls_enabled": False},
                error="music_controls_disabled",
            )

        action = str(ctx.task.payload.get("action", "status"))
        if action == "video":
            res = await self.run_subagent(ctx, "media_video_controller", ctx.task.payload)
        elif action in {"bookmark", "list_bookmarks"}:
            res = await self.run_subagent(ctx, "media_library", ctx.task.payload)
        else:
            res = await self.run_subagent(ctx, "media_playback_coordinator", ctx.task.payload)

        return AgentTaskResult(
            succeeded=res.succeeded,
            summary=res.summary,
            data=res.data,
            subagent_outputs={res.subagent_id: res.data},
            error=res.error,
        )
