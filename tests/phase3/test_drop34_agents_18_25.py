from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from jarvis_contracts import AgentDomain, ConnectorStatus, TaskRecord, TaskState

from backend.agents import (
    AgentRuntime,
    register_agent_runtime_service,
    register_all_25_agents,
)
from backend.bus import EventBus, register_bus_services
from backend.kernel import HealthStatus, JarvisKernel, LayerDependencyValidator
from backend.security import SecurityRuntime, register_security_services
from backend.storage import (
    CredentialVault,
    DatabaseManager,
    LocalVectorStore,
    StorageContainer,
    register_storage_services,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_MASTER_KEY = "jarvis_phase3_drop34_master_key_32bytes!"


class TestDrop34All25AgentsAndRecovery(unittest.IsolatedAsyncioTestCase):
    async def _boot_full_25_agent_stack(
        self, base_dir: Path
    ) -> tuple[JarvisKernel, StorageContainer, SecurityRuntime, AgentRuntime]:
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
            kernel, storage, bus, approval_signing_secret="phase3-drop34-secret"
        )
        runtime = register_agent_runtime_service(kernel, storage, bus, sec)

        boot = await kernel.boot()
        self.assertTrue(boot.succeeded, boot.error)
        snap = await kernel.health_snapshot()
        self.assertEqual(snap.overall_status, HealthStatus.HEALTHY)

        await register_all_25_agents(runtime)
        return kernel, storage, sec, runtime

    def test_all_25_agents_pass_7_layer_ast_and_zero_franchise_guard(self) -> None:
        report = LayerDependencyValidator(REPO_ROOT).validate()
        self.assertTrue(report.passed, f"Architecture violations: {report.violations}")

        forbidden = (
            "iron man",
            "iron_man",
            "stark",
            "avengers",
            "ultron",
            "arc reactor",
            "repulsor",
            "mark 85",
            "spotify",
        )
        for directory in (REPO_ROOT / "backend" / "agents", REPO_ROOT / "docs"):
            for path in directory.rglob("*"):
                if path.is_file() and path.suffix in {".py", ".md"}:
                    text = path.read_text(encoding="utf-8").lower()
                    for term in forbidden:
                        self.assertNotIn(
                            term,
                            text,
                            f"Forbidden term '{term}' in {path.relative_to(REPO_ROOT)}",
                        )

    async def test_all_25_principal_agents_and_115_subagents_registered_and_persisted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, storage, _, runtime = await self._boot_full_25_agent_stack(Path(tmp))
            try:
                registered = runtime.list_registered_agents()
                self.assertEqual(len(registered), 25)
                self.assertEqual({a.agent_id for a in registered}, set(AgentDomain))
                self.assertEqual(sum(len(a.subagents) for a in registered), 115)

                persisted = await storage.agents.list_agents()
                self.assertEqual(len(persisted), 25)
                self.assertTrue((REPO_ROOT / "docs" / "AGENT_REGISTRY.md").is_file())
            finally:
                await kernel.shutdown()

    async def test_agents_18_19_20_21_engineering_automation_creative_learning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, _, runtime = await self._boot_full_25_agent_stack(Path(tmp))
            try:
                # Agent 18: Faraday's law induction (-100 * 0.02 / 0.1 = -20.0 V) + conceptual CAD flag
                t_phy = await runtime.submit_task(
                    owner_agent=AgentDomain.ENGINEERING,
                    request_text="Simulate Faraday induction",
                    payload={"action": "physics", "turns": 100, "delta_flux_wb": 0.02, "delta_t_s": 0.1},
                )
                res_phy = await runtime.execute_task(t_phy.task_id)
                self.assertTrue(res_phy.succeeded)
                self.assertAlmostEqual(res_phy.data["induced_emf_v"], -20.0, places=4)

                t_cad = await runtime.submit_task(
                    owner_agent=AgentDomain.ENGINEERING,
                    request_text="Exploded view conceptual assembly",
                    payload={"action": "cad", "components": ["frame", "coil", "sensor"]},
                )
                res_cad = await runtime.execute_task(t_cad.task_id)
                self.assertTrue(res_cad.data["is_approximate_model"])
                self.assertEqual(len(res_cad.data["layers"]), 3)

                # Agent 19: Cyclic workflow rejected; acyclic workflow saved & triggered
                t_cyc = await runtime.submit_task(
                    owner_agent=AgentDomain.AUTOMATION,
                    request_text="Build cyclic workflow",
                    payload={
                        "action": "build",
                        "name": "Bad Loop",
                        "steps": [
                            {"step_id": "a", "depends_on": ["b"], "command": "x"},
                            {"step_id": "b", "depends_on": ["a"], "command": "y"},
                        ],
                    },
                )
                res_cyc = await runtime.execute_task(t_cyc.task_id)
                self.assertFalse(res_cyc.succeeded)
                self.assertIn("Circular", res_cyc.error or "")

                t_wf = await runtime.submit_task(
                    owner_agent=AgentDomain.AUTOMATION,
                    request_text="Create morning workflow",
                    payload={
                        "action": "build",
                        "name": "Morning Prep",
                        "trigger": "morning_0800",
                        "steps": [
                            {"step_id": "s1", "command": "diag.sweep"},
                            {"step_id": "s2", "depends_on": ["s1"], "command": "briefing.compile"},
                        ],
                    },
                )
                res_wf = await runtime.execute_task(t_wf.task_id)
                self.assertTrue(res_wf.succeeded)

                # Agent 20: Creative 3D spec with original geometry + 60 FPS target
                t_cre = await runtime.submit_task(
                    owner_agent=AgentDomain.CREATIVE,
                    request_text="Design procedural neural core node",
                    payload={"action": "3d_asset", "asset_name": "neural_pulse_node"},
                )
                res_cre = await runtime.execute_task(t_cre.task_id)
                self.assertTrue(res_cre.data["asset_spec"]["is_original_geometry"])

                # Agent 21: Deterministic quiz evaluation
                t_eval = await runtime.submit_task(
                    owner_agent=AgentDomain.LEARNING,
                    request_text="Grade practice answers",
                    payload={
                        "action": "evaluate",
                        "submissions": [
                            {"given": "Faraday", "expected": "faraday"},
                            {"given": "Newton", "expected": "Lenz"},
                        ],
                    },
                )
                res_eval = await runtime.execute_task(t_eval.task_id)
                self.assertEqual(res_eval.data["accuracy_pct"], 50.0)
            finally:
                await kernel.shutdown()

    async def test_agents_22_23_24_25_data_integrations_security_and_non_music_media(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, storage, sec, runtime = await self._boot_full_25_agent_stack(Path(tmp))
            try:
                # Agent 22: Cleans nulls/bad strings & detects z-score anomaly (500.0)
                t_data = await runtime.submit_task(
                    owner_agent=AgentDomain.DATA_INTELLIGENCE,
                    request_text="Analyse sensor readings",
                    payload={
                        "title": "CPU Latency",
                        "values": [10, 11, 10, 12, None, "bad", 11, 10, 500],
                    },
                )
                res_data = await runtime.execute_task(t_data.task_id)
                self.assertTrue(res_data.succeeded)
                self.assertEqual(res_data.data["quality"]["dropped"], 2)
                self.assertEqual(len(res_data.data["stats"]["anomalies"]), 1)
                self.assertEqual(res_data.data["stats"]["anomalies"][0]["value"], 500.0)

                # Agent 23: Read-only connector rejects WRITE_TESTED & encrypts token in Vault
                t_bad_conn = await runtime.submit_task(
                    owner_agent=AgentDomain.INTEGRATIONS,
                    request_text="Register invalid read-only write test",
                    payload={
                        "action": "register",
                        "connector_id": "connector_open_meteo",
                        "capabilities": ["read"],
                        "status": ConnectorStatus.WRITE_TESTED.value,
                    },
                )
                self.assertFalse((await runtime.execute_task(t_bad_conn.task_id)).succeeded)

                t_tok = await runtime.submit_task(
                    owner_agent=AgentDomain.INTEGRATIONS,
                    request_text="Vault connector token",
                    payload={
                        "action": "token",
                        "connector_id": "connector_twelve_data",
                        "secret_value": "twelve_data_secret_xyz",
                    },
                )
                res_tok = await runtime.execute_task(t_tok.task_id)
                self.assertTrue(res_tok.succeeded)
                self.assertNotIn("twelve_data_secret_xyz", str(res_tok.data))
                self.assertEqual(
                    await storage.vault.retrieve_secret(res_tok.data["vault_key_id"]),
                    "twelve_data_secret_xyz",
                )

                # Agent 24: Emergency Lockdown activation via RBAC-authorised tool
                await sec.policy.grant_permission(
                    granted_by="local_owner",
                    principal=AgentDomain.SECURITY_PRIVACY.value,
                    capability="tool.security.activate_lockdown",
                    resource_pattern="system:lockdown",
                )
                t_lock = await runtime.submit_task(
                    owner_agent=AgentDomain.SECURITY_PRIVACY,
                    request_text="Protect the core",
                    payload={"action": "activate_lockdown", "reason": "Test emergency drill"},
                )
                res_lock = await runtime.execute_task(t_lock.task_id)
                self.assertTrue(res_lock.succeeded)
                self.assertTrue(sec.lockdown.is_active)

                # Agent 25: Music playback is strictly disabled; video bookmark works
                t_music = await runtime.submit_task(
                    owner_agent=AgentDomain.MEDIA_UTILITIES,
                    request_text="Play music playlist now",
                )
                res_music = await runtime.execute_task(t_music.task_id)
                self.assertFalse(res_music.succeeded)
                self.assertEqual(res_music.error, "music_controls_disabled")

                t_bm = await runtime.submit_task(
                    owner_agent=AgentDomain.MEDIA_UTILITIES,
                    request_text="Bookmark lecture video",
                    payload={
                        "action": "bookmark",
                        "title": "Electromagnetism Lecture 4",
                        "url": "https://example.org/lecture4",
                    },
                )
                self.assertTrue((await runtime.execute_task(t_bm.task_id)).succeeded)
            finally:
                await kernel.shutdown()

    async def test_multi_agent_orchestration_and_simulated_crash_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)

            # Boot #1: Orchestrator decomposes multi-domain prompt across Diagnostics + Engineering
            k1, storage1, _, rt1 = await self._boot_full_25_agent_stack(base)
            t_multi = await rt1.submit_task(
                owner_agent=AgentDomain.ORCHESTRATOR,
                request_text="Check CPU diagnostics and run a physics simulation",
                payload={"delegate_payload": {"action": "physics", "turns": 50, "delta_flux_wb": 0.01, "delta_t_s": 0.1}},
            )
            res_multi = await rt1.execute_task(t_multi.task_id)
            self.assertTrue(res_multi.succeeded, res_multi.error)
            delegated = res_multi.data["coordination"]["delegated_results"]
            self.assertIn(AgentDomain.DIAGNOSTICS.value, delegated)
            self.assertIn(AgentDomain.ENGINEERING.value, delegated)

            # Simulate mid-run crash on a Data Intelligence task before shutdown
            crashed = TaskRecord(
                request_text="Mid-run dataset anomaly scan",
                owner_agent=AgentDomain.DATA_INTELLIGENCE,
                state=TaskState.RUNNING,
                progress_pct=45.0,
                payload={"values": [5, 6, 5, 6, 5, 6, 100]},
            )
            await storage1.tasks.save(crashed)
            await k1.shutdown()

            # Boot #2: Interrupted task recovers cleanly from RECOVERY_PENDING -> COMPLETED
            k2, _, _, rt2 = await self._boot_full_25_agent_stack(base)
            try:
                recovered_row = await rt2.tasks.inspect(crashed.task_id)
                assert recovered_row is not None
                self.assertEqual(recovered_row.state, TaskState.RECOVERY_PENDING)

                resumed = await rt2.execute_task(crashed.task_id)
                self.assertTrue(resumed.succeeded)
                self.assertEqual(len(resumed.data["stats"]["anomalies"]), 1)
                final_row = await rt2.tasks.inspect(crashed.task_id)
                assert final_row is not None
                self.assertEqual(final_row.state, TaskState.COMPLETED)
            finally:
                await k2.shutdown()


if __name__ == "__main__":
    unittest.main()
