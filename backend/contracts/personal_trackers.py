"""Layer 0 contracts for Voice Finance Tracker, Idea Bank, and Morning Briefings."""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class ExpenseEntry(BaseModel):
    """Voice Finance Tracker record persisted to `expense_entries`."""

    entry_id: str = Field(..., min_length=4, max_length=64)
    amount: float = Field(..., gt=0.0)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    category: str = Field(..., min_length=2, max_length=64)
    description: str = Field(..., min_length=1, max_length=300)
    source: str = Field(default="voice", max_length=40)
    occurred_at: datetime

    class Config:
        extra = "forbid"


class IdeaBankEntry(BaseModel):
    """Captured idea persisted to `idea_bank_entries`."""

    idea_id: str = Field(..., min_length=4, max_length=64)
    title: str = Field(..., min_length=1, max_length=200)
    body: str = Field(..., min_length=1, max_length=8000)
    tags: List[str] = Field(default_factory=list)
    source_transcript: Optional[str] = None
    created_at: datetime

    class Config:
        extra = "forbid"


class MorningBriefing(BaseModel):
    """Structured output for the 8:00 AM Automatic Morning Briefing."""

    briefing_id: str = Field(..., min_length=4, max_length=64)
    date_iso: str = Field(..., min_length=10, max_length=10)
    headlines: List[str] = Field(default_factory=list)
    citations: List[str] = Field(default_factory=list)
    weather_summary: Optional[str] = None
    markets_summary: Optional[str] = None
    sports_summary: Optional[str] = None
    pending_tasks: List[str] = Field(default_factory=list)
    generated_at: datetime

    class Config:
        extra = "forbid"
