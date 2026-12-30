from __future__ import annotations

from datetime import UTC, datetime
import json
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from jarvis_contracts import MemoryLayer, MemoryRecord, ProvenanceKind

from .crypto import CredentialVault
from .database import DatabaseManager


class ConversationRecord(BaseModel):
    conversation_id: UUID = Field(default_factory=uuid4)
    user_id: str = "local_owner"
    project_id: str | None = None
    title: str = "Untitled Session"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class MessageRecord(BaseModel):
    message_id: UUID = Field(default_factory=uuid4)
    conversation_id: UUID
    role: str = Field(..., pattern=r"^(system|user|assistant|tool)$")
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ConversationRepository:
    """Layer 1 persistence for conversations and turn-by-turn messages."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    async def save_conversation(self, conversation: ConversationRecord) -> None:
        await self._db.execute(
            """
            INSERT INTO conversations (
                conversation_id, user_id, project_id, title, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(conversation_id) DO UPDATE SET
                project_id = excluded.project_id,
                title = excluded.title,
                updated_at = excluded.updated_at;
            """,
            (
                str(conversation.conversation_id),
                conversation.user_id,
                conversation.project_id,
                conversation.title,
                conversation.created_at.isoformat(),
                conversation.updated_at.isoformat(),
            ),
        )

    async def get_conversation(self, conversation_id: UUID) -> ConversationRecord | None:
        row = await self._db.fetchone(
            "SELECT * FROM conversations WHERE conversation_id = ?;",
            (str(conversation_id),),
        )
        if row is None:
            return None
        return self._row_to_conversation(row)

    async def list_conversations(
        self, *, user_id: str = "local_owner", limit: int = 25
    ) -> list[ConversationRecord]:
        rows = await self._db.fetchall(
            """
            SELECT * FROM conversations
            WHERE user_id = ?
            ORDER BY updated_at DESC
            LIMIT ?;
            """,
            (user_id, limit),
        )
        return [self._row_to_conversation(r) for r in rows]

    async def append_message(self, message: MessageRecord) -> None:
        await self._db.execute(
            """
            INSERT INTO messages (
                message_id, conversation_id, role, content, metadata_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?);
            """,
            (
                str(message.message_id),
                str(message.conversation_id),
                message.role,
                message.content,
                json.dumps(message.metadata),
                message.created_at.isoformat(),
            ),
        )
        await self._db.execute(
            "UPDATE conversations SET updated_at = ? WHERE conversation_id = ?;",
            (datetime.now(UTC).isoformat(), str(message.conversation_id)),
        )

    async def list_messages(
        self, conversation_id: UUID, *, limit: int = 20
    ) -> list[MessageRecord]:
        rows = await self._db.fetchall(
            """
            SELECT * FROM (
                SELECT * FROM messages
                WHERE conversation_id = ?
                ORDER BY created_at DESC
                LIMIT ?
            ) sub
            ORDER BY created_at ASC;
            """,
            (str(conversation_id), limit),
        )
        return [
            MessageRecord(
                message_id=UUID(str(r["message_id"])),
                conversation_id=UUID(str(r["conversation_id"])),
                role=str(r["role"]),
                content=str(r["content"]),
                metadata=json.loads(str(r["metadata_json"])),
                created_at=datetime.fromisoformat(str(r["created_at"])),
            )
            for r in rows
        ]

    @staticmethod
    def _row_to_conversation(row: dict[str, Any]) -> ConversationRecord:
        return ConversationRecord(
            conversation_id=UUID(str(row["conversation_id"])),
            user_id=str(row["user_id"]),
            project_id=row["project_id"],
            title=str(row["title"]),
            created_at=datetime.fromisoformat(str(row["created_at"])),
            updated_at=datetime.fromisoformat(str(row["updated_at"])),
        )


class ContextQueryRepository:
    """Layer 1 read-only queries supporting 6-layer context hydration and reference lookup."""

    def __init__(self, db: DatabaseManager, vault: CredentialVault) -> None:
        self._db = db
        self._vault = vault

    async def query_memories(
        self,
        *,
        layers: tuple[MemoryLayer, ...] | None = None,
        project_id: str | None = None,
        user_approved_only: bool = False,
        tag_contains: str | None = None,
        title_or_content_like: str | None = None,
        decrypt_sensitive: bool = False,
        limit: int = 12,
    ) -> list[MemoryRecord]:
        clauses: list[str] = []
        params: list[Any] = []

        if layers:
            placeholders = ", ".join("?" for _ in layers)
            clauses.append(f"layer IN ({placeholders})")
            params.extend(layer.value for layer in layers)
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        if user_approved_only:
            clauses.append("user_approved = 1")
        if tag_contains:
            clauses.append("LOWER(tags_json) LIKE ?")
            params.append(f"%{tag_contains.lower()}%")
        if title_or_content_like:
            clauses.append("(LOWER(title) LIKE ? OR LOWER(content) LIKE ?)")
            pattern = f"%{title_or_content_like.lower()}%"
            params.extend([pattern, pattern])

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        rows = await self._db.fetchall(
            f"SELECT * FROM memory_records {where} ORDER BY updated_at DESC LIMIT ?;",
            tuple(params),
        )

        results: list[MemoryRecord] = []
        for row in rows:
            content = str(row["content"])
            if row["is_sensitive"] and row["encrypted_ref_id"]:
                if decrypt_sensitive:
                    content = await self._vault.retrieve_secret(str(row["encrypted_ref_id"]))
                else:
                    content = "[SENSITIVE_MEMORY_REDACTED]"

            results.append(
                MemoryRecord(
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
            )
        return results

    async def get_latest_project_id(self) -> str | None:
        row = await self._db.fetchone(
            """
            SELECT project_id FROM memory_records
            WHERE project_id IS NOT NULL AND project_id != ''
            ORDER BY updated_at DESC
            LIMIT 1;
            """
        )
        if row and row.get("project_id"):
            return str(row["project_id"])

        conv_row = await self._db.fetchone(
            """
            SELECT project_id FROM conversations
            WHERE project_id IS NOT NULL AND project_id != ''
            ORDER BY updated_at DESC
            LIMIT 1;
            """
        )
        return str(conv_row["project_id"]) if conv_row and conv_row.get("project_id") else None

    async def list_settings_by_prefix(self, prefix: str, *, limit: int = 20) -> dict[str, Any]:
        rows = await self._db.fetchall(
            """
            SELECT setting_key, value_json FROM system_settings
            WHERE setting_key LIKE ?
            ORDER BY updated_at DESC
            LIMIT ?;
            """,
            (f"{prefix}%", limit),
        )
        return {str(r["setting_key"]): json.loads(str(r["value_json"])) for r in rows}
