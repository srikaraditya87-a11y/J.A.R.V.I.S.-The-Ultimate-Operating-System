"""Locked v5.3 feature flags contract (Layer 0)."""

from __future__ import annotations

import os
from typing import Mapping, Optional

from pydantic import BaseModel, Field


def _parse_bool(value: Optional[str], default: bool) -> bool:
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


class FeatureFlags(BaseModel):
    """Locked feature flags for Project J.A.R.V.I.S. v5.3."""

    COMPANION_TALK_FIRST: bool = Field(
        default=True,
        description="J.A.R.V.I.S. speaks proactively without waiting.",
    )
    TONE_WELLBEING_PULSE: bool = Field(
        default=True,
        description="Opt-in local tone and session fatigue gauge (non-medical).",
    )
    MUSIC_CONTROLS: bool = Field(
        default=False,
        description="Stripped per v5.2; must remain disabled.",
    )
    LAPTOP_NAVIGATION_MODE: bool = Field(
        default=False,
        description="ON HOLD — contract & 'Use my laptop' trigger reserved.",
    )
    CLOUD_SANDBOX: bool = Field(
        default=False,
        description="Optional isolated cloud computer runtime (Phase 13).",
    )

    class Config:
        extra = "forbid"
        allow_mutation = False


def load_feature_flags(env: Optional[Mapping[str, str]] = None) -> FeatureFlags:
    """Build FeatureFlags from environment variables with locked v5.3 defaults."""

    source = os.environ if env is None else env
    return FeatureFlags(
        COMPANION_TALK_FIRST=_parse_bool(source.get("FEATURE_COMPANION_TALK_FIRST"), True),
        TONE_WELLBEING_PULSE=_parse_bool(source.get("FEATURE_TONE_WELLBEING_PULSE"), True),
        # Explicitly locked off per v5.2/v5.3 spec unless intentionally overridden in tests.
        MUSIC_CONTROLS=False,
        LAPTOP_NAVIGATION_MODE=_parse_bool(source.get("FEATURE_LAPTOP_NAVIGATION_MODE"), False),
        CLOUD_SANDBOX=_parse_bool(source.get("FEATURE_CLOUD_SANDBOX"), False),
    )
