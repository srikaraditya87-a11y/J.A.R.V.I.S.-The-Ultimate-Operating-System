"""Phase 0 governance, AST layering, TS parity, and secret-safety tests."""

from __future__ import annotations

import ast
from pathlib import Path
import re
import sys
import unittest

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.contracts.enums import (
    AgentId,
    ApprovalCategory,
    ApprovalStatus,
    LiveFeedType,
    MemoryLayer,
    ModelTier,
    ServiceStatus,
    StreamChannel,
    TaskState,
    VoiceMode,
    WakeWord,
)
from backend.contracts.deck import VisualEnvironment

FORBIDDEN_LAYER0_IMPORTS = {
    "sqlalchemy",
    "redis",
    "qdrant_client",
    "psycopg",
    "psycopg2",
    "asyncpg",
    "fastapi",
    "requests",
    "httpx",
    "sqlite3",
}


class TestLayer0ImportHygiene(unittest.TestCase):
    def test_no_upward_or_forbidden_imports_in_contracts(self) -> None:
        contracts_dir = REPO_ROOT / "backend" / "contracts"
        py_files = sorted(contracts_dir.glob("*.py"))
        self.assertGreaterEqual(len(py_files), 10)

        for path in py_files:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, FORBIDDEN_LAYER0_IMPORTS, f"Forbidden import {top} in {path.name}")
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        top = node.module.split(".")[0]
                        self.assertNotIn(top, FORBIDDEN_LAYER0_IMPORTS, f"Forbidden import {top} in {path.name}")
                        # Never import from higher backend layers
                        for forbidden_prefix in (
                            "backend.storage",
                            "backend.kernel",
                            "backend.security",
                            "backend.bus",
                            "backend.orchestrator",
                            "backend.agents",
                            "backend.commands",
                            "backend.integrations",
                        ):
                            self.assertFalse(
                                node.module.startswith(forbidden_prefix),
                                f"Upward import {node.module} in {path.name}",
                            )


class TestTypeScriptParity(unittest.TestCase):
    def test_ts_enums_match_python_enums(self) -> None:
        ts_text = (REPO_ROOT / "packages" / "contracts-ts" / "src" / "index.ts").read_text(
            encoding="utf-8"
        )
        enum_map = {
            "AgentId": AgentId,
            "ApprovalCategory": ApprovalCategory,
            "ApprovalStatus": ApprovalStatus,
            "LiveFeedType": LiveFeedType,
            "MemoryLayer": MemoryLayer,
            "ModelTier": ModelTier,
            "ServiceStatus": ServiceStatus,
            "StreamChannel": StreamChannel,
            "TaskState": TaskState,
            "VisualEnvironment": VisualEnvironment,
            "VoiceMode": VoiceMode,
            "WakeWord": WakeWord,
        }
        for ts_name, py_enum in enum_map.items():
            pattern = rf"export const {ts_name}\s*=\s*\{{(.*?)\}}\s*as const;"
            match = re.search(pattern, ts_text, flags=re.DOTALL)
            self.assertIsNotNone(match, f"Missing {ts_name} in TypeScript contracts")
            block = match.group(1)
            ts_values = set(re.findall(r':\s*"([^"]+)"', block))
            py_values = {member.value for member in py_enum}
            self.assertEqual(ts_values, py_values, f"Parity mismatch for {ts_name}")

    def test_ts_locked_feature_flags_match_spec(self) -> None:
        ts_text = (REPO_ROOT / "packages" / "contracts-ts" / "src" / "index.ts").read_text(
            encoding="utf-8"
        )
        for expected in (
            "COMPANION_TALK_FIRST: true",
            "TONE_WELLBEING_PULSE: true",
            "MUSIC_CONTROLS: false",
            "LAPTOP_NAVIGATION_MODE: false",
            "CLOUD_SANDBOX: false",
        ):
            self.assertIn(expected, ts_text)


class TestInfraAndSecretSafety(unittest.TestCase):
    def test_docker_compose_core_services(self) -> None:
        compose_path = REPO_ROOT / "infra" / "docker-compose.yml"
        data = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
        services = data.get("services", {})
        for svc in ("postgres", "redis", "qdrant"):
            self.assertIn(svc, services)
            self.assertIn("healthcheck", services[svc])
            ports = services[svc].get("ports", [])
            self.assertTrue(ports, f"{svc} missing port mapping")
            for port in ports:
                self.assertTrue(
                    str(port).startswith("127.0.0.1:"),
                    f"{svc} port {port} must bind to localhost only",
                )

    def test_env_example_contains_no_real_secrets(self) -> None:
        env_text = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
        secret_keys = (
            "POSTGRES_PASSWORD=",
            "JARVIS_VAULT_MASTER_KEY=",
            "GEMINI_API_KEY=",
            "ELEVENLABS_API_KEY=",
            "GITHUB_TOKEN=",
            "WEATHER_API_KEY=",
            "NEWS_API_KEY=",
            "JARVIS_IPC_TOKEN=",
        )
        for key in secret_keys:
            matched_lines = [line for line in env_text.splitlines() if line.startswith(key)]
            self.assertEqual(len(matched_lines), 1, f"Missing {key} in .env.example")
            val = matched_lines[0].split("=", 1)[1].strip()
            self.assertTrue(
                val.startswith("CHANGE_ME_"),
                f"{key} must use a CHANGE_ME_ placeholder in .env.example",
            )


if __name__ == "__main__":
    unittest.main()
