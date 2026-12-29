from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from jarvis_contracts import FeatureFlag, KernelLayer

from backend.kernel import (
    HealthStatus,
    JarvisKernel,
    KernelSettings,
    LayerDependencyValidator,
    ServiceDescriptor,
    ServiceRegistry,
    ServiceState,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


class TestDrop11KernelStatic(unittest.TestCase):
    def test_settings_enforce_localhost_bind_and_v54_flags(self) -> None:
        settings = KernelSettings()
        self.assertEqual(settings.host, "127.0.0.1")
        self.assertTrue(settings.is_feature_enabled(FeatureFlag.COMPANION_TALK_FIRST))
        self.assertTrue(settings.is_feature_enabled(FeatureFlag.TONE_WELLBEING_PULSE))
        self.assertFalse(settings.is_feature_enabled(FeatureFlag.MUSIC_CONTROLS))
        self.assertFalse(settings.is_feature_enabled(FeatureFlag.LAPTOP_NAVIGATION_MODE))
        self.assertFalse(settings.is_feature_enabled(FeatureFlag.CLOUD_SANDBOX))

        with self.assertRaises(ValueError):
            KernelSettings(host="0.0.0.0")

    def test_real_repo_passes_7_layer_ast_validator(self) -> None:
        validator = LayerDependencyValidator(REPO_ROOT)
        report = validator.validate()
        self.assertTrue(
            report.passed,
            f"Unexpected architecture violations: {report.violations}",
        )
        self.assertGreaterEqual(report.scanned_files, 10)

    def test_ast_validator_catches_upward_and_circular_imports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "backend" / "storage").mkdir(parents=True)
            (root / "backend" / "agents").mkdir(parents=True)
            (root / "backend" / "orchestrator").mkdir(parents=True)

            # Upward violation: Layer 1 (storage) importing Layer 4 (agents)
            (root / "backend" / "storage" / "bad_repo.py").write_text(
                "import backend.agents.worker\n", encoding="utf-8"
            )
            (root / "backend" / "agents" / "worker.py").write_text(
                "x = 1\n", encoding="utf-8"
            )
            # Circular import within Layer 3: a <-> b
            (root / "backend" / "orchestrator" / "mod_a.py").write_text(
                "from . import mod_b\n", encoding="utf-8"
            )
            (root / "backend" / "orchestrator" / "mod_b.py").write_text(
                "from . import mod_a\n", encoding="utf-8"
            )

            report = LayerDependencyValidator(root).validate(
                scan_roots=[root / "backend"]
            )
            self.assertFalse(report.passed)
            kinds = {v.kind for v in report.violations}
            self.assertIn("upward_import", kinds)
            self.assertIn("circular_import", kinds)

    def test_registry_rejects_upward_and_circular_service_dependencies(self) -> None:
        reg = ServiceRegistry()
        reg.register(ServiceDescriptor(name="storage", layer=KernelLayer.STORAGE_CRYPTO, dependencies=("agents",)))
        reg.register(ServiceDescriptor(name="agents", layer=KernelLayer.AGENTS))
        with self.assertRaises(ValueError):
            reg.resolve_boot_order()

        cyc = ServiceRegistry()
        cyc.register(ServiceDescriptor(name="svc_a", layer=KernelLayer.ORCHESTRATOR, dependencies=("svc_b",)))
        cyc.register(ServiceDescriptor(name="svc_b", layer=KernelLayer.ORCHESTRATOR, dependencies=("svc_a",)))
        with self.assertRaises(ValueError):
            cyc.resolve_boot_order()


class TestDrop11KernelLifecycle(unittest.IsolatedAsyncioTestCase):
    async def test_boot_order_optional_degradation_and_reverse_shutdown(self) -> None:
        events: list[str] = []

        async def make_start(name: str, fail: bool = False) -> None:
            events.append(f"start:{name}")
            if fail:
                raise RuntimeError(f"{name} offline")

        async def make_stop(name: str) -> None:
            events.append(f"stop:{name}")

        kernel = JarvisKernel(repo_root=REPO_ROOT)
        kernel.register_service(
            ServiceDescriptor(
                name="postgres",
                layer=KernelLayer.STORAGE_CRYPTO,
                required=True,
                startup=lambda: make_start("postgres"),
                shutdown=lambda: make_stop("postgres"),
                health_check=lambda: _ok("PostgreSQL reachable"),
            )
        )
        kernel.register_service(
            ServiceDescriptor(
                name="event_bus",
                layer=KernelLayer.SECURITY_BUS,
                dependencies=("postgres",),
                required=True,
                startup=lambda: make_start("event_bus"),
                shutdown=lambda: make_stop("event_bus"),
                health_check=lambda: _ok("Redis Streams ready"),
            )
        )
        kernel.register_service(
            ServiceDescriptor(
                name="qdrant_optional",
                layer=KernelLayer.STORAGE_CRYPTO,
                required=False,
                startup=lambda: make_start("qdrant_optional", fail=True),
                shutdown=lambda: make_stop("qdrant_optional"),
            )
        )

        boot_result = await kernel.boot()
        self.assertTrue(boot_result.succeeded)
        self.assertEqual(boot_result.started_services, ["postgres", "event_bus"])
        self.assertEqual(boot_result.degraded_services, ["qdrant_optional"])

        snap = await kernel.health_snapshot()
        self.assertEqual(snap.overall_status, HealthStatus.DEGRADED)
        self.assertTrue(snap.required_services_ok)
        self.assertEqual(snap.degraded_services, ["qdrant_optional"])

        stopped = await kernel.shutdown()
        self.assertEqual(stopped, ["event_bus", "postgres"])
        self.assertFalse(kernel.is_running)

    async def test_required_service_failure_rolls_back_started_services(self) -> None:
        events: list[str] = []

        async def start_pg() -> None:
            events.append("start:pg")

        async def stop_pg() -> None:
            events.append("stop:pg")

        async def fail_redis() -> None:
            events.append("start:redis")
            raise ConnectionError("Redis refused connection")

        kernel = JarvisKernel(repo_root=REPO_ROOT)
        kernel.register_service(
            ServiceDescriptor(
                name="pg",
                layer=KernelLayer.STORAGE_CRYPTO,
                required=True,
                startup=start_pg,
                shutdown=stop_pg,
            )
        )
        kernel.register_service(
            ServiceDescriptor(
                name="redis",
                layer=KernelLayer.SECURITY_BUS,
                dependencies=("pg",),
                required=True,
                startup=fail_redis,
            )
        )

        boot_result = await kernel.boot()
        self.assertFalse(boot_result.succeeded)
        self.assertEqual(boot_result.failed_required_service, "redis")
        self.assertEqual(events, ["start:pg", "start:redis", "stop:pg"])
        self.assertEqual(kernel.registry.get("pg").state, ServiceState.STOPPED)
        self.assertEqual(kernel.registry.get("redis").state, ServiceState.FAILED)

    async def test_recovery_manager_recovers_degraded_service(self) -> None:
        attempts = {"count": 0}

        async def flaky_start() -> None:
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise RuntimeError("Transient boot glitch")

        kernel = JarvisKernel(repo_root=REPO_ROOT)
        kernel.register_service(
            ServiceDescriptor(
                name="flaky_feed",
                layer=KernelLayer.INTEGRATIONS,
                required=False,
                startup=flaky_start,
            )
        )

        boot_result = await kernel.boot()
        self.assertTrue(boot_result.succeeded)
        self.assertEqual(kernel.registry.get("flaky_feed").state, ServiceState.DEGRADED)

        recovered = await kernel.recovery.recover("flaky_feed")
        self.assertTrue(recovered)
        self.assertEqual(kernel.registry.get("flaky_feed").state, ServiceState.RUNNING)


async def _ok(msg: str) -> tuple[bool, str]:
    return True, msg


if __name__ == "__main__":
    unittest.main()
