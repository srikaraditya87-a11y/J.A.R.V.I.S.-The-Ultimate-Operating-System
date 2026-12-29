from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class MemoryLayer(StrEnum):
    SESSION = "session"
    PROJECT = "project"
    PREFERENCE = "preference"
    KNOWLEDGE = "knowledge"
    EXECUTION = "execution"


class ProvenanceKind(StrEnum):
    """Distinguishes original source data from AI-derived summaries (Section 14.3)."""

    RAW_USER_INPUT = "raw_user_input"
    ORIGINAL_DOCUMENT = "original_document"
    VERIFIED_EXECUTION = "verified_execution"
    AI_SUMMARY = "ai_summary"
    INFERRED_KNOWLEDGE = "inferred_knowledge"


class MemoryRecord(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    memory_id: UUID = Field(default_factory=uuid4)
    layer: MemoryLayer
    provenance: ProvenanceKind
    title: str
    content: str
    project_id: str | None = None
    source_ref: str | None = None
    tags: list[str] = Field(default_factory=list)
    user_approved: bool = False
    is_sensitive: bool = False
    version: int = Field(default=1, ge=1)
    embedding_model: str | None = None
    embedding_dim: int = Field(default=1536, ge=1)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class MemoryQuery(BaseModel):
    query_text: str
    layers: list[MemoryLayer] = Field(default_factory=lambda: list(MemoryLayer))
    project_id: str | None = None
    include_ai_summaries: bool = True
    require_user_approved: bool = False
    top_k: int = Field(default=8, ge=1, le=50)
    min_score: float = Field(default=0.35, ge=0.0, le=1.0)


class MemorySearchHit(BaseModel):
    record: MemoryRecord
    similarity_score: float = Field(..., ge=0.0, le=1.0)
    matched_via: str = "semantic"
