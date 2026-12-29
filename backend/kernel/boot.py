from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
import logging
from pathlib import Path
import time

from .config import KernelSettings
from .health import HealthMonitor, RecoveryManager, SystemHealthSnapshot
from .manifest import BootManifest, ServiceDescriptor, ServiceRegistry, ServiceState
from .validator import LayerDependencyValidator, ValidationReport

logger = logging.getLogger("jarvis.kernel")


@dataclass
class BootResult:
    succeeded: bool
    started_services: list[str] = field(default_factory=list)
    degraded_services: list[str] = field(default_factory=list)
    failed_required_service: str | None = None
    architecture_report: ValidationReport | None = None
    duration_ms: float = 0.0
    error: str | None = None


class JarvisKernel:
    """Central lifecycle controller for PROJECT J.A.R.V.I.S."""

    def __init__(
        self,
        settings: KernelSettings | None = None,
        repo_root: Path | None = None,
        registry: ServiceRegistry | None = None,
    ) -> None:
        self.settings = settings or KernelSettings()
        self.repo_root = (repo_root or Path(__file__).resolve().parents[2]).resolve()
        self.registry = registry or ServiceRegistry()
        self.validator = LayerDependencyValidator(self.repo_root)
        self.health = HealthMonitor(
            self.registry, probe_timeout_sec=self.settings.health_probe_timeout_sec
        )
        self.recovery = RecoveryManager(self.registry)
        self._started_order: list[ServiceDescriptor] = []
        self._is_running: bool = False
        self._last_boot_result: BootResult | None = None

    @property
    def is_running(self) -> bool:
        return self._is_running

    @property
    def last_boot_result(self) -> BootResult | None:
        return self._last_boot_result

    def register_service(self, descriptor: ServiceDescriptor) -> None:
        self.registry.register(descriptor)

    def validate_architecture(self, scan_roots: list[Path] | None = None) -> ValidationReport:
        return self.validator.validate(scan_roots=scan_roots)

    async def boot(self, scan_roots: list[Path] | None = None) -> BootResult:
        t0 = time.perf_counter()
        result = BootResult(succeeded=False)

        if self.settings.enforce_architecture_on_boot:
            arch_report = self.validate_architecture(scan_roots=scan_roots)
            result.architecture_report = arch_report
            if not arch_report.passed:
                result.error = (
                    f"Architecture validation failed with {len(arch_report.violations)} violation(s)."
                )
                result.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
                self._last_boot_result = result
                return result

        try:
            ordered = self.registry.resolve_boot_order()
        except ValueError as exc:
            result.error = str(exc)
            result.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
            self._last_boot_result = result
            return result

        self._started_order.clear()

        for svc in ordered:
            failed_deps = [
                dep
                for dep in svc.dependencies
                if self.registry.get(dep).state in {ServiceState.FAILED, ServiceState.DEGRADED}
            ]
            if failed_deps:
                msg = f"Dependency unavailable: {', '.join(failed_deps)}"
                if svc.required:
                    svc.state = ServiceState.FAILED
                    svc.last_error = msg
                    await self._rollback_started()
                    result.failed_required_service = svc.name
                    result.error = f"Required service '{svc.name}' cannot start ({msg})."
                    result.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
                    self._last_boot_result = result
                    return result
                svc.state = ServiceState.DEGRADED
                svc.last_error = msg
                result.degraded_services.append(svc.name)
                continue

            svc.state = ServiceState.STARTING
            try:
                if svc.startup is not None:
                    await asyncio.wait_for(
                        svc.startup(), timeout=self.settings.service_startup_timeout_sec
                    )
                svc.state = ServiceState.RUNNING
                svc.last_error = None
                svc.started_at = datetime.now(UTC)
                self._started_order.append(svc)
                result.started_services.append(svc.name)
            except Exception as exc:
                svc.last_error = str(exc)
                if svc.required:
                    svc.state = ServiceState.FAILED
                    logger.error("Required service '%s' failed on boot: %s", svc.name, exc)
                    await self._rollback_started()
                    result.failed_required_service = svc.name
                    result.error = f"Required service '{svc.name}' failed: {exc}"
                    result.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
                    self._last_boot_result = result
                    return result

                svc.state = ServiceState.DEGRADED
                logger.warning("Optional service '%s' degraded on boot: %s", svc.name, exc)
                result.degraded_services.append(svc.name)

        self._is_running = True
        result.succeeded = True
        result.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        self._last_boot_result = result
        return result

    async def shutdown(self) -> list[str]:
        stopped = await self._rollback_started()
        self._is_running = False
        return stopped

    async def _rollback_started(self) -> list[str]:
        stopped: list[str] = []
        for svc in reversed(self._started_order):
            try:
                if svc.shutdown is not None:
                    await asyncio.wait_for(
                        svc.shutdown(), timeout=self.settings.service_startup_timeout_sec
                    )
            except Exception as exc:
                logger.warning("Error shutting down '%s': %s", svc.name, exc)
            finally:
                svc.state = ServiceState.STOPPED
                stopped.append(svc.name)
        self._started_order.clear()
        return stopped

    def get_manifest(self) -> BootManifest:
        return self.registry.build_manifest()

    async def health_snapshot(self) -> SystemHealthSnapshot:
        return await self.health.snapshot()
