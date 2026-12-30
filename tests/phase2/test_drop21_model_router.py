from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from jarvis_contracts import AgentDomain, ModelRoutingProfile

from backend.bus import EventBus, register_bus_services
from backend.kernel import HealthStatus, JarvisKernel, LayerDependencyValidator
from backend.orchestrator import (
    BaseModelProvider,
    DynamicModelRouter,
    ModelMessage,
    ModelRequest,
    ModelRoutingError,
    ModelSpec,
    ProviderCompletion,
    ProviderError,
    ProviderLocality,
    RouterConfig,
    register_model_router_service,
)
from backend.security import SecurityRuntime, register_security_services
from backend.storage import (
    CredentialVault,
    DatabaseManager,
    LocalVectorStore,
    StorageContainer,
    register_storage_services,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_MASTER_KEY = "jarvis_phase2_router_master_key_32bytes!"


class _FakeProvider(BaseModelProvider):
    def __init__(
        self,
        provider_name: str,
        locality: ProviderLocality,
        *,
        fail_models: set[str] | None = None,
    ) -> None:
        self.provider_name = provider_name
        self.locality = locality
        self.fail_models = fail_models or set()
        self.calls: list[str] = []

    async def is_available(self) -> bool:
        return True

    async def generate(self, spec: ModelSpec, request: ModelRequest) -> ProviderCompletion:
        self.calls.append(spec.model_name)
        if spec.model_name in self.fail_models:
            raise ProviderError(f"Simulated outage on {spec.model_name}")
        return ProviderCompletion(
            content=f"[{self.provider_name}:{spec.model_name}] ok",
            prompt_tokens=42,
            completion_tokens=18,
            raw_model_name=spec.model_name,
        )


class TestDrop21ModelRouter(unittest.IsolatedAsyncioTestCase):
    async def _boot_router_stack(
        self,
        base_dir: Path,
        *,
        config: RouterConfig | None = None,
        ollama_fail: set[str] | None = None,
        gemini_fail: set[str] | None = None,
    ) -> tuple[
        JarvisKernel,
        StorageContainer,
        SecurityRuntime,
        DynamicModelRouter,
        _FakeProvider,
        _FakeProvider,
    ]:
        cfg = config or RouterConfig(gemini_api_key="test-gemini-key")
        kernel = JarvisKernel(repo_root=REPO_ROOT)
        storage = register_storage_services(
            kernel,
            DatabaseManager(f"sqlite:///{base_dir / 'jarvis_core.db'}"),
            CredentialVault(base_dir / "vault.db", TEST_MASTER_KEY),
            LocalVectorStore(base_dir / "vectors.db"),
        )
        bus = register_bus_services(
            kernel, EventBus(local_store_path=base_dir / "streams.db")
        )
        sec = register_security_services(
            kernel, storage, bus, approval_signing_secret="phase2-router-secret"
        )
        router = register_model_router_service(
            kernel, storage, bus, sec, config=cfg, register_default_adapters=False
        )

        fake_ollama = _FakeProvider("ollama", ProviderLocality.LOCAL, fail_models=ollama_fail)
        fake_gemini = _FakeProvider("gemini", ProviderLocality.CLOUD, fail_models=gemini_fail)
        router.register_provider(fake_ollama)
        router.register_provider(fake_gemini)
        for spec in cfg.build_default_catalog():
            router.register_model(spec)

        boot = await kernel.boot()
        self.assertTrue(boot.succeeded, boot.error)
        snap = await kernel.health_snapshot()
        self.assertEqual(snap.overall_status, HealthStatus.HEALTHY)
        return kernel, storage, sec, router, fake_ollama, fake_gemini

    def test_layer3_passes_7_layer_ast_validator(self) -> None:
        report = LayerDependencyValidator(REPO_ROOT).validate()
        self.assertTrue(report.passed, f"Architecture violations: {report.violations}")

    def test_router_config_defaults_and_dotenv_loading(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "OLLAMA_MODEL_FAST=llama3.2:3b\n"
                "OLLAMA_MODEL_BALANCED=llama3.1:8b\n"
                "OLLAMA_MODEL_ADVANCED=qwen2.5-coder:14b\n",
                encoding="utf-8",
            )
            cfg = RouterConfig.from_env(env_file)
            self.assertEqual(cfg.ollama_model_fast, "llama3.2:3b")
            self.assertEqual(cfg.ollama_model_balanced, "llama3.1:8b")
            self.assertEqual(cfg.ollama_model_advanced, "qwen2.5-coder:14b")
            catalog = cfg.build_default_catalog()
            self.assertEqual(len(catalog), 3)

    async def test_profile_selection_and_capability_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, storage, _, router, _, _ = await self._boot_router_stack(Path(tmp))
            try:
                fast_res = await router.route_and_generate(
                    ModelRequest(
                        agent_id=AgentDomain.DIAGNOSTICS,
                        profile=ModelRoutingProfile.FAST,
                        messages=[ModelMessage(role="user", content="CPU status?")],
                    )
                )
                self.assertTrue(fast_res.confirmed_by_router)
                self.assertEqual(fast_res.provider, "ollama")
                self.assertEqual(fast_res.model_name, "llama3.2:3b")
                self.assertFalse(fast_res.fallback_used)

                vision_res = await router.route_and_generate(
                    ModelRequest(
                        agent_id=AgentDomain.COMPUTER_VISION,
                        profile=ModelRoutingProfile.BALANCED,
                        requires_vision=True,
                        messages=[ModelMessage(role="user", content="Describe circuit diagram.")],
                    )
                )
                self.assertEqual(vision_res.provider, "gemini")
                self.assertEqual(vision_res.model_name, "gemini-2.5-flash")

                large_ctx_res = await router.route_and_generate(
                    ModelRequest(
                        agent_id=AgentDomain.RESEARCH,
                        profile=ModelRoutingProfile.ADVANCED,
                        estimated_input_tokens=150_000,
                        messages=[ModelMessage(role="user", content="Synthesise 10 papers.")],
                    )
                )
                self.assertEqual(large_ctx_res.provider, "gemini")
                self.assertEqual(large_ctx_res.model_name, "gemini-2.5-pro")

                ledger = await storage.model_executions.list_recent(limit=10)
                self.assertEqual(len(ledger), 3)
                self.assertTrue(all(e.succeeded for e in ledger))
            finally:
                await kernel.shutdown()

    async def test_fallback_routing_records_failed_and_confirmed_attempts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, storage, _, router, _, _ = await self._boot_router_stack(
                Path(tmp), ollama_fail={"llama3.2:3b"}
            )
            try:
                res = await router.route_and_generate(
                    ModelRequest(
                        agent_id=AgentDomain.ORCHESTRATOR,
                        profile=ModelRoutingProfile.FAST,
                        messages=[ModelMessage(role="user", content="Quick check")],
                    )
                )
                self.assertTrue(res.fallback_used)
                self.assertEqual(len(res.attempted_models), 2)
                self.assertFalse(res.attempted_models[0].succeeded)
                self.assertEqual(res.attempted_models[0].model_name, "llama3.2:3b")
                self.assertTrue(res.attempted_models[1].succeeded)
                self.assertEqual(res.model_name, res.attempted_models[1].model_name)

                ledger = await storage.model_executions.list_recent(limit=10)
                self.assertEqual(len(ledger), 2)
                self.assertEqual(sum(1 for e in ledger if not e.succeeded), 1)
                self.assertEqual(sum(1 for e in ledger if e.succeeded), 1)
            finally:
                await kernel.shutdown()

    async def test_privacy_local_only_and_emergency_lockdown_block_cloud_models(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, sec, router, _, fake_gemini = await self._boot_router_stack(
                Path(tmp), ollama_fail={"llama3.2:3b", "llama3.1:8b", "qwen2.5-coder:14b"}
            )
            try:
                with self.assertRaises(ModelRoutingError):
                    await router.route_and_generate(
                        ModelRequest(
                            agent_id=AgentDomain.MEMORY,
                            profile=ModelRoutingProfile.FAST,
                            require_local_only=True,
                            messages=[ModelMessage(role="user", content="Private note summary")],
                        )
                    )
                self.assertEqual(fake_gemini.calls, [])

                await sec.lockdown.activate(actor="local_owner", reason="Test lockdown isolation")
                with self.assertRaises(ModelRoutingError):
                    await router.route_and_generate(
                        ModelRequest(
                            agent_id=AgentDomain.RESEARCH,
                            profile=ModelRoutingProfile.ADVANCED,
                            requires_vision=True,
                            messages=[ModelMessage(role="user", content="Cloud vision call")],
                        )
                    )
                self.assertEqual(fake_gemini.calls, [])
            finally:
                await kernel.shutdown()


if __name__ == "__main__":
    unittest.main()
