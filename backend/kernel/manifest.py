from __future__ import annotations

from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from jarvis_contracts import KernelLayer

from .validator import LAYER_RANK

LifecycleHook = Callable[[], Awaitable[None]]
HealthProbe = Callable[[], Awaitable[tuple[bool, str]]]


class ServiceState(StrEnum):
    REGISTERED = "registered"
    STARTING = "starting"
    RUNNING = "running"
    DEGRADED = "degraded"
    FAILED = "failed"
    STOPPED = "stopped"


@dataclass
class ServiceDescriptor:
    name: str
    layer: KernelLayer
    dependencies: tuple[str, ...] = ()
    required: bool = True
    description: str = ""
    startup: LifecycleHook | None = None
    shutdown: LifecycleHook | None = None
    health_check: HealthProbe | None = None
    state: ServiceState = ServiceState.REGISTERED
    last_error: str | None = None
    started_at: datetime | None = None


class BootManifestEntry(BaseModel):
    name: str
    layer: KernelLayer
    layer_rank: int
    required: bool
    dependencies: list[str]
    state: ServiceState
    description: str = ""
    last_error: str | None = None


class BootManifest(BaseModel):
    version: str = "5.4.0"
    boot_order: list[str] = Field(default_factory=list)
    services: list[BootManifestEntry] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ServiceRegistry:
    """Declarative registry enforcing dependency acyclicity and 7-layer boot order."""

    def __init__(self) -> None:
        self._services: dict[str, ServiceDescriptor] = {}

    def register(self, descriptor: ServiceDescriptor) -> None:
        if descriptor.name in self._services:
            raise ValueError(f"Service '{descriptor.name}' is already registered.")
        self._services[descriptor.name] = descriptor

    def get(self, name: str) -> ServiceDescriptor:
        if name not in self._services:
            raise KeyError(f"Unknown service '{name}'.")
        return self._services[name]

    def list_services(self) -> list[ServiceDescriptor]:
        return list(self._services.values())

    def resolve_boot_order(self) -> list[ServiceDescriptor]:
        """Resolves deterministic topological boot order grouped by layer rank."""
        in_degree: dict[str, int] = {name: 0 for name in self._services}
        dependents: dict[str, list[str]] = {name: [] for name in self._services}

        for svc in self._services.values():
            for dep_name in svc.dependencies:
                if dep_name not in self._services:
                    raise ValueError(
                        f"Service '{svc.name}' depends on unregistered service '{dep_name}'."
                    )
                dep_svc = self._services[dep_name]
                if LAYER_RANK[dep_svc.layer] > LAYER_RANK[svc.layer]:
                    raise ValueError(
                        f"Invalid layer dependency: '{svc.name}' ({svc.layer.value}) "
                        f"cannot depend on higher-layer service '{dep_name}' ({dep_svc.layer.value})."
                    )
                in_degree[svc.name] += 1
                dependents[dep_name].append(svc.name)

        ready = sorted(
            (name for name, deg in in_degree.items() if deg == 0),
            key=lambda n: (LAYER_RANK[self._services[n].layer], n),
        )
        queue: deque[str] = deque(ready)
        ordered: list[ServiceDescriptor] = []

        while queue:
            current = queue.popleft()
            ordered.append(self._services[current])

            newly_ready: list[str] = []
            for child in dependents[current]:
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    newly_ready.append(child)

            if newly_ready:
                merged = sorted(
                    list(queue) + newly_ready,
                    key=lambda n: (LAYER_RANK[self._services[n].layer], n),
                )
                queue = deque(merged)

        if len(ordered) != len(self._services):
            cycle_nodes = sorted(name for name, deg in in_degree.items() if deg > 0)
            raise ValueError(
                f"Circular service dependency detected among: {', '.join(cycle_nodes)}"
            )

        return ordered

    def build_manifest(self) -> BootManifest:
        ordered = self.resolve_boot_order()
        return BootManifest(
            boot_order=[svc.name for svc in ordered],
            services=[
                BootManifestEntry(
                    name=svc.name,
                    layer=svc.layer,
                    layer_rank=LAYER_RANK[svc.layer],
                    required=svc.required,
                    dependencies=list(svc.dependencies),
                    state=svc.state,
                    description=svc.description,
                    last_error=svc.last_error,
                )
                for svc in ordered
            ],
        )
