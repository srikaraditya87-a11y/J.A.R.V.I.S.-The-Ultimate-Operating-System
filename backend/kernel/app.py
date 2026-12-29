from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException

from .boot import JarvisKernel
from .config import KernelSettings
from .health import HealthStatus
from .validator import LAYER_RANK, PACKAGE_TO_LAYER


def create_app(kernel: JarvisKernel | None = None) -> FastAPI:
    """Builds the FastAPI application bound to a JarvisKernel lifecycle."""
    repo_root = Path(__file__).resolve().parents[2]
    active_kernel = kernel or JarvisKernel(
        settings=KernelSettings.from_env(repo_root / ".env"),
        repo_root=repo_root,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        boot_result = await active_kernel.boot()
        if not boot_result.succeeded:
            raise RuntimeError(f"J.A.R.V.I.S. kernel boot failed: {boot_result.error}")
        try:
            yield
        finally:
            await active_kernel.shutdown()

    app = FastAPI(
        title="PROJECT J.A.R.V.I.S. Core API",
        version="5.4.0",
        description="Local-first AI operating environment kernel and runtime gateway.",
        lifespan=lifespan,
    )
    app.state.kernel = active_kernel

    @app.get("/health")
    async def health_summary() -> dict[str, Any]:
        snap = await active_kernel.health_snapshot()
        return {
            "status": snap.overall_status.value,
            "required_services_ok": snap.required_services_ok,
            "degraded_count": len(snap.degraded_services),
            "unhealthy_count": len(snap.unhealthy_services),
            "checked_at": snap.checked_at.isoformat(),
        }

    @app.get("/health/detailed")
    async def health_detailed() -> dict[str, Any]:
        snap = await active_kernel.health_snapshot()
        payload = snap.model_dump(mode="json")
        if snap.overall_status == HealthStatus.UNHEALTHY:
            raise HTTPException(status_code=503, detail=payload)
        return payload

    @app.get("/kernel/manifest")
    async def kernel_manifest() -> dict[str, Any]:
        return active_kernel.get_manifest().model_dump(mode="json")

    @app.get("/kernel/layers")
    async def kernel_layers() -> dict[str, Any]:
        return {
            "order": [layer.value for layer, _ in sorted(LAYER_RANK.items(), key=lambda kv: kv[1])],
            "package_map": {pkg: layer.value for pkg, layer in PACKAGE_TO_LAYER.items()},
        }

    @app.get("/kernel/flags")
    async def kernel_flags() -> dict[str, bool]:
        return {
            flag.value: enabled
            for flag, enabled in active_kernel.settings.feature_flags.items()
        }

    return app
