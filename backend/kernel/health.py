from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from enum import StrEnum
import time

from pydantic import BaseModel, Field

from jarvis_contracts import KernelLayer

from .manifest import ServiceDescriptor, ServiceRegistry, ServiceState


class HealthStatus(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


class ServiceHealthReport(BaseModel):
    name: str
    layer: KernelLayer
    required: bool
    state: ServiceState
    status: HealthStatus
    detail: str
    latency_ms: float = 0.0
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class SystemHealthSnapshot(BaseModel):
    overall_status: HealthStatus
    required_services_ok: bool
    degraded_services: list[str] = Field(default_factory=list)
    unhealthy_services: list[str] = Field(default_factory=list)
    services: list[ServiceHealthReport] = Field(default_factory=list)
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class HealthMonitor:
    """Runs bounded concurrent health probes across all registered services."""

    def __init__(self, registry: ServiceRegistry, probe_timeout_sec: float = 3.0) -> None:
        self._registry = registry
        self._probe_timeout_sec = probe_timeout_sec

    async def probe_service(self, svc: ServiceDescriptor) -> ServiceHealthReport:
        t0 = time.perf_counter()

        if svc.state in {ServiceState.FAILED, ServiceState.STOPPED}:
            status = HealthStatus.UNHEALTHY if svc.required else HealthStatus.DEGRADED
            return ServiceHealthReport(
                name=svc.name,
                layer=svc.layer,
                required=svc.required,
                state=svc.state,
                status=status,
                detail=svc.last_error or f"Service is {svc.state.value}.",
                latency_ms=round((time.perf_counter() - t0) * 1000, 2),
            )

        if svc.state == ServiceState.DEGRADED:
            return ServiceHealthReport(
                name=svc.name,
                layer=svc.layer,
                required=svc.required,
                state=svc.state,
                status=HealthStatus.DEGRADED,
                detail=svc.last_error or "Optional service degraded.",
                latency_ms=round((time.perf_counter() - t0) * 1000, 2),
            )

        if svc.health_check is None:
            return ServiceHealthReport(
                name=svc.name,
                layer=svc.layer,
                required=svc.required,
                state=svc.state,
                status=HealthStatus.HEALTHY if svc.state == ServiceState.RUNNING else HealthStatus.DEGRADED,
                detail="Running (no custom probe configured).",
                latency_ms=round((time.perf_counter() - t0) * 1000, 2),
            )

        try:
            ok, detail = await asyncio.wait_for(
                svc.health_check(), timeout=self._probe_timeout_sec
            )
            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            if ok:
                return ServiceHealthReport(
                    name=svc.name,
                    layer=svc.layer,
                    required=svc.required,
                    state=svc.state,
                    status=HealthStatus.HEALTHY,
                    detail=detail,
                    latency_ms=elapsed,
                )
            return ServiceHealthReport(
                name=svc.name,
                layer=svc.layer,
                required=svc.required,
                state=ServiceState.DEGRADED if not svc.required else ServiceState.FAILED,
                status=HealthStatus.UNHEALTHY if svc.required else HealthStatus.DEGRADED,
                detail=detail,
                latency_ms=elapsed,
            )
        except Exception as exc:
            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            return ServiceHealthReport(
                name=svc.name,
                layer=svc.layer,
                required=svc.required,
                state=ServiceState.DEGRADED if not svc.required else ServiceState.FAILED,
                status=HealthStatus.UNHEALTHY if svc.required else HealthStatus.DEGRADED,
                detail=f"Health probe error: {exc}",
                latency_ms=elapsed,
            )

    async def snapshot(self) -> SystemHealthSnapshot:
        services = self._registry.list_services()
        reports = list(await asyncio.gather(*(self.probe_service(s) for s in services)))

        unhealthy = [r.name for r in reports if r.status == HealthStatus.UNHEALTHY]
        degraded = [r.name for r in reports if r.status == HealthStatus.DEGRADED]
        required_ok = all(r.status == HealthStatus.HEALTHY for r in reports if r.required)

        if not required_ok or unhealthy:
            overall = HealthStatus.UNHEALTHY
        elif degraded:
            overall = HealthStatus.DEGRADED
        else:
            overall = HealthStatus.HEALTHY

        return SystemHealthSnapshot(
            overall_status=overall,
            required_services_ok=required_ok,
            degraded_services=degraded,
            unhealthy_services=unhealthy,
            services=reports,
        )


class RecoveryManager:
    """Safely attempts bounded restart of degraded or failed services."""

    def __init__(self, registry: ServiceRegistry, max_attempts: int = 3) -> None:
        self._registry = registry
        self._max_attempts = max_attempts
        self._attempt_counts: dict[str, int] = {}

    async def recover(self, service_name: str, startup_timeout_sec: float = 15.0) -> bool:
        svc = self._registry.get(service_name)
        attempts = self._attempt_counts.get(service_name, 0)
        if attempts >= self._max_attempts:
            svc.last_error = f"Recovery exhausted after {self._max_attempts} attempts."
            return False

        self._attempt_counts[service_name] = attempts + 1
        if svc.shutdown is not None:
            try:
                await asyncio.wait_for(svc.shutdown(), timeout=startup_timeout_sec)
            except Exception:
                pass

        if svc.startup is not None:
            try:
                svc.state = ServiceState.STARTING
                await asyncio.wait_for(svc.startup(), timeout=startup_timeout_sec)
            except Exception as exc:
                svc.state = ServiceState.FAILED if svc.required else ServiceState.DEGRADED
                svc.last_error = f"Recovery failed: {exc}"
                return False

        svc.state = ServiceState.RUNNING
        svc.last_error = None
        svc.started_at = datetime.now(UTC)
        self._attempt_counts[service_name] = 0
        return True
