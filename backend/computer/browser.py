from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
from datetime import UTC, datetime
import ipaddress
from pathlib import Path
import re
from typing import Any
from urllib.parse import quote_plus, urlparse

from pydantic import BaseModel, ConfigDict, Field

from jarvis_contracts import (
    AgentDomain,
    ApprovalCategory,
    AuditEvent,
    DataFreshness,
    PromptInjectionVerdict,
)

from backend.agents import AgentRuntime, RegisteredTool
from backend.bus import BusEvent, EventBus, StreamChannel
from backend.security import SecurityRuntime
from backend.storage import StorageContainer

from .file_ops import FileOperationsEngine

_BLOCKED_HOSTNAMES = frozenset(
    {"localhost", "localhost.localdomain", "ip6-localhost", "metadata.google.internal"}
)
_MUSIC_QUERY_RE = re.compile(
    r"\b(play\s+music|play\s+song|music\s+playlist|music\s+video|audio\s+track|full\s+album)\b",
    re.IGNORECASE,
)


class BrowserSecurityError(PermissionError):
    """Raised when a browser operation violates SSRF, lockdown, or music-disabled rules."""


class BrowserPageSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    url: str
    title: str
    raw_text: str
    status_code: int = 200
    engine: str
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class SanitisedPageResult(BaseModel):
    url: str
    title: str
    status_code: int
    engine: str
    injection_verdict: PromptInjectionVerdict
    fetched_at: datetime


class WebSearchHit(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str
    url: str
    snippet: str
    is_suspicious: bool = False
    sanitized_snippet: str = ""


def validate_browser_url(raw_url: str) -> str:
    """Enforces HTTP(S)-only URLs and blocks localhost, link-local, and RFC1918 private IPs."""
    url = raw_url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise BrowserSecurityError(
            f"Unsupported URL scheme '{parsed.scheme}'; only http/https are permitted."
        )
    host = (parsed.hostname or "").strip().lower()
    if not host or host in _BLOCKED_HOSTNAMES or host.endswith(".local"):
        raise BrowserSecurityError(f"Blocked navigation to restricted local host '{host}'.")

    try:
        ip = ipaddress.ip_address(host)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise BrowserSecurityError(f"Blocked navigation to non-public IP address '{host}'.")
    except ValueError:
        pass

    return url


class BrowserBackendAdapter(ABC):
    """Low-level browser driver isolating Playwright from Layer 5 policy and sanitisation."""

    engine_name: str

    @abstractmethod
    async def navigate(self, url: str) -> BrowserPageSnapshot: ...

    @abstractmethod
    async def search(self, query: str, *, max_results: int = 5) -> list[dict[str, str]]: ...

    @abstractmethod
    async def automate(self, url: str, steps: list[dict[str, Any]]) -> dict[str, Any]: ...

    @abstractmethod
    async def download(self, url: str, dest_path: Path) -> dict[str, Any]: ...

    @abstractmethod
    async def close(self) -> None: ...


class DryRunBrowserAdapter(BrowserBackendAdapter):
    """Zero-dependency deterministic browser adapter for offline sandboxes and CI tests."""

    engine_name = "dry_run_browser"

    def __init__(self, *, canned_pages: dict[str, tuple[str, str]] | None = None) -> None:
        self._canned_pages: dict[str, tuple[str, str]] = dict(canned_pages or {})
        self.visited_urls: list[str] = []
        self.executed_automations: list[tuple[str, list[dict[str, Any]]]] = []

    def seed_page(self, url: str, title: str, text: str) -> None:
        self._canned_pages[url] = (title, text)

    async def navigate(self, url: str) -> BrowserPageSnapshot:
        self.visited_urls.append(url)
        title, text = self._canned_pages.get(
            url,
            (f"Snapshot of {urlparse(url).hostname}", f"Verified page content for {url}."),
        )
        return BrowserPageSnapshot(
            url=url,
            title=title,
            raw_text=text,
            status_code=200,
            engine=self.engine_name,
        )

    async def search(self, query: str, *, max_results: int = 5) -> list[dict[str, str]]:
        hits = [
            {
                "title": f"Reference result for {query}",
                "url": f"https://docs.example.org/search?q={quote_plus(query)}",
                "snippet": f"Technical overview covering {query}.",
            }
        ]
        return hits[:max_results]

    async def automate(self, url: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
        self.executed_automations.append((url, list(steps)))
        return {
            "engine": self.engine_name,
            "url": url,
            "steps_executed": len(steps),
            "succeeded": True,
        }

    async def download(self, url: str, dest_path: Path) -> dict[str, Any]:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        payload = f"Downloaded verified payload from {url}\n".encode("utf-8")
        await asyncio.to_thread(dest_path.write_bytes, payload)
        return {
            "engine": self.engine_name,
            "url": url,
            "path": str(dest_path),
            "bytes": len(payload),
        }

    async def close(self) -> None:
        return None


class PlaywrightBrowserAdapter(BrowserBackendAdapter):
    """Real async Playwright Chromium adapter (lazy-imported on local Windows/WSL2)."""

    engine_name = "playwright_chromium"

    def __init__(self, *, headless: bool = True, timeout_ms: int = 20_000) -> None:
        self._headless = headless
        self._timeout_ms = timeout_ms
        self._playwright: Any = None
        self._browser: Any = None

    async def _ensure_browser(self) -> Any:
        if self._browser is not None:
            return self._browser
        try:
            from playwright.async_api import async_playwright  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "Playwright is not installed. Run 'pip install playwright && playwright install chromium'."
            ) from exc
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(headless=self._headless)
        return self._browser

    async def navigate(self, url: str) -> BrowserPageSnapshot:
        browser = await self._ensure_browser()
        page = await browser.new_page()
        try:
            resp = await page.goto(url, wait_until="domcontentloaded", timeout=self._timeout_ms)
            title = await page.title()
            body_text = await page.inner_text("body")
            status = int(resp.status) if resp is not None else 200
            return BrowserPageSnapshot(
                url=page.url,
                title=title,
                raw_text=body_text[:16_000],
                status_code=status,
                engine=self.engine_name,
            )
        finally:
            await page.close()

    async def search(self, query: str, *, max_results: int = 5) -> list[dict[str, str]]:
        search_url = f"https://duckduckgo.com/html/?q={quote_plus(query)}"
        snap = await self.navigate(search_url)
        return [
            {
                "title": snap.title or f"Search: {query}",
                "url": snap.url,
                "snippet": snap.raw_text[:500],
            }
        ][:max_results]

    async def automate(self, url: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
        browser = await self._ensure_browser()
        page = await browser.new_page()
        executed = 0
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=self._timeout_ms)
            for step in steps:
                action = str(step.get("action", "")).lower()
                selector = str(step.get("selector", ""))
                if action == "click" and selector:
                    await page.click(selector, timeout=self._timeout_ms)
                    executed += 1
                elif action == "fill" and selector:
                    await page.fill(selector, str(step.get("value", "")), timeout=self._timeout_ms)
                    executed += 1
                elif action == "wait_ms":
                    await page.wait_for_timeout(min(5000, int(step.get("ms", 250))))
                    executed += 1
            return {
                "engine": self.engine_name,
                "url": page.url,
                "steps_executed": executed,
                "succeeded": True,
            }
        finally:
            await page.close()

    async def download(self, url: str, dest_path: Path) -> dict[str, Any]:
        browser = await self._ensure_browser()
        context = await browser.new_context(accept_downloads=True)
        page = await context.new_page()
        try:
            async with page.expect_download(timeout=self._timeout_ms) as dl_info:
                await page.goto(url, timeout=self._timeout_ms)
            dl = await dl_info.value
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            await dl.save_as(str(dest_path))
            return {
                "engine": self.engine_name,
                "url": url,
                "path": str(dest_path),
                "bytes": dest_path.stat().st_size,
            }
        finally:
            await context.close()

    async def close(self) -> None:
        if self._browser is not None:
            await self._browser.close()
            self._browser = None
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None


class BrowserRuntime:
    """Layer 5 managed browser runtime with SSRF, lockdown, injection-isolation & safe downloads."""

    def __init__(
        self,
        storage: StorageContainer,
        bus: EventBus,
        security: SecurityRuntime,
        *,
        file_ops: FileOperationsEngine | None = None,
        adapter: BrowserBackendAdapter | None = None,
        music_controls_enabled: bool = False,
        laptop_navigation_enabled: bool = False,
    ) -> None:
        self._storage = storage
        self._bus = bus
        self._security = security
        self._file_ops = file_ops
        self._adapter: BrowserBackendAdapter = adapter or DryRunBrowserAdapter()
        self._music_controls_enabled = music_controls_enabled
        self._laptop_navigation_enabled = laptop_navigation_enabled
        self._started = False

    async def start(self) -> None:
        self._started = True

    async def stop(self) -> None:
        await self._adapter.close()
        self._started = False

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "BrowserRuntime is stopped."
        return (
            True,
            f"BrowserRuntime active (engine={self._adapter.engine_name}, "
            f"lockdown_frozen={self._is_frozen()}, laptop_nav={self._laptop_navigation_enabled}).",
        )

    def _is_frozen(self) -> bool:
        return bool(
            self._security.lockdown.is_active
            and self._security.lockdown.state.outbound_integrations_frozen
        )

    async def _require_outbound_allowed(self, action: str, target: str) -> None:
        if self._is_frozen():
            await self._storage.audit.append(
                AuditEvent(
                    actor="computer.browser",
                    agent_id=AgentDomain.WEB_BROWSER,
                    action=action,
                    resource=target,
                    outcome="denied",
                    details={"reason": "Outbound browser traffic frozen by active Emergency Lockdown."},
                )
            )
            raise BrowserSecurityError(
                "Outbound browser navigation is frozen while Emergency Lockdown is active."
            )

    async def navigate(self, url: str) -> SanitisedPageResult:
        safe_url = validate_browser_url(url)
        await self._require_outbound_allowed("browser.navigate", safe_url)

        snap = await self._adapter.navigate(safe_url)
        verdict = self._security.injection_guard.inspect(
            f"{snap.title}\n\n{snap.raw_text}", source_origin=snap.url
        )

        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.TASK_LIFECYCLE,
                    event_type="browser.navigated",
                    producer="computer.browser",
                    payload={
                        "url": snap.url,
                        "status_code": snap.status_code,
                        "is_suspicious": verdict.is_suspicious,
                    },
                )
            )
        return SanitisedPageResult(
            url=snap.url,
            title=snap.title,
            status_code=snap.status_code,
            engine=snap.engine,
            injection_verdict=verdict,
            fetched_at=snap.fetched_at,
        )

    async def search(self, query: str, *, max_results: int = 5) -> list[WebSearchHit]:
        cleaned = query.strip()
        if not cleaned:
            raise ValueError("Search query must be non-empty.")
        await self._require_outbound_allowed("browser.search", cleaned)

        raw_hits = await self._adapter.search(cleaned, max_results=max(1, min(max_results, 20)))
        results: list[WebSearchHit] = []
        for item in raw_hits:
            hit_url = validate_browser_url(str(item["url"]))
            verdict = self._security.injection_guard.inspect(
                str(item.get("snippet", "")), source_origin=hit_url
            )
            results.append(
                WebSearchHit(
                    title=str(item.get("title", hit_url)),
                    url=hit_url,
                    snippet=str(item.get("snippet", "")),
                    is_suspicious=verdict.is_suspicious,
                    sanitized_snippet=verdict.sanitized_content,
                )
            )
        return results

    async def automate(self, url: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
        safe_url = validate_browser_url(url)
        await self._require_outbound_allowed("browser.automate", safe_url)
        return await self._adapter.automate(safe_url, steps)

    async def download_to_safe_root(self, url: str, destination: str) -> dict[str, Any]:
        safe_url = validate_browser_url(url)
        await self._require_outbound_allowed("browser.download", safe_url)

        if self._file_ops is None:
            raise BrowserSecurityError(
                "FileOperationsEngine is required to validate sandboxed download destinations."
            )
        dest_path = self._file_ops.validate_sandbox_path(destination)
        return await self._adapter.download(safe_url, dest_path)

    async def open_youtube_video(self, query: str, *, operation: str = "search_and_open") -> dict[str, Any]:
        """Non-music YouTube search/open helper respecting FEATURE_MUSIC_CONTROLS=false."""
        cleaned = query.strip()
        if not cleaned:
            raise ValueError("Video query must be non-empty.")
        if not self._music_controls_enabled and _MUSIC_QUERY_RE.search(cleaned):
            raise BrowserSecurityError(
                "Music playback queries are disabled (FEATURE_MUSIC_CONTROLS=false)."
            )

        target_url = f"https://www.youtube.com/results?search_query={quote_plus(cleaned)}"
        page = await self.navigate(target_url)
        return {
            "platform": "youtube",
            "operation": operation,
            "query": cleaned,
            "url": page.url,
            "title": page.title,
            "music_controls_enabled": self._music_controls_enabled,
            "is_suspicious": page.injection_verdict.is_suspicious,
        }

    async def fetch_google_maps_route(
        self,
        *,
        origin: str,
        destination: str,
        travel_mode: str = "driving",
    ) -> dict[str, Any]:
        """Builds a verified Google Maps route URL and checks live browser reachability."""
        mode = travel_mode.strip().lower()
        if mode not in {"driving", "walking", "bicycling", "transit"}:
            mode = "driving"

        maps_url = (
            "https://www.google.com/maps/dir/?api=1"
            f"&origin={quote_plus(origin.strip())}"
            f"&destination={quote_plus(destination.strip())}"
            f"&travelmode={mode}"
        )
        page = await self.navigate(maps_url)
        is_live_browser = self._adapter.engine_name == "playwright_chromium"
        return {
            "origin": origin.strip(),
            "destination": destination.strip(),
            "travel_mode": mode,
            "maps_url": page.url,
            "live_traffic_status": (
                DataFreshness.LIVE.value if is_live_browser else DataFreshness.UNAVAILABLE.value
            ),
            "engine": page.engine,
            "sanitized_summary": page.injection_verdict.sanitized_content[:300],
        }


def bind_browser_and_media_tools(
    runtime: AgentRuntime,
    browser_runtime: BrowserRuntime,
    *,
    replace_existing: bool = True,
) -> list[str]:
    """Wires Agent 04 (WebBrowserAgent) and Agent 25 (MediaUtilitiesAgent) to BrowserRuntime."""

    async def _nav(args: dict[str, Any]) -> dict[str, Any]:
        res = await browser_runtime.navigate(str(args["url"]))
        return res.model_dump(mode="json")

    async def _search(args: dict[str, Any]) -> dict[str, Any]:
        hits = await browser_runtime.search(
            str(args["query"]), max_results=int(args.get("max_results", 5))
        )
        return {"results": [h.model_dump(mode="json") for h in hits]}

    async def _automate(args: dict[str, Any]) -> dict[str, Any]:
        return await browser_runtime.automate(
            str(args["url"]), list(args.get("steps", []))
        )

    async def _download(args: dict[str, Any]) -> dict[str, Any]:
        return await browser_runtime.download_to_safe_root(
            str(args["url"]), str(args["destination"])
        )

    async def _video(args: dict[str, Any]) -> dict[str, Any]:
        return await browser_runtime.open_youtube_video(
            str(args.get("query", "")),
            operation=str(args.get("operation", "search_and_open")),
        )

    bindings: list[tuple[str, Any, str, ApprovalCategory | None]] = [
        ("browser.navigate", _nav, "Navigate Playwright browser to a validated HTTP(S) URL.", None),
        ("browser.search", _search, "Run sanitised web search through BrowserRuntime.", None),
        (
            "browser.automate",
            _automate,
            "Run approval-gated Playwright browser automation steps.",
            ApprovalCategory.PRIVILEGED_OP,
        ),
        (
            "browser.download",
            _download,
            "Download file into sandboxed user root (owner approval required).",
            ApprovalCategory.OVERWRITE_FILE,
        ),
        (
            "media.video_control",
            _video,
            "Open non-music video search on YouTube via BrowserRuntime.",
            None,
        ),
    ]

    bound: list[str] = []
    for name, handler, desc, category in bindings:
        if runtime.tools.get_tool(name) is None:
            runtime.tools.register_tool(
                name,
                handler,
                description=desc,
                approval_category=category,
                requires_network=True,
            )
            bound.append(name)
        elif replace_existing:
            runtime.tools._tools[name] = RegisteredTool(
                name=name,
                description=desc,
                handler=handler,
                approval_category=category,
                requires_network=True,
            )
            bound.append(name)

    return bound
