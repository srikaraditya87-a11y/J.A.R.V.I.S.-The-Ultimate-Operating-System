from __future__ import annotations

import asyncio
from pathlib import Path
import tempfile
import unittest
from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ApprovalCategory,
    ModelRoutingProfile,
    SubagentDescriptor,
    TaskRecord,
    TaskState,
)

from backend.agents import (
    AgentExecutionContext,
    AgentRegistrationError,
    AgentRuntime,
    AgentTaskResult,
    BaseAgent,
    BaseSubagent,
    InvalidTaskTransitionError,
    SubagentResult,
    register_agent_runtime_service,
)
from backend.bus import EventBus, StreamChannel, register_bus_services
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
TEST_MASTER_KEY = "jarvis_phase3_runtime_master_key_32bytes!"


class _EchoSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="diag_echo_sub",
            name="Echo Diagnostics Subagent",
            parent_domain=AgentDomain.DIAGNOSTICS,
            role="Executes diagnostic ping tool.",
            allowed_tools=("diag.ping",),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        out = await ctx.invoke_tool("diag.ping", {"target": payload.get("target", "localhost")}, subagent=self.descriptor)
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Pinged {out['target']}",
            data=out,
        )


class _DiagnosticsTestAgent(BaseAgent):
    def __init__(self) -> None:
        sub = _EchoSubagent()
        desc = AgentDescriptor(
            agent_id=AgentDomain.DIAGNOSTICS,
            display_name="Diagnostics Agent",
            role="Runs real diagnostic checks.",
            default_routing=ModelRoutingProfile.FAST,
            subagents=(sub.descriptor,),
            allowed_tools=("diag.ping", "diag.purge_cache"),
        )
        super().__init__(desc, subagents=[sub])

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        mode = ctx.task.payload.get("mode", "ping")
        if mode == "sleep":
            await ctx.report_progress(25.0, ["diag_echo_sub"])
            await asyncio.sleep(float(ctx.task.payload.get("seconds", 5.0)))
            return AgentTaskResult(succeeded=True, summary="Finished sleep")

        if mode == "undeclared_tool":
            await ctx.invoke_tool("system.shell", {"cmd": "whoami"})
            return AgentTaskResult(succeeded=True, summary="Should never reach")

        if mode == "purge":
            out = await ctx.invoke_tool(
                "diag.purge_cache",
                {"scope": "temp"},
                resource="cache:temp",
                idempotency_key="purge-temp-001",
            )
            return AgentTaskResult(succeeded=True, summary="Cache purged", data=out)

        sub_res = await self.run_subagent(ctx, "diag_echo_sub", ctx.task.payload)
        await ctx.report_progress(80.0, [sub_res.subagent_id])
        return AgentTaskResult(
            succeeded=sub_res.succeeded,
            summary=sub_res.summary,
            data=sub_res.data,
            subagent_outputs={sub_res.subagent_id: sub_res.data},
        )


class _CoordinatorTestAgent(BaseAgent):
    def __init__(self) -> None:
        desc = AgentDescriptor(
            agent_id=AgentDomain.ORCHESTRATOR,
            display_name="Central Orchestrator",
            role="Delegates tasks to specialist agents.",
            default_routing=ModelRoutingProfile.BALANCED,
            allowed_tools=(),
        )
        super().__init__(desc)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        target = AgentDomain(ctx.task.payload.get("delegate_to", AgentDomain.DIAGNOSTICS.value))
        child_res = await ctx.collaborate(
            target,
            "Run delegated diagnostic check",
            payload=ctx.task.payload.get("child_payload", {"target": "core-node"}),
        )
        return AgentTaskResult(
            succeeded=child_res.succeeded,
            summary=f"Delegated -> {child_res.summary}",
            data={"child": child_res.data},
            error=child_res.error,
        )


class _LoopingAgent(BaseAgent):
    def __init__(self) -> None:
        desc = AgentDescriptor(
            agent_id=AgentDomain.RESEARCH,
            display_name="Research Loop Test Agent",
            role="Delegates back to Orchestrator to verify cycle guard.",
        )
        super().__init__(desc)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        return await ctx.collaborate(
            AgentDomain.ORCHESTRATOR,
            "Bounce back to orchestrator",
            payload={"delegate_to": AgentDomain.RESEARCH.value},
        )


class TestDrop31AgentRuntime(unittest.IsolatedAsyncioTestCase):
    async def _boot_stack(
        self, base_dir: Path
    ) -> tuple[JarvisKernel, StorageContainer, EventBus, SecurityRuntime, AgentRuntime]:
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
            kernel, storage, bus, approval_signing_secret="phase3-drop31-secret"
        )
        runtime = register_agent_runtime_service(kernel, storage, bus, sec)

        boot = await kernel.boot()
        self.assertTrue(boot.succeeded, boot.error)
        snap = await kernel.health_snapshot()
        self.assertEqual(snap.overall_status, HealthStatus.HEALTHY)
        return kernel, storage, bus, sec, runtime

    def test_layer4_passes_7_layer_ast_validator_and_zero_franchise_guard(self) -> None:
        report = LayerDependencyValidator(REPO_ROOT).validate()
        self.assertTrue(report.passed, f"Architecture violations: {report.violations}")

        forbidden = ("iron man", "stark", "avengers", "ultron", "repulsor", "spotify")
        for py_file in (REPO_ROOT / "backend" / "agents").rglob("*.py"):
            text = py_file.read_text(encoding="utf-8").lower()
            for term in forbidden:
                self.assertNotIn(term, text, f"Forbidden term '{term}' in {py_file.name}")

    async def test_nine_state_task_machine_transitions_and_illegal_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, bus, _, runtime = await self._boot_stack(Path(tmp))
            try:
                task = await runtime.tasks.create_task(
                    request_text="Inspect storage telemetry",
                    owner_agent=AgentDomain.DIAGNOSTICS,
                )
                self.assertEqual(task.state, TaskState.CREATED)

                task = await runtime.tasks.enqueue(task.task_id)
                task = await runtime.tasks.pause(task.task_id)
                self.assertEqual(task.state, TaskState.PAUSED)

                task = await runtime.tasks.resume(task.task_id)
                self.assertEqual(task.state, TaskState.QUEUED)

                task = await runtime.tasks.start(task.task_id)
                task = await runtime.tasks.fail(task.task_id, error_message="Transient fault")
                self.assertEqual(task.state, TaskState.FAILED)

                task = await runtime.tasks.retry(task.task_id)
                self.assertEqual(task.state, TaskState.QUEUED)

                task = await runtime.tasks.start(task.task_id)
                task = await runtime.tasks.complete(task.task_id, result={"ok": True})
                self.assertEqual(task.state, TaskState.COMPLETED)
                self.assertEqual(task.progress_pct, 100.0)

                with self.assertRaises(InvalidTaskTransitionError):
                    await runtime.tasks.pause(task.task_id)

                events = await bus.read_stream(StreamChannel.TASK_LIFECYCLE)
                self.assertGreaterEqual(len(events), 8)
            finally:
                await kernel.shutdown()

    async def test_tool_authorization_rbac_and_approval_pause_resume(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, _, sec, runtime = await self._boot_stack(Path(tmp))
            try:
                await runtime.register_agent(_DiagnosticsTestAgent())

                async def _ping(args: dict[str, Any]) -> dict[str, Any]:
                    return {"target": args["target"], "alive": True}

                async def _purge(args: dict[str, Any]) -> dict[str, Any]:
                    return {"purged_scope": args["scope"]}

                async def _shell(args: dict[str, Any]) -> dict[str, Any]:
                    return {"ran": args["cmd"]}

                runtime.tools.register_tool("diag.ping", _ping, description="Diagnostic ping")
                runtime.tools.register_tool(
                    "diag.purge_cache",
                    _purge,
                    description="Delete temp cache",
                    approval_category=ApprovalCategory.DELETE_FILE,
                )
                runtime.tools.register_tool("system.shell", _shell, description="Shell exec")

                t_denied = await runtime.submit_task(
                    owner_agent=AgentDomain.DIAGNOSTICS, request_text="Ping before grant"
                )
                res_denied = await runtime.execute_task(t_denied.task_id)
                self.assertFalse(res_denied.succeeded)
                self.assertIn("Default-deny", res_denied.error or "")

                await sec.policy.grant_permission(
                    granted_by="local_owner",
                    principal=AgentDomain.DIAGNOSTICS.value,
                    capability="tool.diag.*",
                    resource_pattern="*",
                )

                t_unauth = await runtime.submit_task(
                    owner_agent=AgentDomain.DIAGNOSTICS,
                    request_text="Try shell",
                    payload={"mode": "undeclared_tool"},
                )
                res_unauth = await runtime.execute_task(t_unauth.task_id)
                self.assertFalse(res_unauth.succeeded)
                self.assertIn("not declared", res_unauth.error or "")

                t_ok = await runtime.submit_task(
                    owner_agent=AgentDomain.DIAGNOSTICS,
                    request_text="Ping core",
                    payload={"target": "local-bus"},
                )
                res_ok = await runtime.execute_task(t_ok.task_id)
                self.assertTrue(res_ok.succeeded)
                self.assertEqual(res_ok.data["target"], "local-bus")

                t_purge = await runtime.submit_task(
                    owner_agent=AgentDomain.DIAGNOSTICS,
                    request_text="Purge temp cache",
                    payload={"mode": "purge"},
                )
                paused_res = await runtime.execute_task(t_purge.task_id)
                self.assertFalse(paused_res.succeeded)
                self.assertTrue(paused_res.requires_approval)
                self.assertIsNotNone(paused_res.approval_id)
                assert paused_res.approval_id is not None

                inspected = await runtime.tasks.inspect(t_purge.task_id)
                assert inspected is not None
                self.assertEqual(inspected.state, TaskState.WAITING_FOR_APPROVAL)

                decision = await sec.approvals.decide(
                    approval_id=paused_res.approval_id,
                    actor="local_owner",
                    approve=True,
                    note="Approved cache purge.",
                )
                assert decision.single_use_token is not None

                resumed_res = await runtime.resume_after_approval(
                    t_purge.task_id,
                    approval_id=paused_res.approval_id,
                    approval_token=decision.single_use_token,
                    approval_idempotency_key="purge-temp-001",
                )
                self.assertTrue(resumed_res.succeeded)
                self.assertEqual(resumed_res.data["purged_scope"], "temp")
                final_task = await runtime.tasks.inspect(t_purge.task_id)
                assert final_task is not None
                self.assertEqual(final_task.state, TaskState.COMPLETED)
            finally:
                await kernel.shutdown()

    async def test_timeout_and_live_cancellation_support(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, _, _, runtime = await self._boot_stack(Path(tmp))
            try:
                await runtime.register_agent(_DiagnosticsTestAgent())

                t_timeout = await runtime.submit_task(
                    owner_agent=AgentDomain.DIAGNOSTICS,
                    request_text="Slow check",
                    payload={"mode": "sleep", "seconds": 2.0},
                )
                res_timeout = await runtime.execute_task(t_timeout.task_id, timeout_seconds=0.05)
                self.assertFalse(res_timeout.succeeded)
                self.assertIn("timed out", (res_timeout.error or "").lower())
                row_timeout = await runtime.tasks.inspect(t_timeout.task_id)
                assert row_timeout is not None
                self.assertEqual(row_timeout.state, TaskState.FAILED)

                t_cancel = await runtime.submit_task(
                    owner_agent=AgentDomain.DIAGNOSTICS,
                    request_text="Cancellable check",
                    payload={"mode": "sleep", "seconds": 5.0},
                )
                bg = asyncio.create_task(runtime.execute_task(t_cancel.task_id))
                await asyncio.sleep(0.05)
                cancelled_task = await runtime.cancel_task(t_cancel.task_id, reason="user_aborted")
                res_cancel = await bg
                self.assertFalse(res_cancel.succeeded)
                self.assertIsNotNone(cancelled_task)
                assert cancelled_task is not None
                self.assertEqual(cancelled_task.state, TaskState.CANCELLED)
            finally:
                await kernel.shutdown()

    async def test_inter_agent_collaboration_and_cycle_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, _, sec, runtime = await self._boot_stack(Path(tmp))
            try:
                await runtime.register_agent(_CoordinatorTestAgent())
                await runtime.register_agent(_DiagnosticsTestAgent())
                await runtime.register_agent(_LoopingAgent())

                async def _ping(args: dict[str, Any]) -> dict[str, Any]:
                    return {"target": args["target"], "alive": True}

                runtime.tools.register_tool("diag.ping", _ping)
                await sec.policy.grant_permission(
                    granted_by="local_owner",
                    principal=AgentDomain.DIAGNOSTICS.value,
                    capability="tool.diag.ping",
                    resource_pattern="*",
                )

                t_collab = await runtime.submit_task(
                    owner_agent=AgentDomain.ORCHESTRATOR,
                    request_text="Coordinate health sweep",
                    payload={"delegate_to": AgentDomain.DIAGNOSTICS.value},
                )
                res_collab = await runtime.execute_task(t_collab.task_id)
                self.assertTrue(res_collab.succeeded)
                self.assertEqual(res_collab.data["child"]["target"], "core-node")

                t_cycle = await runtime.submit_task(
                    owner_agent=AgentDomain.ORCHESTRATOR,
                    request_text="Trigger circular delegation",
                    payload={"delegate_to": AgentDomain.RESEARCH.value},
                )
                res_cycle = await runtime.execute_task(t_cycle.task_id)
                self.assertFalse(res_cycle.succeeded)
                self.assertIn("Circular agent delegation", res_cycle.error or "")
            finally:
                await kernel.shutdown()

    async def test_dynamic_registration_validation_and_cold_boot_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            kernel1, storage1, _, _, runtime1 = await self._boot_stack(base)

            bad_sub = SubagentDescriptor(
                subagent_id="bad_sub",
                name="Bad Sub",
                parent_domain=AgentDomain.LEARNING,
                role="Invalid escalation",
                allowed_tools=("system.shell",),
            )
            bad_desc = AgentDescriptor(
                agent_id=AgentDomain.LEARNING,
                display_name="Bad Specialist",
                role="Test invalid",
                subagents=(bad_sub,),
                allowed_tools=(),
                is_dynamic=True,
            )

            class _BadDynamicAgent(BaseAgent):
                async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
                    return AgentTaskResult(succeeded=True, summary="noop")

            with self.assertRaises(AgentRegistrationError):
                await runtime1.register_agent(_BadDynamicAgent(bad_desc))

            interrupted = TaskRecord(
                request_text="Interrupted background job",
                owner_agent=AgentDomain.DIAGNOSTICS,
                state=TaskState.RUNNING,
                progress_pct=55.0,
            )
            await storage1.tasks.save(interrupted)
            await kernel1.shutdown()

            kernel2, _, _, _, runtime2 = await self._boot_stack(base)
            try:
                recovered = await runtime2.tasks.inspect(interrupted.task_id)
                assert recovered is not None
                self.assertEqual(recovered.state, TaskState.RECOVERY_PENDING)
            finally:
                await kernel2.shutdown()


if __name__ == "__main__":
    unittest.main()
