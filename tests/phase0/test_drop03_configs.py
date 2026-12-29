from __future__ import annotations

from pathlib import Path
import unittest
from zoneinfo import ZoneInfo

import yaml

from jarvis_contracts import (
    AgentDomain,
    ApprovalCategory,
    CommandDefinition,
    LiveSubscription,
    ScheduledRoutineRule,
    VisualEnvironment,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


class TestDrop03Configs(unittest.TestCase):
    def test_world_clocks_cover_six_continents_and_valid_iana_zones(self) -> None:
        raw = yaml.safe_load((REPO_ROOT / "config" / "world_clocks.yaml").read_text(encoding="utf-8"))
        clocks = raw["clocks"]
        self.assertGreaterEqual(len(clocks), 7)

        continents = {c["continent"] for c in clocks}
        self.assertEqual(
            continents,
            {"Asia", "Europe", "North America", "South America", "Africa", "Oceania"},
        )

        home_clocks = [c for c in clocks if c.get("is_home_clock")]
        self.assertEqual(len(home_clocks), 1)
        self.assertEqual(home_clocks[0]["city"], "Hyderabad")

        for clock in clocks:
            ZoneInfo(clock["iana_timezone"])

    def test_default_subscriptions_and_routines_match_layer0_contracts(self) -> None:
        raw = yaml.safe_load(
            (REPO_ROOT / "config" / "default_subscriptions.yaml").read_text(encoding="utf-8")
        )
        connectors = raw["connectors"]
        self.assertGreaterEqual(len(connectors), 7)

        subs = raw["subscriptions"]
        self.assertGreaterEqual(len(subs), 10)
        topic_keys: set[str] = set()

        for sub in subs:
            self.assertIn(sub["provider_name"], connectors)
            validated = LiveSubscription(
                category=sub["category"],
                topic_key=sub["topic_key"],
                display_label=sub["display_label"],
                provider_name=sub["provider_name"],
                threshold_pct=sub.get("threshold_pct"),
                notify_priority=sub["notify_priority"],
                speak_proactively=sub["speak_proactively"],
                pin_to_globe=sub["pin_to_globe"],
                latitude=sub.get("latitude"),
                longitude=sub.get("longitude"),
                poll_interval_seconds=sub["poll_interval_seconds"],
                enabled=sub["enabled"],
            )
            self.assertNotIn(validated.topic_key, topic_keys)
            topic_keys.add(validated.topic_key)

        routines = [ScheduledRoutineRule(**r) for r in raw["default_routines"]]
        self.assertEqual(
            {r.routine_id for r in routines},
            {"routine_morning_briefing", "routine_night_mode", "routine_two_hour_break"},
        )

    def test_voice_macros_are_30_valid_priority_commands(self) -> None:
        raw = yaml.safe_load(
            (REPO_ROOT / "backend" / "commands" / "voice_macros.yaml").read_text(encoding="utf-8")
        )
        macros = raw["macros"]
        self.assertEqual(len(macros), 30)

        seen_ids: set[str] = set()
        for item in macros:
            cmd_id = item["command_id"]
            self.assertNotIn(cmd_id, seen_ids)
            seen_ids.add(cmd_id)

            approval = (
                ApprovalCategory(item["approval_category"])
                if item.get("approval_category") is not None
                else None
            )
            cmd = CommandDefinition(
                command_id=cmd_id,
                domain=AgentDomain(item["owner_agent"]),
                name=item["name"],
                description=item["description"],
                intent_examples=tuple(item["triggers"]),
                handler_ref=item["handler_ref"],
                approval_category=approval,
                is_priority_macro=True,
                response_template=item["responses"]["mature"],
            )
            self.assertTrue(cmd.is_priority_macro)

    def test_zero_franchise_or_music_references_across_repo(self) -> None:
        """Enforces 100% original geometric identity and music-free v5.4 spec."""
        self.assertIn(VisualEnvironment.ENGINEERING_WORKSHOP, list(VisualEnvironment))

        forbidden_terms = (
            "iron man",
            "iron_man",
            "stark",
            "avengers",
            "ultron",
            "arc reactor",
            "repulsor",
            "mark 85",
            "mcu",
            "spotify",
        )
        scan_dirs = [
            REPO_ROOT / "packages" / "contracts" / "jarvis_contracts",
            REPO_ROOT / "packages" / "contracts-ts" / "src",
            REPO_ROOT / "config",
            REPO_ROOT / "backend" / "commands",
            REPO_ROOT / "docs",
        ]
        for directory in scan_dirs:
            for path in directory.rglob("*"):
                if path.is_file() and path.suffix in {".py", ".ts", ".yaml", ".yml", ".md"}:
                    text = path.read_text(encoding="utf-8").lower()
                    for term in forbidden_terms:
                        self.assertNotIn(
                            term,
                            text,
                            f"Forbidden term '{term}' found in {path.relative_to(REPO_ROOT)}",
                        )

    def test_required_governance_docs_exist(self) -> None:
        required = [
            "docs/ARCHITECTURE.md",
            "docs/DATABASE_SCHEMA.md",
            "docs/SECURITY_MODEL.md",
            "docs/FEATURE_LEDGER.md",
            "infra/docker-compose.yml",
            "infra/setup_windows.ps1",
            ".env.example",
        ]
        for rel in required:
            self.assertTrue((REPO_ROOT / rel).is_file(), f"Missing required file: {rel}")


if __name__ == "__main__":
    unittest.main()
