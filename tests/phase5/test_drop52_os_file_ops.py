from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

from jarvis_contracts import AgentDomain, ApprovalCategory, TaskState

from backend.agents import (
    AgentRuntime,
    register_agent_runtime_service,
    register_agents_01_08,
)
from backend.bus import EventBus, register_bus_services
from backend.computer import (
    ComputerRuntimeServices,
    DryRunOSAdapter,
    FileOpKind,
    FileOperationRequest,
    FileSandboxError,
    bind_windows_os_tools,
    register_computer_runtime_services,
)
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
TEST_MASTER_KEY = "jarvis_phase5_drop52_master_key_32bytes!"


class TestDrop52WindowsOSAndFileOps(unittest.IsolatedAsyncioTestCase):
    async def _boot_stack(
        self, base_dir: Path
    ) -> tuple[
        JarvisKernel,
        StorageContainer,
        SecurityRuntime,
        AgentRuntime,
        ComputerRuntimeServices,
        DryRunOSAdapter,
        Path,
        Path,
    ]:
        safe_docs = base_dir / "Documents"
        safe_docs.mkdir(parents=True, exist_ok=True)
        scratch_dir = base_dir / "scratch"
        scratch_dir.mkdir(parents=True, exist_ok=True)
        shots_dir = base_dir / "screenshots"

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
            kernel, storage, bus, approval_signing_secret="phase5-drop52-secret"
        )
        agents = register_agent_runtime_service(kernel, storage, bus, sec)
        adapter = DryRunOSAdapter()
        comp = register_computer_runtime_services(
            kernel,
            storage,
            bus,
            sec,
            allowed_roots=[safe_docs],
            os_adapter=adapter,
            screenshots_dir=shots_dir,
            scratch_dir=scratch_dir,
        )

        boot = await kernel.boot()
        self.assertTrue(boot.succeeded, boot.error)
        snap = await kernel.health_snapshot()
        self.assertEqual(snap.overall_status, HealthStatus.HEALTHY)

        await register_agents_01_08(agents)
        bind_windows_os_tools(agents, comp.windows_os, comp.file_ops, replace_existing=True)
        return kernel, storage, sec, agents, comp, adapter, safe_docs, scratch_dir

    def test_layer5_drop52_passes_7_layer_ast_and_zero_franchise_guard(self) -> None:
        report = LayerDependencyValidator(REPO_ROOT).validate()
        self.assertTrue(report.passed, f"Architecture violations: {report.violations}")

        forbidden = ("iron man", "stark", "avengers", "ultron", "arc reactor", "repulsor", "spotify")
        for py_file in (REPO_ROOT / "backend" / "computer").rglob("*.py"):
            text = py_file.read_text(encoding="utf-8").lower()
            for term in forbidden:
                self.assertNotIn(term, text, f"Forbidden term '{term}' in {py_file.name}")

    async def test_file_sandbox_blocks_system_dirs_traversal_git_env_and_vault(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            kernel, _, _, _, comp, _, safe_docs, _ = await self._boot_stack(base)
            try:
                blocked_paths = [
                    r"C:\Windows\System32\cmd.exe",
                    r"C:\Program Files\App\data.txt",
                    "/etc/passwd",
                    str(safe_docs / ".git" / "config"),
                    str(safe_docs / ".env"),
                    str(safe_docs / ".env.local"),
                    str(safe_docs / "vault.db"),
                    str(safe_docs / "private.pem"),
                    str(safe_docs / ".." / "outside_root.txt"),
                ]
                for bad in blocked_paths:
                    with self.assertRaises(FileSandboxError, msg=f"Should have blocked: {bad}"):
                        comp.file_ops.validate_sandbox_path(bad)
            finally:
                await kernel.shutdown()

    async def test_nine_step_non_destructive_move_and_search_verify_on_disk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            kernel, _, sec, _, comp, _, safe_docs, _ = await self._boot_stack(base)
            try:
                await sec.policy.grant_permission(
                    granted_by="local_owner",
                    principal=AgentDomain.SYSTEM_CONTROL.value,
                    capability="file.*",
                    resource_pattern="*",
                )

                src = safe_docs / "report_draft.txt"
                src.write_text("Physics simulation notes v1", encoding="utf-8")
                dst = safe_docs / "archive" / "report_draft.txt"

                res = await comp.file_ops.execute(
                    FileOperationRequest(
                        operation=FileOpKind.MOVE,
                        source_path=str(src),
                        destination_path=str(dst),
                    )
                )
                self.assertTrue(res.succeeded, res.error)
                self.assertTrue(res.verified_on_disk)
                self.assertFalse(src.exists())
                self.assertTrue(dst.is_file())
                self.assertIsNotNone(res.checksum_sha256)
                self.assertEqual([s.step_number for s in res.steps], list(range(1, 10)))

                search_res = await comp.file_ops.execute(
                    FileOperationRequest(
                        operation=FileOpKind.SEARCH,
                        source_path=str(safe_docs),
                        search_pattern="*report*",
                    )
                )
                self.assertTrue(search_res.succeeded)
                self.assertIn(str(dst.resolve()), search_res.candidates)
            finally:
                await kernel.shutdown()

    async def test_destructive_delete_and_overwrite_require_owner_approval(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            kernel, _, sec, _, comp, _, safe_docs, _ = await self._boot_stack(base)
            try:
                await sec.policy.grant_permission(
                    granted_by="local_owner",
                    principal=AgentDomain.SYSTEM_CONTROL.value,
                    capability="file.*",
                    resource_pattern="*",
                )

                existing = safe_docs / "notes.txt"
                existing.write_text("Original content", encoding="utf-8")

                paused_ow = await comp.file_ops.execute(
                    FileOperationRequest(
                        operation=FileOpKind.WRITE,
                        destination_path=str(existing),
                        content_text="Updated content",
                        idempotency_key="ow-notes-001",
                    )
                )
                self.assertFalse(paused_ow.succeeded)
                self.assertTrue(paused_ow.requires_approval)
                self.assertEqual(paused_ow.approval_category, ApprovalCategory.OVERWRITE_FILE)
                self.assertEqual(existing.read_text(encoding="utf-8"), "Original content")
                assert paused_ow.approval_id is not None

                apv_ow = await sec.approvals.decide(
                    approval_id=paused_ow.approval_id, actor="local_owner", approve=True
                )
                assert apv_ow.single_use_token is not None

                done_ow = await comp.file_ops.execute(
                    FileOperationRequest(
                        operation=FileOpKind.WRITE,
                        destination_path=str(existing),
                        content_text="Updated content",
                        idempotency_key="ow-notes-001",
                        approval_id=paused_ow.approval_id,
                        approval_token=apv_ow.single_use_token,
                    )
                )
                self.assertTrue(done_ow.succeeded)
                self.assertEqual(existing.read_text(encoding="utf-8"), "Updated content")

                paused_del = await comp.file_ops.execute(
                    FileOperationRequest(
                        operation=FileOpKind.DELETE,
                        source_path=str(existing),
                        idempotency_key="del-notes-001",
                    )
                )
                self.assertFalse(paused_del.succeeded)
                self.assertTrue(paused_del.requires_approval)
                self.assertEqual(paused_del.approval_category, ApprovalCategory.DELETE_FILE)
                self.assertTrue(existing.exists())
                assert paused_del.approval_id is not None

                apv_del = await sec.approvals.decide(
                    approval_id=paused_del.approval_id, actor="local_owner", approve=True
                )
                assert apv_del.single_use_token is not None

                done_del = await comp.file_ops.execute(
                    FileOperationRequest(
                        operation=FileOpKind.DELETE,
                        source_path=str(existing),
                        idempotency_key="del-notes-001",
                        approval_id=paused_del.approval_id,
                        approval_token=apv_del.single_use_token,
                    )
                )
                self.assertTrue(done_del.succeeded)
                self.assertTrue(done_del.verified_on_disk)
                self.assertFalse(existing.exists())
            finally:
                await kernel.shutdown()

    async def test_windows_os_operator_wired_to_agent02_allowlist_screenshot_and_clean_slate(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            kernel, _, sec, agents, comp, adapter, _, scratch_dir = await self._boot_stack(base)
            try:
                await sec.policy.grant_permission(
                    granted_by="local_owner",
                    principal=AgentDomain.SYSTEM_CONTROL.value,
                    capability="tool.system.*",
                    resource_pattern="*",
                )

                t_vol = await agents.submit_task(
                    owner_agent=AgentDomain.SYSTEM_CONTROL,
                    request_text="Set volume to 25%",
                    payload={"action": "set_volume", "level_pct": 25, "mute": False},
                )
                res_vol = await agents.execute_task(t_vol.task_id)
                self.assertTrue(res_vol.succeeded)
                self.assertEqual(adapter.volume_pct, 25)

                t_shot = await agents.submit_task(
                    owner_agent=AgentDomain.SYSTEM_CONTROL,
                    request_text="Take a screenshot",
                    payload={"action": "screenshot", "region": "full"},
                )
                res_shot = await agents.execute_task(t_shot.task_id)
                self.assertTrue(res_shot.succeeded)
                self.assertTrue(Path(res_shot.data["path"]).is_file())

                t_app_ok = await agents.submit_task(
                    owner_agent=AgentDomain.SYSTEM_CONTROL,
                    request_text="Open VS Code",
                    payload={"action": "launch_app", "app_name": "vscode"},
                )
                self.assertTrue((await agents.execute_task(t_app_ok.task_id)).succeeded)
                self.assertEqual(adapter.launched[-1][0], "code")

                t_app_bad = await agents.submit_task(
                    owner_agent=AgentDomain.SYSTEM_CONTROL,
                    request_text="Inject shell command",
                    payload={"action": "launch_app", "app_name": "notepad && whoami"},
                )
                res_bad = await agents.execute_task(t_app_bad.task_id)
                self.assertFalse(res_bad.succeeded)
                self.assertIn("unsafe", (res_bad.error or "").lower())

                with self.assertRaises(PermissionError):
                    await comp.windows_os.terminate_process(os.getpid())

                with self.assertRaises(PermissionError):
                    await comp.windows_os.handle_cursor_navigation("click", 200, 300)

                temp_file = scratch_dir / "ephemeral.tmp"
                temp_file.write_text("scratch", encoding="utf-8")
                idem = "clean-slate-real-001"

                t_cs = await agents.submit_task(
                    owner_agent=AgentDomain.SYSTEM_CONTROL,
                    request_text="Initiate Clean Slate",
                    payload={"action": "clean_slate", "approval_idempotency_key": idem},
                )
                paused_cs = await agents.execute_task(t_cs.task_id)
                self.assertTrue(paused_cs.requires_approval)
                self.assertTrue(temp_file.exists())
                assert paused_cs.approval_id is not None

                apv_cs = await sec.approvals.decide(
                    approval_id=paused_cs.approval_id, actor="local_owner", approve=True
                )
                assert apv_cs.single_use_token is not None

                resumed_cs = await agents.resume_after_approval(
                    t_cs.task_id,
                    approval_id=paused_cs.approval_id,
                    approval_token=apv_cs.single_use_token,
                    approval_idempotency_key=idem,
                )
                self.assertTrue(resumed_cs.succeeded)
                self.assertEqual(resumed_cs.data["removed_scratch_items"], 1)
                self.assertFalse(temp_file.exists())
                final_task = await agents.tasks.inspect(t_cs.task_id)
                assert final_task is not None
                self.assertEqual(final_task.state, TaskState.COMPLETED)
            finally:
                await kernel.shutdown()


if __name__ == "__main__":
    unittest.main()
