"""Phase 0 tests for Layer 0 Pydantic contracts, enums, flags, and MCU macros."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

import yaml
from pydantic import ValidationError

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.contracts import (
    AgentDefinition,
    AgentExecutionRequest,
    AgentExecutionResult,
    AgentId,
    ApprovalCategory,
    ApprovalRecord,
    ApprovalStatus,
    AuditEvent,
    CommandDefinition,
    DeckLayout,
    EmbeddingMeta,
    ExpenseEntry,
    FeatureFlags,
    IdeaBankEntry,
    KernelLayer,
    KnowledgeDocument,
    LiveFeedEvent,
    LiveFeedType,
    LiveSubscription,
    McuMacroDefinition,
    MemoryLayer,
    MemoryRecord,
    ModelTier,
    MorningBriefing,
    NotificationItem,
    PermissionGrant,
    PromptGuardVerdict,
    ServiceStatus,
    StreamChannel,
    SubagentDefinition,
    TaskRecord,
    TaskState,
    TonePulseSnapshot,
    VisualEnvironment,
    VisualObject,
    VoiceEvent,
    VoiceMode,
    VoiceSessionState,
    WakeWord,
    WorldClockEntry,
    load_feature_flags,
)

NOW = datetime(2026, 12, 29, 15, 0, 0, tzinfo=timezone.utc)


class TestEnumsAndCounts(unittest.TestCase):
    def test_kernel_layer_ordering(self) -> None:
        self.assertEqual([layer.value for layer in KernelLayer], [0, 1, 2, 3, 4, 5, 6])

    def test_agent_count_is_25(self) -> None:
        self.assertEqual(len(AgentId), 25)
        self.assertEqual(AgentId.ORCHESTRATOR.value, "01_orchestrator")
        self.assertEqual(AgentId.MEDIA_UTILITIES.value, "25_media_utilities")

    def test_task_state_count_is_9(self) -> None:
        self.assertEqual(len(TaskState), 9)

    def test_approval_category_count_is_9(self) -> None:
        self.assertEqual(len(ApprovalCategory), 9)

    def test_stream_channels_match_spec(self) -> None:
        expected = {
            "jarvis:voice.events",
            "jarvis:task.lifecycle",
            "jarvis:live.feeds",
            "jarvis:security.audit",
            "jarvis:telemetry.60hz",
        }
        self.assertEqual({c.value for c in StreamChannel}, expected)

    def test_memory_layers_and_environments(self) -> None:
        self.assertEqual(len(MemoryLayer), 5)
        self.assertEqual(len(VisualEnvironment), 6)
        self.assertEqual(len(ModelTier), 3)
        self.assertEqual(len(ServiceStatus), 4)
        self.assertEqual(len(VoiceMode), 3)
        self.assertEqual(len(WakeWord), 5)
        self.assertEqual(len(LiveFeedType), 5)


class TestFeatureFlags(unittest.TestCase):
    def test_default_locked_flags(self) -> None:
        flags = load_feature_flags({})
        self.assertTrue(flags.COMPANION_TALK_FIRST)
        self.assertTrue(flags.TONE_WELLBEING_PULSE)
        self.assertFalse(flags.MUSIC_CONTROLS)
        self.assertFalse(flags.LAPTOP_NAVIGATION_MODE)
        self.assertFalse(flags.CLOUD_SANDBOX)

    def test_music_controls_stays_locked_off(self) -> None:
        flags = load_feature_flags({"FEATURE_MUSIC_CONTROLS": "true"})
        self.assertFalse(flags.MUSIC_CONTROLS)

    def test_flags_are_immutable(self) -> None:
        flags = FeatureFlags()
        with self.assertRaises(TypeError):
            flags.MUSIC_CONTROLS = True  # type: ignore[misc]


class TestSchemaValidation(unittest.TestCase):
    def test_agent_and_task_models(self) -> None:
        sub = SubagentDefinition(
            subagent_id="diag_hw",
            parent_agent_id=AgentId.DIAGNOSTICS,
            display_name="Hardware Sensor Watcher",
        )
        agent = AgentDefinition(
            agent_id=AgentId.DIAGNOSTICS,
            number=3,
            display_name="Diagnostics Agent",
            domain="diagnostics",
            subagents=[sub],
        )
        self.assertEqual(agent.number, 3)

        task = TaskRecord(
            task_id="task_0001",
            owner_agent_id=AgentId.DIAGNOSTICS,
            title="Check core services",
            created_at=NOW,
            updated_at=NOW,
        )
        self.assertEqual(task.state, TaskState.PENDING)

        req = AgentExecutionRequest(
            request_id="req_0001",
            task_id="task_0001",
            agent_id=AgentId.DIAGNOSTICS,
            intent="Run diagnostics",
        )
        res = AgentExecutionResult(
            request_id=req.request_id,
            task_id=req.task_id,
            agent_id=req.agent_id,
            state=TaskState.COMPLETED,
            summary="All core services healthy",
        )
        self.assertEqual(res.state, TaskState.COMPLETED)

    def test_extra_fields_forbidden(self) -> None:
        with self.assertRaises(ValidationError):
            CommandDefinition(
                command_id="cmd.test",
                name="Test",
                domain="system",
                owner_agent_id=AgentId.SYSTEM_CONTROL,
                description="Test command",
                unexpected_field="boom",  # type: ignore[call-arg]
            )

    def test_security_memory_voice_deck_feed_tracker_models(self) -> None:
        perm = PermissionGrant(
            permission_id="perm_01",
            principal_id="user_owner",
            category=ApprovalCategory.FILE_DESTRUCTIVE,
            allow=False,
        )
        self.assertFalse(perm.allow)

        approval = ApprovalRecord(
            approval_id="appr_01",
            idempotency_key="idem-12345678",
            category=ApprovalCategory.EXTERNAL_COMMS_SEND,
            requested_by_agent=AgentId.COMMS,
            action_summary="Send email draft",
            target_resource="gmail:draft_1",
            created_at=NOW,
        )
        self.assertEqual(approval.status, ApprovalStatus.PENDING)

        verdict = PromptGuardVerdict(allowed=True, risk_score=0.05, sanitized_text="hi")
        self.assertTrue(verdict.allowed)

        audit = AuditEvent(
            event_id="evt_01",
            actor="user_owner",
            action="approval.created",
            outcome="pending",
            occurred_at=NOW,
        )
        self.assertEqual(audit.outcome, "pending")

        mem = MemoryRecord(
            memory_id="mem_01",
            layer=MemoryLayer.PREFERENCE,
            content="Prefers concise briefings",
            source_type="user_preference",
            created_at=NOW,
            updated_at=NOW,
        )
        self.assertFalse(mem.is_summary)

        doc = KnowledgeDocument(
            document_id="doc_01",
            title="Architecture Notes",
            uri="file:///docs/ARCHITECTURE.md",
            content_hash="abc12345",
            indexed_at=NOW,
        )
        self.assertFalse(doc.verified)

        emb = EmbeddingMeta(
            embedding_id="emb_01",
            target_table="memory_records",
            target_id=mem.memory_id,
            model_name="text-embedding-3-small",
            created_at=NOW,
        )
        self.assertEqual(emb.dimension, 1536)

        ve = VoiceEvent(
            event_id="ve_01",
            session_id="vs_01",
            event_type="wake_word",
            wake_word=WakeWord.HEY_JARVIS,
            occurred_at=NOW,
        )
        self.assertTrue(ve.false_trigger_guard_passed)

        vs = VoiceSessionState(session_id="vs_01", updated_at=NOW)
        self.assertFalse(vs.j_short_wake_enabled)

        pulse = TonePulseSnapshot(snapshot_id="tp_01", captured_at=NOW)
        self.assertIn("not a medical", pulse.non_medical_disclaimer.lower())

        obj = VisualObject(object_id="orb_1", widget_type="orb", workspace="home")
        layout = DeckLayout(
            layout_id="layout_01",
            name="Default Home",
            objects=[obj],
            updated_at=NOW,
        )
        self.assertEqual(layout.environment, VisualEnvironment.HOME_ARRIVAL)

        note = NotificationItem(
            notification_id="note_01",
            title="Break Reminder",
            body="2 hours of continuous focus reached.",
            source_agent=AgentId.WELLBEING.value,
            created_at=NOW,
        )
        self.assertEqual(note.priority, 3)

        feed = LiveFeedEvent(
            feed_id="feed_01",
            feed_type=LiveFeedType.MARKETS,
            source="nse",
            headline="NIFTY tick",
            observed_at=NOW,
        )
        self.assertTrue(feed.is_live)

        sub = LiveSubscription(
            subscription_id="sub_01",
            feed_type=LiveFeedType.MARKETS,
            topic="NIFTY",
            threshold_percent=1.0,
        )
        self.assertTrue(sub.enabled)

        clock = WorldClockEntry(
            clock_id="ist",
            label="Hyderabad",
            continent="Asia",
            iana_timezone="Asia/Kolkata",
            is_primary=True,
        )
        self.assertTrue(clock.is_primary)

        expense = ExpenseEntry(
            entry_id="exp_01",
            amount=250.0,
            category="food",
            description="Lunch",
            occurred_at=NOW,
        )
        self.assertEqual(expense.currency, "INR")

        idea = IdeaBankEntry(
            idea_id="idea_01",
            title="HUD radial shortcut",
            body="Add quick keyboard focus ring.",
            created_at=NOW,
        )
        self.assertEqual(idea.title, "HUD radial shortcut")

        brief = MorningBriefing(
            briefing_id="brf_01",
            date_iso="2026-12-29",
            generated_at=NOW,
        )
        self.assertEqual(brief.date_iso, "2026-12-29")


class TestMcuMacrosYaml(unittest.TestCase):
    def test_all_macros_validate_and_respect_safety(self) -> None:
        macro_path = REPO_ROOT / "backend" / "commands" / "mcu_macros.yaml"
        raw = yaml.safe_load(macro_path.read_text(encoding="utf-8"))
        macros = [McuMacroDefinition(**entry) for entry in raw["macros"]]
        self.assertGreaterEqual(len(macros), 8)

        by_id = {m.macro_id: m for m in macros}
        self.assertEqual(len(by_id), len(macros), "Duplicate macro_id found")

        # Laptop navigation must stay disabled / gated
        laptop = by_id["mcu_use_my_laptop"]
        self.assertFalse(laptop.enabled)
        self.assertEqual(laptop.feature_flag, "LAPTOP_NAVIGATION_MODE")

        # Camera & lockdown macros must require explicit approvals
        self.assertIn(ApprovalCategory.CAMERA_CAPTURE, by_id["mcu_reconstruct_scene"].required_approvals)
        self.assertIn(ApprovalCategory.OS_SYSTEM_CHANGE, by_id["mcu_clean_slate_lockdown"].required_approvals)
        self.assertIn(ApprovalCategory.CREDENTIAL_ACCESS, by_id["mcu_clean_slate_lockdown"].required_approvals)

        # No music control macros
        for macro in macros:
            self.assertNotIn("spotify", macro.phrase.lower())
            self.assertNotIn("music", macro.macro_id.lower())


if __name__ == "__main__":
    unittest.main()
