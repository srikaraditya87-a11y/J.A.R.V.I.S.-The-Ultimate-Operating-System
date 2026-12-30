from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import hmac
import json
import time
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from jarvis_contracts import (
    AgentDomain,
    AuditEvent,
    InterruptSource,
    SpeechInterruptEvent,
)

from backend.bus import BusEvent, EventBus, StreamChannel
from backend.security import SecurityRuntime
from backend.storage import StorageContainer
from backend.voice import InterruptionRecord, VoiceInterruptionController

_LOCAL_ORIGINS = frozenset({"127.0.0.1", "::1", "localhost"})


class IPCAuthenticationError(PermissionError):
    """Raised when an IPC request fails origin, signature, timestamp, or nonce validation."""


class CompanionRegistration(BaseModel):
    model_config = ConfigDict(frozen=True)

    companion_id: str
    platform: str = "windows"
    app_version: str = "5.4.0"
    pid: int = Field(..., ge=1)
    capabilities: tuple[str, ...] = (
        "global_f9_hook",
        "global_ctrl_shift_j_toggle",
        "borderless_fullscreen",
        "system_tray",
    )
    registered_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    last_heartbeat_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class IPCRequestHeaders(BaseModel):
    model_config = ConfigDict(frozen=True)

    timestamp: int
    nonce: str = Field(..., min_length=8, max_length=128)
    signature: str = Field(..., min_length=64, max_length=64)
    companion_id: str = "win_companion_primary"


class IPCActionResponse(BaseModel):
    ok: bool = True
    action: str
    handled_latency_ms: float = 0.0
    data: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


def compute_ipc_signature(
    *,
    secret: str,
    method: str,
    path: str,
    body_bytes: bytes,
    timestamp: int,
    nonce: str,
) -> str:
    """Canonical HMAC-SHA256 signature matching desktop/src-tauri/src/ipc_client.rs."""
    body_sha256 = hashlib.sha256(body_bytes).hexdigest()
    canonical = f"{method.upper()}\n{path}\n{timestamp}\n{nonce}\n{body_sha256}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()


def build_signed_ipc_headers(
    *,
    secret: str,
    method: str,
    path: str,
    body_bytes: bytes,
    companion_id: str = "win_companion_primary",
    timestamp: int | None = None,
    nonce: str | None = None,
) -> IPCRequestHeaders:
    ts = int(time.time()) if timestamp is None else timestamp
    n = nonce or uuid4().hex
    sig = compute_ipc_signature(
        secret=secret,
        method=method,
        path=path,
        body_bytes=body_bytes,
        timestamp=ts,
        nonce=n,
    )
    return IPCRequestHeaders(
        timestamp=ts,
        nonce=n,
        signature=sig,
        companion_id=companion_id,
    )


@dataclass
class _WindowState:
    visible: bool = True
    fullscreen: bool = False
    borderless: bool = False


class CompanionIPCBridge:
    """Authenticated local-only IPC gateway between the Tauri Windows Companion and FastAPI."""

    def __init__(
        self,
        storage: StorageContainer,
        bus: EventBus,
        security: SecurityRuntime,
        *,
        ipc_secret: str,
        interruption: VoiceInterruptionController | None = None,
        max_clock_skew_sec: int = 30,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        if not ipc_secret or len(ipc_secret.strip()) < 16:
            raise ValueError("JARVIS_IPC_SECRET must be at least 16 characters.")

        self._storage = storage
        self._bus = bus
        self._security = security
        self._secret = ipc_secret.strip()
        self._interruption = interruption
        self._max_clock_skew_sec = max_clock_skew_sec
        self._wall_clock = wall_clock

        self._seen_nonces: dict[str, float] = {}
        self._companions: dict[str, CompanionRegistration] = {}
        self._window_state = _WindowState()
        self._started = False

    @property
    def window_visible(self) -> bool:
        return self._window_state.visible

    @property
    def window_fullscreen(self) -> bool:
        return self._window_state.fullscreen

    def list_companions(self) -> list[CompanionRegistration]:
        return list(self._companions.values())

    async def start(self) -> None:
        self._started = True

    async def stop(self) -> None:
        self._seen_nonces.clear()
        self._started = False

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "CompanionIPCBridge is stopped."
        return (
            True,
            f"CompanionIPCBridge active (companions={len(self._companions)}, "
            f"visible={self._window_state.visible}, fullscreen={self._window_state.fullscreen}).",
        )

    def _prune_nonces(self, now_ts: float) -> None:
        cutoff = now_ts - (self._max_clock_skew_sec * 2)
        expired = [n for n, seen_at in self._seen_nonces.items() if seen_at < cutoff]
        for n in expired:
            self._seen_nonces.pop(n, None)

    async def verify_request(
        self,
        *,
        client_host: str,
        method: str,
        path: str,
        body_bytes: bytes,
        headers: IPCRequestHeaders,
    ) -> None:
        """Enforces localhost origin, fresh timestamp, unique nonce, and HMAC-SHA256 signature."""
        now_ts = self._wall_clock()
        self._prune_nonces(now_ts)

        async def _reject(reason: str) -> None:
            await self._storage.audit.append(
                AuditEvent(
                    actor=headers.companion_id,
                    agent_id=AgentDomain.SYSTEM_CONTROL,
                    action=f"ipc.rejected:{path}",
                    resource=client_host,
                    outcome="denied",
                    details={"reason": reason},
                )
            )
            raise IPCAuthenticationError(reason)

        if client_host not in _LOCAL_ORIGINS:
            await _reject(f"Non-local IPC client host '{client_host}' rejected.")

        if abs(now_ts - headers.timestamp) > self._max_clock_skew_sec:
            await _reject(
                f"IPC timestamp skew exceeded {self._max_clock_skew_sec}s window."
            )

        if headers.nonce in self._seen_nonces:
            await _reject("Replayed IPC nonce rejected.")

        expected_sig = compute_ipc_signature(
            secret=self._secret,
            method=method,
            path=path,
            body_bytes=body_bytes,
            timestamp=headers.timestamp,
            nonce=headers.nonce,
        )
        if not hmac.compare_digest(expected_sig, headers.signature.lower()):
            await _reject("Invalid IPC HMAC-SHA256 signature.")

        self._seen_nonces[headers.nonce] = now_ts

    async def handle_handshake(
        self,
        *,
        client_host: str,
        headers: IPCRequestHeaders,
        payload: dict[str, Any],
        raw_body: bytes | None = None,
    ) -> IPCActionResponse:
        t0 = time.perf_counter()
        body = raw_body if raw_body is not None else json.dumps(payload, separators=(",", ":")).encode("utf-8")
        await self.verify_request(
            client_host=client_host,
            method="POST",
            path="/ipc/v1/companion/handshake",
            body_bytes=body,
            headers=headers,
        )

        reg = CompanionRegistration(
            companion_id=headers.companion_id,
            platform=str(payload.get("platform", "windows")),
            app_version=str(payload.get("app_version", "5.4.0")),
            pid=int(payload.get("pid", 1)),
            capabilities=tuple(
                payload.get(
                    "capabilities",
                    (
                        "global_f9_hook",
                        "global_ctrl_shift_j_toggle",
                        "borderless_fullscreen",
                        "system_tray",
                    ),
                )
            ),
        )
        self._companions[reg.companion_id] = reg
        await self._storage.audit.append(
            AuditEvent(
                actor=reg.companion_id,
                agent_id=AgentDomain.SYSTEM_CONTROL,
                action="ipc.companion_handshake",
                resource=f"pid:{reg.pid}",
                outcome="executed",
                details={"platform": reg.platform, "capabilities": list(reg.capabilities)},
            )
        )
        return IPCActionResponse(
            ok=True,
            action="companion_handshake",
            handled_latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            data={"companion": reg.model_dump(mode="json")},
        )

    async def handle_heartbeat(
        self,
        *,
        client_host: str,
        headers: IPCRequestHeaders,
        payload: dict[str, Any],
        raw_body: bytes | None = None,
    ) -> IPCActionResponse:
        t0 = time.perf_counter()
        body = raw_body if raw_body is not None else json.dumps(payload, separators=(",", ":")).encode("utf-8")
        await self.verify_request(
            client_host=client_host,
            method="POST",
            path="/ipc/v1/companion/heartbeat",
            body_bytes=body,
            headers=headers,
        )
        existing = self._companions.get(headers.companion_id)
        if existing is not None:
            updated = existing.model_copy(update={"last_heartbeat_at": datetime.now(UTC)})
            self._companions[headers.companion_id] = updated
        return IPCActionResponse(
            ok=True,
            action="companion_heartbeat",
            handled_latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            data={
                "registered": existing is not None,
                "lockdown_active": self._security.lockdown.is_active,
            },
        )

    async def handle_f9_interrupt(
        self,
        *,
        client_host: str,
        headers: IPCRequestHeaders,
        payload: dict[str, Any] | None = None,
        raw_body: bytes | None = None,
    ) -> IPCActionResponse:
        """Native Windows global F9 instant speech kill-switch (<50ms local target)."""
        t0 = time.perf_counter()
        data_in = payload or {}
        body = raw_body if raw_body is not None else json.dumps(data_in, separators=(",", ":")).encode("utf-8")
        await self.verify_request(
            client_host=client_host,
            method="POST",
            path="/ipc/v1/interrupt/f9",
            body_bytes=body,
            headers=headers,
        )

        record: InterruptionRecord | None = None
        if self._interruption is not None:
            record = await self._interruption.trigger_f9()
        elif self._bus.is_running:
            ev = SpeechInterruptEvent(
                source=InterruptSource.GLOBAL_F9,
                preserve_background_tasks=True,
                switch_to_quiet_mode=False,
            )
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.VOICE_EVENTS,
                    event_type="speech.interrupt",
                    producer="computer.ipc_f9",
                    payload=ev.model_dump(mode="json"),
                )
            )

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        await self._storage.audit.append(
            AuditEvent(
                actor=headers.companion_id,
                agent_id=AgentDomain.SYSTEM_CONTROL,
                action="ipc.global_f9_interrupt",
                resource="voice:tts",
                outcome="executed",
                details={
                    "handled_latency_ms": elapsed_ms,
                    "was_speaking": record.was_speaking if record else False,
                },
            )
        )
        return IPCActionResponse(
            ok=True,
            action="global_f9_interrupt",
            handled_latency_ms=elapsed_ms,
            data={
                "source": InterruptSource.GLOBAL_F9.value,
                "was_speaking": record.was_speaking if record else False,
                "spoken_prefix": record.spoken_prefix if record else "",
                "background_tasks_preserved": True,
            },
        )

    async def handle_deck_toggle(
        self,
        *,
        client_host: str,
        headers: IPCRequestHeaders,
        payload: dict[str, Any] | None = None,
        raw_body: bytes | None = None,
    ) -> IPCActionResponse:
        """Handles global Ctrl+Shift+J toggle to show/focus or hide Command Deck to tray."""
        t0 = time.perf_counter()
        data_in = payload or {}
        body = raw_body if raw_body is not None else json.dumps(data_in, separators=(",", ":")).encode("utf-8")
        await self.verify_request(
            client_host=client_host,
            method="POST",
            path="/ipc/v1/window/toggle",
            body_bytes=body,
            headers=headers,
        )

        if "visible" in data_in:
            self._window_state.visible = bool(data_in["visible"])
        else:
            self._window_state.visible = not self._window_state.visible

        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.VOICE_EVENTS,
                    event_type="deck.visibility_toggled",
                    producer="computer.ipc",
                    payload={
                        "visible": self._window_state.visible,
                        "hotkey": "Ctrl+Shift+J",
                    },
                )
            )

        return IPCActionResponse(
            ok=True,
            action="window_toggle",
            handled_latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            data={"visible": self._window_state.visible},
        )

    async def handle_fullscreen_state(
        self,
        *,
        client_host: str,
        headers: IPCRequestHeaders,
        payload: dict[str, Any],
        raw_body: bytes | None = None,
    ) -> IPCActionResponse:
        """Handles borderless fullscreen state updates (e.g. 'Daddy's home' macro)."""
        t0 = time.perf_counter()
        body = raw_body if raw_body is not None else json.dumps(payload, separators=(",", ":")).encode("utf-8")
        await self.verify_request(
            client_host=client_host,
            method="POST",
            path="/ipc/v1/window/fullscreen",
            body_bytes=body,
            headers=headers,
        )

        self._window_state.fullscreen = bool(payload.get("fullscreen", True))
        self._window_state.borderless = bool(payload.get("borderless", True))
        if self._window_state.fullscreen:
            self._window_state.visible = True

        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.VOICE_EVENTS,
                    event_type="deck.fullscreen_changed",
                    producer="computer.ipc",
                    payload={
                        "fullscreen": self._window_state.fullscreen,
                        "borderless": self._window_state.borderless,
                        "music_enabled": False,
                    },
                )
            )

        return IPCActionResponse(
            ok=True,
            action="window_fullscreen",
            handled_latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            data={
                "fullscreen": self._window_state.fullscreen,
                "borderless": self._window_state.borderless,
                "visible": self._window_state.visible,
            },
        )


def attach_ipc_routes(app: Any, bridge: CompanionIPCBridge) -> None:
    """Mounts authenticated /ipc/v1/* endpoints onto a FastAPI application."""
    from fastapi import HTTPException, Request

    def _parse_headers(req: Request) -> tuple[str, IPCRequestHeaders]:
        client_host = req.client.host if req.client else "unknown"
        try:
            hdrs = IPCRequestHeaders(
                timestamp=int(req.headers["X-Jarvis-Timestamp"]),
                nonce=req.headers["X-Jarvis-Nonce"],
                signature=req.headers["X-Jarvis-Signature"],
                companion_id=req.headers.get("X-Jarvis-Companion-Id", "win_companion_primary"),
            )
        except Exception as exc:
            raise HTTPException(status_code=401, detail=f"Missing/invalid IPC headers: {exc}") from exc
        return client_host, hdrs

    async def _parse_json(raw: bytes) -> dict[str, Any]:
        if not raw:
            return {}
        return dict(json.loads(raw.decode("utf-8")))

    @app.post("/ipc/v1/companion/handshake")
    async def ipc_handshake(request: Request) -> dict[str, Any]:
        raw = await request.body()
        host, hdrs = _parse_headers(request)
        try:
            res = await bridge.handle_handshake(
                client_host=host, headers=hdrs, payload=await _parse_json(raw), raw_body=raw
            )
            return res.model_dump(mode="json")
        except IPCAuthenticationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @app.post("/ipc/v1/companion/heartbeat")
    async def ipc_heartbeat(request: Request) -> dict[str, Any]:
        raw = await request.body()
        host, hdrs = _parse_headers(request)
        try:
            res = await bridge.handle_heartbeat(
                client_host=host, headers=hdrs, payload=await _parse_json(raw), raw_body=raw
            )
            return res.model_dump(mode="json")
        except IPCAuthenticationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @app.post("/ipc/v1/interrupt/f9")
    async def ipc_f9(request: Request) -> dict[str, Any]:
        raw = await request.body()
        host, hdrs = _parse_headers(request)
        try:
            res = await bridge.handle_f9_interrupt(
                client_host=host, headers=hdrs, payload=await _parse_json(raw), raw_body=raw
            )
            return res.model_dump(mode="json")
        except IPCAuthenticationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @app.post("/ipc/v1/window/toggle")
    async def ipc_window_toggle(request: Request) -> dict[str, Any]:
        raw = await request.body()
        host, hdrs = _parse_headers(request)
        try:
            res = await bridge.handle_deck_toggle(
                client_host=host, headers=hdrs, payload=await _parse_json(raw), raw_body=raw
            )
            return res.model_dump(mode="json")
        except IPCAuthenticationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @app.post("/ipc/v1/window/fullscreen")
    async def ipc_window_fullscreen(request: Request) -> dict[str, Any]:
        raw = await request.body()
        host, hdrs = _parse_headers(request)
        try:
            res = await bridge.handle_fullscreen_state(
                client_host=host, headers=hdrs, payload=await _parse_json(raw), raw_body=raw
            )
            return res.model_dump(mode="json")
        except IPCAuthenticationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
