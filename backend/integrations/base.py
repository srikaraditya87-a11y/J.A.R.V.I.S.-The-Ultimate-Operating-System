from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
from datetime import UTC, datetime
import ipaddress
import json
import time
from typing import Any
from urllib import error as urllib_error
from urllib import request as urllib_request
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field

from jarvis_contracts import ConnectorStatus, DataFreshness

from backend.security import SecurityRuntime

_BLOCKED_HOSTS = frozenset(
    {"localhost", "localhost.localdomain", "ip6-localhost", "metadata.google.internal"}
)


class ConnectorSecurityError(PermissionError):
    """Raised when a live connector violates SSRF or Emergency Lockdown rules."""


class HTTPResponsePayload(BaseModel):
    model_config = ConfigDict(frozen=True)

    url: str
    status_code: int
    body_text: str
    content_type: str = "application/json"

    def json(self) -> Any:
        return json.loads(self.body_text)


class LiveConnectorResult(BaseModel):
    """Standardised live feed payload published onto StreamChannel.LIVE_FEEDS."""

    model_config = ConfigDict(frozen=True)

    connector_id: str
    widget_id: str
    label: str
    freshness: DataFreshness
    status: ConnectorStatus
    summary: str
    payload: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def validate_public_https_url(raw_url: str) -> str:
    """Restricts external connector fetches strictly to public HTTP(S) hosts."""
    url = raw_url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ConnectorSecurityError(f"Unsupported connector URL scheme '{parsed.scheme}'.")
    host = (parsed.hostname or "").strip().lower()
    if not host or host in _BLOCKED_HOSTS or host.endswith(".local"):
        raise ConnectorSecurityError(f"Blocked local/internal connector host '{host}'.")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ConnectorSecurityError(f"Blocked non-public connector IP '{host}'.")
    except ValueError:
        pass
    return url


class BaseHTTPTransport(ABC):
    """Pluggable async HTTP GET transport (live Urllib on Windows; deterministic Stub in CI)."""

    @abstractmethod
    async def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        timeout_seconds: float = 10.0,
    ) -> HTTPResponsePayload: ...


class UrllibHTTPTransport(BaseHTTPTransport):
    """Zero-dependency stdlib HTTP GET transport running inside asyncio.to_thread."""

    async def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        timeout_seconds: float = 10.0,
    ) -> HTTPResponsePayload:
        safe_url = validate_public_https_url(url)
        req_headers = {"User-Agent": "JARVIS-Local-OS/5.4", **(headers or {})}

        def _fetch() -> HTTPResponsePayload:
            req = urllib_request.Request(safe_url, headers=req_headers, method="GET")
            try:
                with urllib_request.urlopen(req, timeout=timeout_seconds) as resp:
                    body = resp.read().decode("utf-8", errors="replace")
                    ctype = resp.headers.get("Content-Type", "application/json")
                    return HTTPResponsePayload(
                        url=safe_url,
                        status_code=int(getattr(resp, "status", 200)),
                        body_text=body,
                        content_type=ctype,
                    )
            except urllib_error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:200]
                raise RuntimeError(f"HTTP {exc.code} from {safe_url}: {detail}") from exc

        return await asyncio.to_thread(_fetch)


class StubHTTPTransport(BaseHTTPTransport):
    """Deterministic URL-prefix responder for offline sandbox tests."""

    def __init__(self, responses: dict[str, str | tuple[int, str]] | None = None) -> None:
        self._responses: dict[str, tuple[int, str]] = {}
        self.requested_urls: list[str] = []
        if responses:
            for k, v in responses.items():
                if isinstance(v, tuple):
                    self._responses[k] = v
                else:
                    self._responses[k] = (200, v)

    def register(self, url_prefix: str, body: str, *, status_code: int = 200) -> None:
        self._responses[url_prefix] = (status_code, body)

    async def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        timeout_seconds: float = 10.0,
    ) -> HTTPResponsePayload:
        safe_url = validate_public_https_url(url)
        self.requested_urls.append(safe_url)
        for prefix, (code, body) in self._responses.items():
            if safe_url.startswith(prefix):
                if code >= 400:
                    raise RuntimeError(f"Stub HTTP {code} for {safe_url}")
                return HTTPResponsePayload(url=safe_url, status_code=code, body_text=body)
        raise RuntimeError(f"No stubbed response configured for {safe_url}")


class BaseLiveConnector(ABC):
    """Base contract for all Layer 5 read-only live intelligence connectors."""

    connector_id: str
    widget_id: str
    label: str
    ttl_seconds: float = 300.0

    def __init__(
        self,
        *,
        transport: BaseHTTPTransport,
        security: SecurityRuntime,
    ) -> None:
        self._transport = transport
        self._security = security
        self._cached_result: LiveConnectorResult | None = None
        self._cached_monotonic: float = 0.0

    def _is_frozen(self) -> bool:
        return bool(
            self._security.lockdown.is_active
            and self._security.lockdown.state.outbound_integrations_frozen
        )

    def _sanitize_text(self, text: str, *, source: str) -> tuple[str, bool]:
        verdict = self._security.injection_guard.inspect(text, source_origin=source)
        return verdict.sanitized_content, verdict.is_suspicious

    async def poll(self, *, force: bool = False) -> LiveConnectorResult:
        """Executes a TTL-cached poll while strictly obeying Emergency Lockdown."""
        if self._is_frozen():
            return LiveConnectorResult(
                connector_id=self.connector_id,
                widget_id=self.widget_id,
                label=self.label,
                freshness=DataFreshness.UNAVAILABLE,
                status=ConnectorStatus.DISABLED,
                summary="Suspended (outbound connectors frozen by Emergency Lockdown).",
                error="lockdown_outbound_frozen",
            )

        now = time.monotonic()
        if (
            not force
            and self._cached_result is not None
            and self._cached_result.freshness == DataFreshness.LIVE
            and (now - self._cached_monotonic) < self.ttl_seconds
        ):
            return self._cached_result.model_copy(update={"freshness": DataFreshness.STALE})

        try:
            result = await self._fetch_live()
            if result.freshness == DataFreshness.LIVE:
                self._cached_result = result
                self._cached_monotonic = now
            return result
        except Exception as exc:
            if self._cached_result is not None:
                return self._cached_result.model_copy(
                    update={
                        "freshness": DataFreshness.STALE,
                        "error": str(exc),
                    }
                )
            return LiveConnectorResult(
                connector_id=self.connector_id,
                widget_id=self.widget_id,
                label=self.label,
                freshness=DataFreshness.UNAVAILABLE,
                status=ConnectorStatus.DISABLED,
                summary=f"Unavailable ({exc})",
                error=str(exc),
            )

    @abstractmethod
    async def _fetch_live(self) -> LiveConnectorResult: ...
