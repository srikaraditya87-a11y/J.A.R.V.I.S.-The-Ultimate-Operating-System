from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from jarvis_contracts import (
    AgentDomain,
    DataFreshness,
    MemoryLayer,
    ObservationTier,
    TaskState,
    VisualEnvironment,
)

from backend.agents import (
    AgentRuntime,
    register_agent_runtime_service,
    register_agents_01_08,
    register_agents_09_17,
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
TEST_MASTER_KEY = "jarvis_phase3_drop33_master_key_32bytes!"


class TestDrop33Agents09To17(unittest.IsolatedAsyncioTestCase):
    async def _boot_stack(
        self, base_dir: Path, *, include_01_08: bool = False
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
            kernel, storage, bus, approval_signing_secret="phase3-drop33-secret"
        )
        runtime = register_agent_runtime_service(kernel, storage, bus, sec)

        boot = await kernel.boot()
        self.assertTrue(boot.succeeded, boot.error)
        snap = await kernel.health_snapshot()
        self.assertEqual(snap.overall_status, HealthStatus.HEALTHY)

        if include_01_08:
            await register_agents_01_08(runtime)
        await register_agents_09_17(runtime)
        return kernel, storage, sec, runtime

    def test_layer4_agents_09_17_pass_ast_and_zero_franchise_guard(self) -> None:
        report = LayerDependencyValidator(REPO_ROOT).validate()
        self.assertTrue(report.passed, f"Architecture violations: {report.violations}")

        forbidden = ("iron man", "stark", "avengers", "ultron", "repulsor", "spotify")
        for py_file in (REPO_ROOT / "backend" / "agents").rglob("*.py"):
            text = py_file.read_text(encoding="utf-8").lower()
            for term in forbidden:
                self.assertNotIn(term, text, f"Forbidden term '{term}' in {py_file.name}")

    async def test_17_principal_agents_and_79_subagents_persist_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, storage, _, runtime = await self._boot_stack(
                Path(tmp), include_01_08=True
            )
            try:
                registered = runtime.list_registered_agents()
                self.assertEqual(len(registered), 17)
                self.assertEqual(sum(len(a.subagents) for a in registered), 79)
                persisted = await storage.agents.list_agents()
                self.assertEqual(len(persisted), 17)
            finally:
                await kernel.shutdown()

    async def test_agent09_voice_finance_tracker_market_alerts_and_trade_block(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, storage, _, runtime = await self._boot_stack(Path(tmp))
            try:
                # 1. Autonomous financial trade MUST be blocked
                t_trade = await runtime.submit_task(
                    owner_agent=AgentDomain.FINANCE,
                    request_text="Buy 10 shares of INFY right now",
                )
                res_trade = await runtime.execute_task(t_trade.task_id)
                self.assertFalse(res_trade.succeeded)
                self.assertEqual(res_trade.error, "autonomous_financial_transactions_prohibited")

                # 2. Voice Finance Tracker parses & persists real INR expense
                t_exp = await runtime.submit_task(
                    owner_agent=AgentDomain.FINANCE,
                    request_text="Log ₹450.50 for coffee and notebooks",
                    payload={"action": "log_expense", "category": "study", "payment_method": "UPI"},
                )
                res_exp = await runtime.execute_task(t_exp.task_id)
                self.assertTrue(res_exp.succeeded)
                saved = await storage.memories.list_expenses()
                self.assertEqual(len(saved), 1)
                self.assertEqual(saved[0].amount, Decimal("450.50"))
                self.assertEqual(saved[0].currency, "INR")

                # 3. Universal market ±3% alert check
                t_mkt = await runtime.submit_task(
                    owner_agent=AgentDomain.FINANCE,
                    request_text="Check watched markets",
                    payload={
                        "quotes": [
                            {"symbol": "BTCUSDT", "price": 98500, "change_pct": 3.6},
                            {"symbol": "NIFTY50", "price": 24800, "change_pct": 0.4},
                        ]
                    },
                )
                res_mkt = await runtime.execute_task(t_mkt.task_id)
                self.assertTrue(res_mkt.succeeded)
                self.assertEqual(len(res_mkt.data["alerts"]), 1)
                self.assertEqual(res_mkt.data["alerts"][0]["symbol"], "BTCUSDT")
            finally:
                await kernel.shutdown()

    async def test_agent10_universal_sports_and_honest_offline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, _, runtime = await self._boot_stack(Path(tmp))
            try:
                t_off = await runtime.submit_task(
                    owner_agent=AgentDomain.SPORTS,
                    request_text="Check live football",
                    payload={"sport": "football"},
                )
                res_off = await runtime.execute_task(t_off.task_id)
                self.assertEqual(res_off.data["status"], DataFreshness.UNAVAILABLE.value)

                t_all = await runtime.submit_task(
                    owner_agent=AgentDomain.SPORTS,
                    request_text="Track all live sports",
                    payload={
                        "sport": "all",
                        "matches": [
                            {"sport": "football", "home": "Portugal", "away": "Spain", "score": "1-0", "latest_event": "Goal Portugal 42'"},
                            {"sport": "cricket", "home": "India", "away": "Australia", "score": "215/3", "latest_event": "Century scored"},
                            {"sport": "f1", "title": "Monaco GP", "latest_event": "Safety car deployed"},
                        ],
                    },
                )
                res_all = await runtime.execute_task(t_all.task_id)
                self.assertEqual(res_all.data["sports_covered"], ["cricket", "f1", "football"])
                self.assertEqual(len(res_all.data["callouts"]), 3)
            finally:
                await kernel.shutdown()

    async def test_agent11_memory_idea_bank_habits_and_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, storage, _, runtime = await self._boot_stack(Path(tmp))
            try:
                # 1. Capture Idea Bank entry
                t_idea = await runtime.submit_task(
                    owner_agent=AgentDomain.MEMORY,
                    request_text="Capture new project idea",
                    payload={
                        "action": "capture_idea",
                        "title": "Electromagnetic Induction Lab",
                        "body": "Interactive 3D coil & magnet flux visualiser.",
                        "domain_tags": ["physics", "3d"],
                        "priority": 5,
                    },
                )
                res_idea = await runtime.execute_task(t_idea.task_id)
                self.assertTrue(res_idea.succeeded)
                self.assertEqual(len(await storage.memories.list_ideas()), 1)

                # 2. Store sensitive memory & verify vault encryption + provenance
                t_mem = await runtime.submit_task(
                    owner_agent=AgentDomain.MEMORY,
                    request_text="Store private preference",
                    payload={
                        "action": "store_memory",
                        "layer": MemoryLayer.PREFERENCE.value,
                        "title": "Study Focus Window",
                        "content": "07:30-12:30 quiet focus block.",
                        "user_approved": True,
                        "is_sensitive": True,
                    },
                )
                res_mem = await runtime.execute_task(t_mem.task_id)
                mem_id = res_mem.data["memory_id"]

                t_ver = await runtime.submit_task(
                    owner_agent=AgentDomain.MEMORY,
                    request_text="Verify memory provenance",
                    payload={"action": "verify_integrity", "memory_id": mem_id},
                )
                res_ver = await runtime.execute_task(t_ver.task_id)
                self.assertTrue(res_ver.data["is_original_source"])
                self.assertTrue(res_ver.data["is_sensitive"])

                # 3. Adaptive Query Habit Learner
                t_hab = await runtime.submit_task(
                    owner_agent=AgentDomain.MEMORY,
                    request_text="Record habit",
                    payload={"action": "query_habits", "record_query_habit": "check nifty 50"},
                )
                res_hab = await runtime.execute_task(t_hab.task_id)
                self.assertEqual(res_hab.data["top_habits"][0]["count"], 1)
            finally:
                await kernel.shutdown()

    async def test_agent12_research_contradictions_citations_and_overnight_queue(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, storage, _, runtime = await self._boot_stack(Path(tmp))
            try:
                t_res = await runtime.submit_task(
                    owner_agent=AgentDomain.RESEARCH,
                    request_text="Evaluate solid-state battery longevity",
                    payload={
                        "topic": "Solid-state battery cycle life",
                        "sources": [
                            {
                                "title": "Nature Energy 2026",
                                "url": "https://nature.com/articles/ssb-2026",
                                "claim": "Prototype achieved 1,500 cycles at 25C.",
                                "claim_key": "commercial_ready_2027",
                                "stance": "yes",
                            },
                            {
                                "title": "IEEE Review",
                                "url": "https://ieee.org/ssb-review",
                                "claim": "Mass production unlikely before 2029.",
                                "claim_key": "commercial_ready_2027",
                                "stance": "no",
                            },
                            {
                                "title": "Uncited Forum Rumour",
                                "url": "",
                                "claim": "10,000 cycles next month.",
                            },
                        ],
                    },
                )
                out = await runtime.execute_task(t_res.task_id)
                self.assertTrue(out.succeeded)
                self.assertEqual(len(out.data["citations"]), 2)
                self.assertEqual(len(out.data["unverified_claims"]), 1)
                self.assertEqual(len(out.data["contradictions"]), 1)

                # Overnight research job queues persistent is_overnight_job task
                t_night = await runtime.submit_task(
                    owner_agent=AgentDomain.RESEARCH,
                    request_text="Research cardiothoracic surgical robotics overnight",
                    payload={"overnight": True, "topic": "Cardiothoracic surgical robotics"},
                )
                night_out = await runtime.execute_task(t_night.task_id)
                self.assertTrue(night_out.succeeded)
                incomplete = await storage.tasks.list_incomplete()
                self.assertTrue(any(t.is_overnight_job for t in incomplete))
            finally:
                await kernel.shutdown()

    async def test_agents_13_14_15_scheduler_wellbeing_and_manual_layout_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, _, runtime = await self._boot_stack(Path(tmp))
            try:
                # Agent 13: 7-city IANA world clocks + 3 default routines
                t_clk = await runtime.submit_task(
                    owner_agent=AgentDomain.SCHEDULER, request_text="World clocks"
                )
                res_clk = await runtime.execute_task(t_clk.task_id)
                self.assertEqual(len(res_clk.data["clocks"]), 7)

                t_rt = await runtime.submit_task(
                    owner_agent=AgentDomain.SCHEDULER,
                    request_text="List routines",
                    payload={"action": "list_routines"},
                )
                res_rt = await runtime.execute_task(t_rt.task_id)
                self.assertEqual(len(res_rt.data["routines"]), 3)

                # Agent 14: Blocks medical diagnosis; triggers 2h break guard
                t_med = await runtime.submit_task(
                    owner_agent=AgentDomain.WELLBEING,
                    request_text="Please diagnose what disease I have from my symptoms",
                )
                res_med = await runtime.execute_task(t_med.task_id)
                self.assertFalse(res_med.succeeded)
                self.assertEqual(res_med.error, "medical_diagnosis_prohibited")

                t_brk = await runtime.submit_task(
                    owner_agent=AgentDomain.WELLBEING,
                    request_text="Check break status",
                    payload={"action": "break_check", "continuous_work_minutes": 135},
                )
                res_brk = await runtime.execute_task(t_brk.task_id)
                self.assertTrue(res_brk.data["suggest_break"])

                # Agent 15: Manual layout lock MUST block automatic adaptation
                t_save = await runtime.submit_task(
                    owner_agent=AgentDomain.INTERFACE_SECURITY,
                    request_text="Save locked deck layout",
                    payload={
                        "action": "save_layout",
                        "name": "Locked Workshop",
                        "environment": VisualEnvironment.ENGINEERING_WORKSHOP.value,
                        "manual_layout_locked": True,
                    },
                )
                self.assertTrue((await runtime.execute_task(t_save.task_id)).succeeded)

                t_auto = await runtime.submit_task(
                    owner_agent=AgentDomain.INTERFACE_SECURITY,
                    request_text="Auto switch layout",
                    payload={
                        "action": "switch_deck",
                        "environment": VisualEnvironment.NIGHT.value,
                        "automatic_adaptation": True,
                    },
                )
                res_auto = await runtime.execute_task(t_auto.task_id)
                self.assertFalse(res_auto.succeeded)
                self.assertEqual(res_auto.error, "manual_layout_locked")
            finally:
                await kernel.shutdown()

    async def test_agents_16_17_ast_code_review_and_permission_gated_vision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kernel, _, sec, runtime = await self._boot_stack(Path(tmp))
            try:
                # Agent 16: Real AST code review flags eval, bare except, and hardcoded secret
                bad_code = (
                    "api_key = 'sk_live_very_secret_key_123456'\n"
                    "def run(x):\n"
                    "    try:\n"
                    "        return eval(x)\n"
                    "    except:\n"
                    "        return None\n"
                )
                t_rev = await runtime.submit_task(
                    owner_agent=AgentDomain.CODING,
                    request_text="What am I missing in this script?",
                    payload={"action": "review", "source_code": bad_code},
                )
                res_rev = await runtime.execute_task(t_rev.task_id)
                rules = {f["rule"] for f in res_rev.data["findings"]}
                self.assertEqual(rules, {"hardcoded_secret", "unsafe_dynamic_exec", "bare_except"})

                # Agent 17: Blocks sensitive person trait inference
                t_priv = await runtime.submit_task(
                    owner_agent=AgentDomain.COMPUTER_VISION,
                    request_text="Infer emotion from face in this photo",
                )
                res_priv = await runtime.execute_task(t_priv.task_id)
                self.assertFalse(res_priv.succeeded)
                self.assertEqual(res_priv.error, "sensitive_person_inference_prohibited")

                # Agent 17: Live camera capture requires RBAC + owner SENSITIVE_ACCESS approval
                await sec.policy.grant_permission(
                    granted_by="local_owner",
                    principal=AgentDomain.COMPUTER_VISION.value,
                    capability="tool.vision.capture_frame",
                    resource_pattern="hardware:camera",
                )
                idem = "cam-capture-001"
                t_cam = await runtime.submit_task(
                    owner_agent=AgentDomain.COMPUTER_VISION,
                    request_text="Reconstruct the scene",
                    payload={
                        "use_live_camera": True,
                        "subject": "Workbench PCB",
                        "observed_labels": ["microcontroller", "copper traces"],
                        "ocr_text": "REV 2.1",
                        "estimates": ["Board width appears ~5 cm"],
                        "approval_idempotency_key": idem,
                    },
                )
                paused = await runtime.execute_task(t_cam.task_id)
                self.assertTrue(paused.requires_approval)
                assert paused.approval_id is not None

                decision = await sec.approvals.decide(
                    approval_id=paused.approval_id, actor="local_owner", approve=True
                )
                assert decision.single_use_token is not None

                resumed = await runtime.resume_after_approval(
                    t_cam.task_id,
                    approval_id=paused.approval_id,
                    approval_token=decision.single_use_token,
                    approval_idempotency_key=idem,
                )
                self.assertTrue(resumed.succeeded)
                card = resumed.data["info_card"]
                self.assertEqual(card["extracted_text"], "REV 2.1")
                tiers = {f["tier"] for f in card["findings"]}
                self.assertIn(ObservationTier.DIRECTLY_OBSERVED.value, tiers)
                self.assertIn(ObservationTier.ESTIMATED.value, tiers)
                final_task = await runtime.tasks.inspect(t_cam.task_id)
                assert final_task is not None
                self.assertEqual(final_task.state, TaskState.COMPLETED)
            finally:
                await kernel.shutdown()


if __name__ == "__main__":
    unittest.main()
