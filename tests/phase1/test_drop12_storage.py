from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import sqlite3
import tempfile
import unittest

from jarvis_contracts import (
    AgentDomain,
    ApprovalCategory,
    ApprovalRequest,
    AuditEvent,
    DeckLayoutSnapshot,
    ExpenseRecord,
    IdeaCaptureEntry,
    MemoryLayer,
    MemoryRecord,
    ProvenanceKind,
    TaskRecord,
    TaskState,
    VisualEnvironment,
    WorkspaceId,
)

from backend.kernel import HealthStatus, JarvisKernel, LayerDependencyValidator
from backend.storage import (
    CredentialVault,
    DatabaseManager,
    EMBEDDING_DIMENSION,
    LocalVectorStore,
    TABLE_NAMES,
    VaultSecurityError,
    VectorPoint,
    register_storage_services,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_MASTER_KEY = "jarvis_local_dev_test_master_key_32bytes!"


class TestDrop12Storage(unittest.IsolatedAsyncioTestCase):
    def test_layer1_passes_7_layer_ast_validator(self) -> None:
        report = LayerDependencyValidator(REPO_ROOT).validate()
        self.assertTrue(report.passed, f"Architecture violations: {report.violations}")

    async def test_30_core_tables_migrations_and_audit_immutability(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = DatabaseManager(f"sqlite:///{Path(tmp) / 'core.db'}")
            applied_first = await db.connect(auto_migrate=True)
            self.assertEqual(
                applied_first,
                ["0001_initial_30_core_tables", "0002_indexes_and_audit_immutability"],
            )

            applied_second = await db.migrations.migrate()
            self.assertEqual(applied_second, [])

            tables = set(await db.list_tables())
            self.assertEqual(len(TABLE_NAMES), 30)
            for expected in TABLE_NAMES:
                self.assertIn(expected, tables, f"Missing table: {expected}")

            event = AuditEvent(
                actor="local_owner",
                agent_id=AgentDomain.SECURITY_PRIVACY,
                action="security.policy_check",
                resource="file:/tmp/sample.txt",
                outcome="allowed",
            )
            await db.execute(
                """
                INSERT INTO audit_events (
                    event_id, actor, agent_id, action, resource, outcome, details_json, timestamp
                ) VALUES (?, ?, ?, ?, ?, ?, '{}', ?);
                """,
                (
                    str(event.event_id),
                    event.actor,
                    event.agent_id.value if event.agent_id else None,
                    event.action,
                    event.resource,
                    event.outcome,
                    event.timestamp.isoformat(),
                ),
            )

            with self.assertRaises(sqlite3.IntegrityError):
                await db.execute(
                    "UPDATE audit_events SET outcome = 'tampered' WHERE event_id = ?;",
                    (str(event.event_id),),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                await db.execute(
                    "DELETE FROM audit_events WHERE event_id = ?;",
                    (str(event.event_id),),
                )

            await db.close()

    async def test_credential_vault_encryption_tamper_and_wrong_key_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault_path = Path(tmp) / "vault.db"
            vault = CredentialVault(vault_path, TEST_MASTER_KEY)
            await vault.open()

            meta = await vault.store_secret("gemini_api_key", "super-secret-value-12345")
            self.assertEqual(await vault.retrieve_secret(meta.vault_key_id), "super-secret-value-12345")

            raw_bytes = vault_path.read_bytes()
            self.assertNotIn(b"super-secret-value-12345", raw_bytes)
            await vault.close()

            wrong_vault = CredentialVault(vault_path, "completely_wrong_master_key_99999!")
            await wrong_vault.open()
            with self.assertRaises(VaultSecurityError):
                await wrong_vault.retrieve_secret(meta.vault_key_id)
            await wrong_vault.close()

            conn = sqlite3.connect(vault_path)
            conn.execute(
                "UPDATE vault_secrets SET ciphertext_b64 = 'AAAA' WHERE vault_key_id = ?;",
                (meta.vault_key_id,),
            )
            conn.commit()
            conn.close()

            tampered_vault = CredentialVault(vault_path, TEST_MASTER_KEY)
            await tampered_vault.open()
            with self.assertRaises(VaultSecurityError):
                await tampered_vault.retrieve_secret(meta.vault_key_id)
            await tampered_vault.close()

    async def test_vector_store_1536d_validation_and_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vec_path = Path(tmp) / "vectors.db"
            store = LocalVectorStore(vec_path)
            await store.open()

            with self.assertRaises(ValueError):
                await store.upsert(
                    VectorPoint(point_id="bad", collection="mem", vector=[0.1, 0.2, 0.3])
                )

            v1 = [1.0] + [0.0] * (EMBEDDING_DIMENSION - 1)
            v2 = [0.0, 1.0] + [0.0] * (EMBEDDING_DIMENSION - 2)
            await store.upsert(
                VectorPoint(point_id="p1", collection="mem", vector=v1, payload={"topic": "physics"})
            )
            await store.upsert(
                VectorPoint(point_id="p2", collection="mem", vector=v2, payload={"topic": "biology"})
            )
            await store.close()

            reopened = LocalVectorStore(vec_path)
            await reopened.open()
            hits = await reopened.search("mem", v1, top_k=2, min_score=0.5)
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0].point_id, "p1")
            self.assertAlmostEqual(hits[0].score, 1.0, places=5)
            await reopened.close()

    async def test_kernel_boot_and_cold_restart_persistence_across_repositories(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_dsn = f"sqlite:///{Path(tmp) / 'jarvis_core.db'}"
            vault_path = Path(tmp) / "vault.db"
            vec_path = Path(tmp) / "vectors.db"

            kernel1 = JarvisKernel(repo_root=REPO_ROOT)
            storage1 = register_storage_services(
                kernel1,
                DatabaseManager(db_dsn),
                CredentialVault(vault_path, TEST_MASTER_KEY),
                LocalVectorStore(vec_path),
            )
            boot1 = await kernel1.boot()
            self.assertTrue(boot1.succeeded, boot1.error)

            snap = await kernel1.health_snapshot()
            self.assertEqual(snap.overall_status, HealthStatus.HEALTHY)

            task = TaskRecord(
                request_text="Compile overnight research dossier",
                owner_agent=AgentDomain.RESEARCH,
                state=TaskState.RUNNING,
                idempotency_key="job-overnight-001",
                is_overnight_job=True,
            )
            await storage1.tasks.save(task)
            await storage1.tasks.record_checkpoint(
                "cp-1", task.task_id, "source_fetch", "idem-step-1", {"step": 1}, side_effect_committed=True
            )

            approval = ApprovalRequest(
                category=ApprovalCategory.DELETE_FILE,
                requesting_agent=AgentDomain.SYSTEM_CONTROL,
                command_id="system.delete_file",
                summary="Delete temporary build artifact",
                exact_action_preview={"path": "C:/temp/old.tmp"},
                idempotency_key="approval-del-001",
            )
            await storage1.approvals.save(approval)

            secret_mem = MemoryRecord(
                layer=MemoryLayer.PREFERENCE,
                provenance=ProvenanceKind.RAW_USER_INPUT,
                title="Private preference note",
                content="Sensitive personal context kept encrypted at rest",
                user_approved=True,
                is_sensitive=True,
            )
            await storage1.memories.save_memory(secret_mem)

            raw_row = await storage1.db.fetchone(
                "SELECT content, encrypted_ref_id FROM memory_records WHERE memory_id = ?;",
                (str(secret_mem.memory_id),),
            )
            self.assertIsNotNone(raw_row)
            self.assertEqual(raw_row["content"], "[ENCRYPTED_IN_VAULT]")
            self.assertIsNotNone(raw_row["encrypted_ref_id"])

            await storage1.memories.save_expense(
                ExpenseRecord(amount=Decimal("450.50"), currency="INR", category="food", description="Coffee and snacks")
            )
            await storage1.memories.save_idea(
                IdeaCaptureEntry(title="3D Physics Simulator", body="Interactive Faraday induction viewer", priority=5)
            )
            layout = DeckLayoutSnapshot(
                name="Default Home Deck",
                environment=VisualEnvironment.ENGINEERING_WORKSHOP,
                active_workspace=WorkspaceId.HOME,
                manual_layout_locked=True,
            )
            await storage1.settings.save_layout(layout)
            await storage1.settings.set_setting("personality.profile", "mature")
            await storage1.audit.append(
                AuditEvent(
                    actor="local_owner",
                    agent_id=AgentDomain.ORCHESTRATOR,
                    action="kernel.boot",
                    resource="system",
                    outcome="executed",
                )
            )

            await kernel1.shutdown()

            kernel2 = JarvisKernel(repo_root=REPO_ROOT)
            storage2 = register_storage_services(
                kernel2,
                DatabaseManager(db_dsn),
                CredentialVault(vault_path, TEST_MASTER_KEY),
                LocalVectorStore(vec_path),
            )
            boot2 = await kernel2.boot()
            self.assertTrue(boot2.succeeded, boot2.error)

            recovered_task = await storage2.tasks.get(task.task_id)
            self.assertIsNotNone(recovered_task)
            self.assertEqual(recovered_task.idempotency_key, "job-overnight-001")
            self.assertTrue(await storage2.tasks.has_committed_side_effect("idem-step-1"))

            pending_approvals = await storage2.approvals.list_pending()
            self.assertEqual(len(pending_approvals), 1)
            self.assertEqual(pending_approvals[0].approval_id, approval.approval_id)

            recovered_mem = await storage2.memories.get_memory(secret_mem.memory_id)
            self.assertIsNotNone(recovered_mem)
            self.assertEqual(
                recovered_mem.content, "Sensitive personal context kept encrypted at rest"
            )

            expenses = await storage2.memories.list_expenses()
            self.assertEqual(len(expenses), 1)
            self.assertEqual(expenses[0].amount, Decimal("450.50"))

            ideas = await storage2.memories.list_ideas()
            self.assertEqual(len(ideas), 1)
            self.assertEqual(ideas[0].title, "3D Physics Simulator")

            recovered_layout = await storage2.settings.get_layout(layout.layout_id)
            self.assertIsNotNone(recovered_layout)
            self.assertTrue(recovered_layout.manual_layout_locked)
            self.assertEqual(await storage2.settings.get_setting("personality.profile"), "mature")

            audits = await storage2.audit.list_recent()
            self.assertEqual(len(audits), 1)
            await kernel2.shutdown()


if __name__ == "__main__":
    unittest.main()
