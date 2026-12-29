"""Drop 0.2 verification tests for `packages/contracts/jarvis_contracts` (Pydantic v2)."""

from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path
import re
import sys
import unittest

from pydantic import ValidationError

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACTS_PKG_ROOT = REPO_ROOT / "packages" / "contracts"
if str(CONTRACTS_PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(CONTRACTS_PKG_ROOT))

import jarvis_contracts as jc  # noqa: E402


class TestDrop02ExportsAndModels(unittest.TestCase):
    def test_all_exports_importable(self) -> None:
        self.assertGreaterEqual(len(jc.__all__), 45)
        for name in jc.__all__:
            self.assertTrue(hasattr(jc, name), f"Missing export {name}")

    def test_memory_contracts_and_provenance(self) -> None:
        rec = jc.MemoryRecord(
            layer=jc.MemoryLayer.KNOWLEDGE,
            provenance=jc.ProvenanceKind.ORIGINAL_DOCUMENT,
            title="Kernel Spec",
            content="Strict downward imports.",
        )
        self.assertEqual(rec.embedding_dim, 1536)
        self.assertEqual(rec.version, 1)

        q = jc.MemoryQuery(query_text="kernel")
        self.assertEqual(len(q.layers), 5)

        hit = jc.MemorySearchHit(record=rec, similarity_score=0.91)
        self.assertEqual(hit.matched_via, "semantic")

    def test_voice_and_personality_contracts(self) -> None:
        ww = jc.WakeWordConfig()
        self.assertEqual(len(ww.enabled_triggers), 5)
        self.assertGreater(ww.short_trigger_idle_threshold, ww.short_trigger_active_threshold)

        params = jc.PersonalityParameters()
        self.assertEqual(params.profile, jc.PersonalityProfile.MATURE)

        session = jc.VoiceSessionState()
        self.assertEqual(session.mode, jc.ConversationMode.COMPANION_TALK_FIRST)

        interrupt = jc.SpeechInterruptEvent(source=jc.InterruptSource.GLOBAL_F9)
        self.assertTrue(interrupt.preserve_background_tasks)

    def test_deck_and_visual_intelligence(self) -> None:
        self.assertEqual(len(jc.WorkspaceId), 17)
        node = jc.VisualObjectNode(object_type="orb", label="JARVIS Core")
        self.assertEqual(node.colour_hex, "#00D4FF")

        with self.assertRaises(ValidationError):
            jc.VisualObjectNode(object_type="orb", label="Bad", colour_hex="not-a-hex")

        snap = jc.DeckLayoutSnapshot(name="Home Default", objects=[node])
        self.assertFalse(snap.manual_layout_locked)

        card = jc.HolographicInfoCard(
            subject="Circuit board",
            overall_confidence=0.82,
            findings=[
                jc.VisualFinding(
                    statement="Silkscreen U1 visible",
                    tier=jc.ObservationTier.DIRECTLY_OBSERVED,
                    confidence=0.95,
                )
            ],
            analysis_method="ocr+vision",
        )
        self.assertEqual(len(card.findings), 1)

    def test_security_contracts(self) -> None:
        req = jc.ApprovalRequest(
            category=jc.ApprovalCategory.EXTERNAL_COMMS_SEND,
            requesting_agent=jc.AgentDomain.AGENT_06_COMMUNICATIONS,
            command_id="comms.send_email",
            summary="Send draft email",
            exact_action_preview={"to": "example@example.com"},
            idempotency_key="idem-email-001",
        )
        self.assertEqual(req.status, jc.ApprovalStatus.PENDING)

        verdict = jc.PromptInjectionVerdict(
            source_origin="web_page",
            sanitized_content="clean text",
        )
        self.assertFalse(verdict.is_suspicious)

        lockdown = jc.SecurityLockdownState()
        self.assertFalse(lockdown.active)

        audit = jc.AuditEvent(
            actor="owner",
            action="approval.requested",
            resource="gmail:draft_1",
            outcome="allowed",
        )
        self.assertIsNone(audit.approval_id)

    def test_live_feeds_and_personal_trackers(self) -> None:
        sub = jc.LiveSubscription(
            category=jc.FeedCategory.MARKETS_UNIVERSAL,
            topic_key="stock:NSE:NIFTY50",
            display_label="NIFTY 50",
            provider_name="nse_feed",
        )
        snap = jc.LiveFeedSnapshot(
            subscription_id=sub.subscription_id,
            category=sub.category,
            source_name="nse_feed",
            status=jc.DataFreshness.UNAVAILABLE,
        )
        self.assertEqual(snap.status, jc.DataFreshness.UNAVAILABLE)

        rule = jc.ScheduledRoutineRule(
            routine_id="morning_briefing",
            name="8 AM Briefing",
            trigger_type="cron",
            schedule_expr="0 8 * * *",
        )
        self.assertEqual(rule.timezone, "Asia/Kolkata")

        exp = jc.ExpenseRecord(amount=Decimal("199.50"), category="food", description="Coffee")
        self.assertEqual(exp.currency, "INR")
        with self.assertRaises(ValidationError):
            jc.ExpenseRecord(amount=Decimal("0"), category="food", description="Invalid")

        idea = jc.IdeaCaptureEntry(title="HUD Shortcut", body="Radial focus menu")
        self.assertEqual(idea.priority, 3)

        pulse = jc.WellbeingTonePulse()
        self.assertIn("non-medical", pulse.disclaimer.lower())

        job = jc.OvernightResearchJob(topic="Solid-state batteries")
        self.assertEqual(job.briefing_time_local, "08:00")

        laptop = jc.LaptopNavigationSession()
        self.assertEqual(laptop.feature_status, "ON_HOLD")
        self.assertFalse(laptop.active)

    def test_zero_upward_imports_and_ts_parity(self) -> None:
        pkg_dir = CONTRACTS_PKG_ROOT / "jarvis_contracts"
        forbidden = {
            "sqlalchemy",
            "redis",
            "qdrant_client",
            "fastapi",
            "httpx",
            "requests",
            "asyncpg",
            "psycopg",
        }
        for path in sorted(pkg_dir.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], forbidden)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], forbidden)

        ts_text = (REPO_ROOT / "packages" / "contracts-ts" / "src" / "index.ts").read_text(
            encoding="utf-8"
        )
        union_map = {
            "KernelLayer": jc.KernelLayer,
            "FeatureFlag": jc.FeatureFlag,
            "AgentDomain": jc.AgentDomain,
            "TaskState": jc.TaskState,
            "ConversationMode": jc.ConversationMode,
            "VisualEnvironment": jc.VisualEnvironment,
            "WorkspaceId": jc.WorkspaceId,
            "DataFreshness": jc.DataFreshness,
        }
        for ts_name, py_enum in union_map.items():
            match = re.search(rf"export type {ts_name}\s*=\s*(.*?);", ts_text, flags=re.DOTALL)
            self.assertIsNotNone(match, f"Missing TS union {ts_name}")
            ts_values = set(re.findall(r'"([^"]+)"', match.group(1)))
            py_values = {member.value for member in py_enum}
            self.assertEqual(ts_values, py_values, f"TS parity mismatch for {ts_name}")


if __name__ == "__main__":
    unittest.main()
