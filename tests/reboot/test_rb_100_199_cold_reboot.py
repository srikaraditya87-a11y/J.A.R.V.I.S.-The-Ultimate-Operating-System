from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from jarvis_contracts import AgentDomain, TaskRecord, TaskState

from backend.bus import EventBus, register_bus_services
from backend.kernel import HealthStatus, JarvisKernel, LayerDependencyValidator
from backend.security import (
    IdempotentTaskRecovery,
    RebootProgrammeRunner,
    SecurityRuntime,
    register_security_services,
)
from backend.storage import (
    CredentialVault,
    DatabaseManager,
    LocalVectorStore,
    StorageContainer,
    register_storage_services,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_MASTER_KEY = "jarvis_rb_cold_reboot_master_key_32bytes!"


class TestRB100To199ColdRebootProgramme(unittest.IsolatedAsyncioTestCase):
    async def _boot_instance(
        self, base_dir: Path
    ) -> tuple[JarvisKernel, StorageContainer, EventBus, SecurityRuntime]:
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
            kernel, storage, bus, approval_signing_secret="rb-cold-reboot-secret"
        )
        boot = await kernel.boot()
        self.assertTrue(boot.succeeded, boot.error)
        snap = await kernel.health_snapshot()
        self.assertEqual(snap.overall_status, HealthStatus.HEALTHY)
        return kernel, storage, bus, sec

    def test_architecture_validator_clean_across_layers_0_to_2(self) -> None:
        report = LayerDependencyValidator(REPO_ROOT).validate()
        self.assertTrue(report.passed, f"Architecture violations: {report.violations}")

    async def test_full_rb_100_to_199_ten_point_cold_reboot_programme(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            runner = RebootProgrammeRunner(REPO_ROOT)

            kernel1, storage1, _, sec1 = await self._boot_instance(base)
            seeded = await runner.seed_pre_reboot_state(
                storage=storage1, approvals=sec1.approvals
            )
            await kernel1.shutdown()

            kernel2, storage2, bus2, sec2 = await self._boot_instance(base)
            try:
                report = await runner.verify_post_reboot(
                    kernel=kernel2,
                    storage=storage2,
                    bus=bus2,
                    lockdown=sec2.lockdown,
                    seeded=seeded,
                )
                self.assertEqual(len(report.checks), 10)
                for check in report.checks:
                    self.assertTrue(
                        check.passed, f"{check.check_id} ({check.name}) failed: {check.detail}"
                    )
                self.assertTrue(report.passed)
            finally:
                await kernel2.shutdown()

    async def test_uncommitted_non_idempotent_step_executes_once_then_skips_on_second_reboot(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)

            kernel1, storage1, _, _ = await self._boot_instance(base)
            task = TaskRecord(
                request_text="Send one-time report notification",
                owner_agent=AgentDomain.COMMUNICATIONS,
                state=TaskState.RUNNING,
                idempotency_key="task-once-001",
            )
            await storage1.tasks.save(task)
            await kernel1.shutdown()

            side_effect_calls = {"count": 0}

            async def _dispatch(_t: TaskRecord) -> dict[str, object]:
                side_effect_calls["count"] += 1
                return {"sent": True, "call": side_effect_calls["count"]}

            kernel2, storage2, bus2, _ = await self._boot_instance(base)
            rec2 = IdempotentTaskRecovery(storage2, bus2)
            marked = await rec2.mark_interrupted_tasks_for_recovery()
            self.assertEqual(len(marked), 1)
            updated, executed_fresh = await rec2.recover_non_idempotent_step(
                task_id=task.task_id,
                step_name="send_notification",
                step_idempotency_key="step-once-001",
                execute_side_effect=_dispatch,
            )
            self.assertTrue(executed_fresh)
            self.assertEqual(side_effect_calls["count"], 1)
            self.assertEqual(updated.state, TaskState.COMPLETED)
            await kernel2.shutdown()

            kernel3, storage3, bus3, _ = await self._boot_instance(base)
            try:
                rec3 = IdempotentTaskRecovery(storage3, bus3)
                updated2, executed_fresh2 = await rec3.recover_non_idempotent_step(
                    task_id=task.task_id,
                    step_name="send_notification",
                    step_idempotency_key="step-once-001",
                    execute_side_effect=_dispatch,
                )
                self.assertFalse(executed_fresh2)
                self.assertEqual(side_effect_calls["count"], 1)
                self.assertEqual(updated2.state, TaskState.COMPLETED)
            finally:
                await kernel3.shutdown()


if __name__ == "__main__":
    unittest.main()
