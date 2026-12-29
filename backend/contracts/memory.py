"""Layer 0 contracts for 5-layer Semantic Memory and Qdrant 1536-dim metadata."""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from .enums import MemoryLayer


class MemoryRecord(BaseModel):
    """Structured memory record with explicit provenance separation."""

    memory_id: str = Field(..., min_length=4, max_length=64)
    layer: MemoryLayer
    content: str = Field(..., min_length=1, max_length=16000)
    source_type: str = Field(
        ...,
        min_length=2,
        max_length=64,
        description="e.g. raw_transcript, user_preference, verified_summary, citation",
    )
    is_summary: bool = Field(
        default=False,
        description="Separates derived summaries from raw observations/recordings.",
    )
    source_ref: Optional[str] = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    tags: List[str] = Field(default_factory=list)
    user_approved: bool = True
    created_at: datetime
    updated_at: datetime

    class Config:
        extra = "forbid"


class KnowledgeDocument(BaseModel):
    """Indexed document record supporting Deep Research & Overnight Briefings."""

    document_id: str = Field(..., min_length=4, max_length=64)
    title: str = Field(..., min_length=1, max_length=300)
    uri: str = Field(..., min_length=1, max_length=2000)
    content_hash: str = Field(..., min_length=8, max_length=128)
    citation_label: Optional[str] = None
    verified: bool = False
    metadata: Dict[str, str] = Field(default_factory=dict)
    indexed_at: datetime

    class Config:
        extra = "forbid"


class EmbeddingMeta(BaseModel):
    """Metadata pointer linking a Postgres record to a Qdrant 1536-dim vector."""

    embedding_id: str = Field(..., min_length=4, max_length=64)
    target_table: str = Field(..., min_length=2, max_length=64)
    target_id: str = Field(..., min_length=2, max_length=64)
    collection_name: str = Field(default="jarvis_memory_1536")
    model_name: str = Field(..., min_length=2, max_length=120)
    dimension: int = Field(default=1536, ge=64, le=8192)
    created_at: datetime

    class Config:
        extra = "forbid"
