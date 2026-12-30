from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
import json
from typing import Any
from uuid import UUID

from jarvis_contracts import (
    AgentDomain,
    ApprovalCategory,
    ApprovalRequest,
    ApprovalStatus,
    AuditEvent,
    DeckLayoutSnapshot,
    ExpenseRecord,
    IdeaCaptureEntry,
    MemoryLayer,
    MemoryRecord,
    ProvenanceKind,
    TaskRecord,
    TaskState,
)

from .crypto import CredentialVault
from .database import DatabaseManager


class TaskRepository:
    """Persists tasks and idempotent recovery checkpoints for cold-reboot safety."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    async def save(self, task: TaskRecord) -> None:
        await self._db.execute(
            """
            INSERT INTO tasks (
                task_id, parent_task_id, request_text, owner_agent, assigned_subagents_json,
                state, priority, progress_pct, idempotency_key, is_overnight_job,
                payload_json, result_json, error_message, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(task_id) DO UPDATE SET
                assigned_subagents_json = excluded.assigned_subagents_json,
                state = excluded.state,
                priority = excluded.priority,
                progress_pct = excluded.progress_pct,
                payload_json = excluded.payload_json,
                result_json = excluded.result_json,
                error_message = excluded.error_message,
                updated_at = excluded.updated_at;
            """,
            (
                str(task.task_id),
                str(task.parent_task_id) if task.parent_task_id else None,
                task.request_text,
                task.owner_agent.value,
                json.dumps(task.assigned_subagents),
                task.state.value,
                task.priority,
                task.progress_pct,
                task.idempotency_key,
                int(task.is_overnight_job),
                json.dumps(task.payload),
                json.dumps(task.result) if task.result is not None else None,
                task.error_message,
                task.created_at.isoformat(),
                task.updated_at.isoformat(),
            ),
        )

    async def get(self, task_id: UUID) -> TaskRecord | None:
        row = await self._db.fetchone("SELECT * FROM tasks WHERE task_id = ?;", (str(task_id),))
        return self._row_to_task(row) if row else None

    async def get_by_idempotency_key(self, key: str) -> TaskRecord | None:
        row = await self._db.fetchone("SELECT * FROM tasks WHERE idempotency_key = ?;", (key,))
        return self._row_to_task(row) if row else None

    async def list_incomplete(self) -> list[TaskRecord]:
        rows = await self._db.fetchall(
            """
            SELECT * FROM tasks
            WHERE state IN ('created', 'queued', 'running', 'waiting_for_approval', 'paused', 'recovery_pending')
            ORDER BY priority DESC, created_at ASC;
            """
        )
        return [self._row_to_task(r) for r in rows]

    async def record_checkpoint(
        self,
        checkpoint_id: str,
        task_id: UUID,
        step_name: str,
        idempotency_key: str,
        state_snapshot: dict[str, Any],
        side_effect_committed: bool = False,
    ) -> None:
        await self._db.execute(
            """
            INSERT INTO recovery_checkpoints (
                checkpoint_id, task_id, step_name, idempotency_key,
                state_snapshot_json, side_effect_committed, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                checkpoint_id,
                str(task_id),
                step_name,
                idempotency_key,
                json.dumps(state_snapshot),
                int(side_effect_committed),
                datetime.now(UTC).isoformat(),
            ),
        )

    async def has_committed_side_effect(self, idempotency_key: str) -> bool:
        row = await self._db.fetchone(
            """
            SELECT 1 AS hit FROM recovery_checkpoints
            WHERE idempotency_key = ? AND side_effect_committed = 1
            LIMIT 1;
            """,
            (idempotency_key,),
        )
        return row is not None

    @staticmethod
    def _row_to_task(row: dict[str, Any]) -> TaskRecord:
        return TaskRecord(
            task_id=UUID(str(row["task_id"])),
            parent_task_id=UUID(str(row["parent_task_id"])) if row["parent_task_id"] else None,
            request_text=str(row["request_text"]),
            owner_agent=AgentDomain(str(row["owner_agent"])),
            assigned_subagents=json.loads(str(row["assigned_subagents_json"])),
            state=TaskState(str(row["state"])),
            priority=int(row["priority"]),
            progress_pct=float(row["progress_pct"]),
            idempotency_key=row["idempotency_key"],
            is_overnight_job=bool(row["is_overnight_job"]),
            payload=json.loads(str(row["payload_json"])),
            result=json.loads(str(row["result_json"])) if row["result_json"] is not None else None,
            error_message=row["error_message"],
            created_at=datetime.fromisoformat(str(row["created_at"])),
            updated_at=datetime.fromisoformat(str(row["updated_at"])),
        )


class ApprovalRepository:
    """Persists 9-category approval gates across restarts."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    async def save(self, approval: ApprovalRequest) -> None:
        await self._db.execute(
            """
            INSERT INTO approvals (
                approval_id, category, requesting_agent, command_id, summary,
                exact_action_preview_json, idempotency_key, status,
                requested_at, decided_at, expires_at, decision_note
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(approval_id) DO UPDATE SET
                status = excluded.status,
                decided_at = excluded.decided_at,
                decision_note = excluded.decision_note;
            """,
            (
                str(approval.approval_id),
                approval.category.value,
                approval.requesting_agent.value,
                approval.command_id,
                approval.summary,
                json.dumps(approval.exact_action_preview),
                approval.idempotency_key,
                approval.status.value,
                approval.requested_at.isoformat(),
                approval.decided_at.isoformat() if approval.decided_at else None,
                approval.expires_at.isoformat() if approval.expires_at else None,
                approval.decision_note,
            ),
        )

    async def get(self, approval_id: UUID) -> ApprovalRequest | None:
        row = await self._db.fetchone(
            "SELECT * FROM approvals WHERE approval_id = ?;", (str(approval_id),)
        )
        return self._row_to_approval(row) if row else None

    async def list_pending(self) -> list[ApprovalRequest]:
        rows = await self._db.fetchall(
            "SELECT * FROM approvals WHERE status = 'pending' ORDER BY requested_at ASC;"
        )
        return [self._row_to_approval(r) for r in rows]

    @staticmethod
    def _row_to_approval(row: dict[str, Any]) -> ApprovalRequest:
        return ApprovalRequest(
            approval_id=UUID(str(row["approval_id"])),
            category=ApprovalCategory(str(row["category"])),
            requesting_agent=AgentDomain(str(row["requesting_agent"])),
            command_id=str(row["command_id"]),
            summary=str(row["summary"]),
            exact_action_preview=json.loads(str(row["exact_action_preview_json"])),
            idempotency_key=str(row["idempotency_key"]),
            status=ApprovalStatus(str(row["status"])),
            requested_at=datetime.fromisoformat(str(row["requested_at"])),
            decided_at=datetime.fromisoformat(str(row["decided_at"])) if row["decided_at"] else None,
            expires_at=datetime.fromisoformat(str(row["expires_at"])) if row["expires_at"] else None,
            decision_note=row["decision_note"],
        )


class MemoryRepository:
    """Persists 5-layer memories (encrypting sensitive content in Vault) + Trackers."""

    def __init__(self, db: DatabaseManager, vault: CredentialVault) -> None:
        self._db = db
        self._vault = vault

    async def save_memory(self, record: MemoryRecord) -> None:
        encrypted_ref_id: str | None = None
        stored_content = record.content

        if record.is_sensitive:
            vault_key = f"mem_{record.memory_id.hex}"
            await self._vault.store_secret(
                label=f"sensitive_memory:{record.layer.value}",
                secret_value=record.content,
                vault_key_id=vault_key,
            )
            encrypted_ref_id = vault_key
            stored_content = "[ENCRYPTED_IN_VAULT]"

        await self._db.execute(
            """
            INSERT INTO memory_records (
                memory_id, layer, provenance, title, content, encrypted_ref_id,
                project_id, source_ref, tags_json, user_approved, is_sensitive,
                version, embedding_model, embedding_dim, metadata_json,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(memory_id) DO UPDATE SET
                title = excluded.title,
                content = excluded.content,
                encrypted_ref_id = excluded.encrypted_ref_id,
                tags_json = excluded.tags_json,
                user_approved = excluded.user_approved,
                version = excluded.version,
                metadata_json = excluded.metadata_json,
                updated_at = excluded.updated_at;
            """,
            (
                str(record.memory_id),
                record.layer.value,
                record.provenance.value,
                record.title,
                stored_content,
                encrypted_ref_id,
                record.project_id,
                record.source_ref,
                json.dumps(record.tags),
                int(record.user_approved),
                int(record.is_sensitive),
                record.version,
                record.embedding_model,
                record.embedding_dim,
                json.dumps(record.metadata),
                record.created_at.isoformat(),
                record.updated_at.isoformat(),
            ),
        )

    async def get_memory(self, memory_id: UUID, *, decrypt_sensitive: bool = True) -> MemoryRecord | None:
        row = await self._db.fetchone(
            "SELECT * FROM memory_records WHERE memory_id = ?;", (str(memory_id),)
        )
        if row is None:
            return None

        content = str(row["content"])
        if row["is_sensitive"] and row["encrypted_ref_id"] and decrypt_sensitive:
            content = await self._vault.retrieve_secret(str(row["encrypted_ref_id"]))

        return MemoryRecord(
            memory_id=UUID(str(row["memory_id"])),
            layer=MemoryLayer(str(row["layer"])),
            provenance=ProvenanceKind(str(row["provenance"])),
            title=str(row["title"]),
            content=content,
            project_id=row["project_id"],
            source_ref=row["source_ref"],
            tags=json.loads(str(row["tags_json"])),
            user_approved=bool(row["user_approved"]),
            is_sensitive=bool(row["is_sensitive"]),
            version=int(row["version"]),
            embedding_model=row["embedding_model"],
            embedding_dim=int(row["embedding_dim"]),
            metadata=json.loads(str(row["metadata_json"])),
            created_at=datetime.fromisoformat(str(row["created_at"])),
            updated_at=datetime.fromisoformat(str(row["updated_at"])),
        )

    async def save_expense(self, expense: ExpenseRecord) -> None:
        await self._db.execute(
            """
            INSERT INTO expense_entries (
                expense_id, amount_str, currency, category, description,
                payment_method, logged_via, occurred_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                str(expense.expense_id),
                str(expense.amount),
                expense.currency,
                expense.category,
                expense.description,
                expense.payment_method,
                expense.logged_via,
                expense.occurred_at.isoformat(),
            ),
        )

    async def list_expenses(self, limit: int = 100) -> list[ExpenseRecord]:
        rows = await self._db.fetchall(
            "SELECT * FROM expense_entries ORDER BY occurred_at DESC LIMIT ?;", (limit,)
        )
        return [
            ExpenseRecord(
                expense_id=UUID(str(r["expense_id"])),
                amount=Decimal(str(r["amount_str"])),
                currency=str(r["currency"]),
                category=str(r["category"]),
                description=str(r["description"]),
                payment_method=r["payment_method"],
                logged_via=str(r["logged_via"]),
                occurred_at=datetime.fromisoformat(str(r["occurred_at"])),
            )
            for r in rows
        ]

    async def save_idea(self, idea: IdeaCaptureEntry) -> None:
        await self._db.execute(
            """
            INSERT INTO idea_bank_entries (
                idea_id, title, body, domain_tags_json, related_project,
                priority, archived, captured_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(idea_id) DO UPDATE SET
                title = excluded.title,
                body = excluded.body,
                domain_tags_json = excluded.domain_tags_json,
                priority = excluded.priority,
                archived = excluded.archived;
            """,
            (
                str(idea.idea_id),
                idea.title,
                idea.body,
                json.dumps(idea.domain_tags),
                idea.related_project,
                idea.priority,
                int(idea.archived),
                idea.captured_at.isoformat(),
            ),
        )

    async def list_ideas(self, include_archived: bool = False) -> list[IdeaCaptureEntry]:
        sql = (
            "SELECT * FROM idea_bank_entries ORDER BY priority DESC, captured_at DESC;"
            if include_archived
            else "SELECT * FROM idea_bank_entries WHERE archived = 0 ORDER BY priority DESC, captured_at DESC;"
        )
        rows = await self._db.fetchall(sql)
        return [
            IdeaCaptureEntry(
                idea_id=UUID(str(r["idea_id"])),
                title=str(r["title"]),
                body=str(r["body"]),
                domain_tags=json.loads(str(r["domain_tags_json"])),
                related_project=r["related_project"],
                priority=int(r["priority"]),
                archived=bool(r["archived"]),
                captured_at=datetime.fromisoformat(str(r["captured_at"])),
            )
            for r in rows
        ]


class AuditRepository:
    """Strictly append-only audit log interface (DB triggers reject UPDATE/DELETE)."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    async def append(self, event: AuditEvent) -> None:
        await self._db.execute(
            """
            INSERT INTO audit_events (
                event_id, actor, agent_id, action, resource, outcome,
                approval_id, details_json, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                str(event.event_id),
                event.actor,
                event.agent_id.value if event.agent_id else None,
                event.action,
                event.resource,
                event.outcome,
                str(event.approval_id) if event.approval_id else None,
                json.dumps(event.details),
                event.timestamp.isoformat(),
            ),
        )

    async def list_recent(self, limit: int = 100) -> list[AuditEvent]:
        rows = await self._db.fetchall(
            "SELECT * FROM audit_events ORDER BY timestamp DESC LIMIT ?;", (limit,)
        )
        return [
            AuditEvent(
                event_id=UUID(str(r["event_id"])),
                actor=str(r["actor"]),
                agent_id=AgentDomain(str(r["agent_id"])) if r["agent_id"] else None,
                action=str(r["action"]),
                resource=str(r["resource"]),
                outcome=str(r["outcome"]),
                approval_id=UUID(str(r["approval_id"])) if r["approval_id"] else None,
                details=json.loads(str(r["details_json"])),
                timestamp=datetime.fromisoformat(str(r["timestamp"])),
            )
            for r in rows
        ]


class SettingsRepository:
    """Persists kernel/user settings and versioned 3D Command Deck layouts."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    async def set_setting(self, key: str, value: Any) -> None:
        await self._db.execute(
            """
            INSERT INTO system_settings (setting_key, value_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(setting_key) DO UPDATE SET
                value_json = excluded.value_json,
                updated_at = excluded.updated_at;
            """,
            (key, json.dumps(value), datetime.now(UTC).isoformat()),
        )

    async def get_setting(self, key: str, default: Any = None) -> Any:
        row = await self._db.fetchone(
            "SELECT value_json FROM system_settings WHERE setting_key = ?;", (key,)
        )
        return json.loads(str(row["value_json"])) if row else default

    async def save_layout(self, layout: DeckLayoutSnapshot) -> None:
        await self._db.execute(
            """
            INSERT INTO layouts (
                layout_id, name, version, environment, active_workspace,
                manual_layout_locked, snapshot_json, saved_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(layout_id) DO UPDATE SET
                version = excluded.version,
                environment = excluded.environment,
                active_workspace = excluded.active_workspace,
                manual_layout_locked = excluded.manual_layout_locked,
                snapshot_json = excluded.snapshot_json,
                saved_at = excluded.saved_at;
            """,
            (
                str(layout.layout_id),
                layout.name,
                layout.version,
                layout.environment.value,
                layout.active_workspace.value,
                int(layout.manual_layout_locked),
                layout.model_dump_json(),
                layout.saved_at.isoformat(),
            ),
        )

    async def get_layout(self, layout_id: UUID) -> DeckLayoutSnapshot | None:
        row = await self._db.fetchone(
            "SELECT snapshot_json FROM layouts WHERE layout_id = ?;", (str(layout_id),)
        )
        if row is None:
            return None
        return DeckLayoutSnapshot.model_validate_json(str(row["snapshot_json"]))
