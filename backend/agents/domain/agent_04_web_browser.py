from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from backend.security import PromptInjectionGuard

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult

_BLOCKED_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "0.0.0.0", "169.254.169.254"})


def validate_safe_http_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported URL scheme '{parsed.scheme}'; only http/https allowed.")
    host = (parsed.hostname or "").lower()
    if not host or host in _BLOCKED_HOSTS:
        raise PermissionError(f"Blocked navigation to restricted/local host '{host}'.")
    return url.strip()


class BrowserNavigatorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="web_browser_navigator",
            name="Browser Navigator",
            parent_domain=AgentDomain.WEB_BROWSER,
            role="Validates URLs and dispatches Playwright navigation.",
            allowed_tools=("browser.navigate",),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        safe_url = validate_safe_http_url(str(payload.get("url", "")))
        out = await ctx.invoke_tool(
            "browser.navigate",
            {"url": safe_url},
            resource=safe_url,
            subagent=self.descriptor,
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Navigated to {safe_url}.",
            data=out,
        )


class WebResearcherSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="web_researcher",
            name="Web Researcher",
            parent_domain=AgentDomain.WEB_BROWSER,
            role="Executes structured web searches through verified search adapters.",
            allowed_tools=("browser.search",),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        query = str(payload.get("query") or ctx.task.request_text).strip()
        out = await ctx.invoke_tool(
            "browser.search",
            {"query": query, "max_results": int(payload.get("max_results", 5))},
            resource="web:search",
            subagent=self.descriptor,
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Completed search for '{query[:60]}'.",
            data=out,
        )


class PageReaderSubagent(BaseSubagent):
    def __init__(self, guard: PromptInjectionGuard | None = None) -> None:
        self._guard = guard or PromptInjectionGuard()
        self.descriptor = SubagentDescriptor(
            subagent_id="web_page_reader",
            name="Page Reader",
            parent_domain=AgentDomain.WEB_BROWSER,
            role="Sanitises retrieved web page text through PromptInjectionGuard.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        source_url = str(payload.get("url", "unknown_web_page"))
        raw_html_or_text = str(payload.get("content", ""))
        verdict = self._guard.inspect(raw_html_or_text, source_origin=source_url)
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Page content sanitised (suspicious={verdict.is_suspicious}).",
            data=verdict.model_dump(mode="json"),
        )


class WebAutomationSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="web_automation",
            name="Web Automation",
            parent_domain=AgentDomain.WEB_BROWSER,
            role="Runs approved structured browser interactions.",
            allowed_tools=("browser.automate",),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        safe_url = validate_safe_http_url(str(payload.get("url", "")))
        out = await ctx.invoke_tool(
            "browser.automate",
            {"url": safe_url, "steps": list(payload.get("steps", []))},
            resource=safe_url,
            subagent=self.descriptor,
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Automation workflow executed on {safe_url}.",
            data=out,
        )


class DownloadManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="web_download_manager",
            name="Download Manager",
            parent_domain=AgentDomain.WEB_BROWSER,
            role="Handles authorised file downloads with URL safety validation.",
            allowed_tools=("browser.download",),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        safe_url = validate_safe_http_url(str(payload.get("url", "")))
        dest = str(payload.get("destination", "downloads/"))
        out = await ctx.invoke_tool(
            "browser.download",
            {"url": safe_url, "destination": dest},
            resource=safe_url,
            subagent=self.descriptor,
        )
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Download verified for {safe_url}.",
            data=out,
        )


class WebBrowserAgent(BaseAgent):
    """AGENT 04 — Web and Browser (5 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            BrowserNavigatorSubagent(),
            WebResearcherSubagent(),
            PageReaderSubagent(),
            WebAutomationSubagent(),
            DownloadManagerSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.WEB_BROWSER,
            display_name="Web and Browser Agent",
            role="Handles safe URL navigation, search, injection-isolated page reading, automation, and downloads.",
            default_routing=ModelRoutingProfile.BALANCED,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(
                "browser.navigate",
                "browser.search",
                "browser.automate",
                "browser.download",
            ),
            memory_scopes=("session", "knowledge"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        action = str(ctx.task.payload.get("action", "read_page"))
        if action == "navigate":
            res = await self.run_subagent(ctx, "web_browser_navigator", ctx.task.payload)
        elif action == "search":
            res = await self.run_subagent(ctx, "web_researcher", ctx.task.payload)
        elif action == "automate":
            res = await self.run_subagent(ctx, "web_automation", ctx.task.payload)
        elif action == "download":
            res = await self.run_subagent(ctx, "web_download_manager", ctx.task.payload)
        else:
            res = await self.run_subagent(ctx, "web_page_reader", ctx.task.payload)

        return AgentTaskResult(
            succeeded=res.succeeded,
            summary=res.summary,
            data=res.data,
            subagent_outputs={res.subagent_id: res.data},
            error=res.error,
        )
