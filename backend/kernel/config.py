from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from jarvis_contracts import FeatureFlag

_LOCAL_BIND_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _read_dotenv(dotenv_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not dotenv_path.is_file():
        return values
    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if " #" in value and not (value.startswith('"') or value.startswith("'")):
            value = value.split(" #", 1)[0].strip()
        value = value.strip('"').strip("'")
        values[key] = value
    return values


class KernelSettings(BaseModel):
    """Authoritative local-first kernel configuration."""

    model_config = ConfigDict(frozen=True)

    env: str = "development"
    host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1024, le=65535)
    log_level: str = "INFO"
    allow_non_local_bind: bool = False

    # Connection targets
    database_url: str = "postgresql+asyncpg://jarvis:change_me@127.0.0.1:5432/jarvis_core"
    redis_url: str = "redis://127.0.0.1:6379/0"
    qdrant_url: str = "http://127.0.0.1:6333"

    # Boot & probe budgets
    service_startup_timeout_sec: float = Field(default=15.0, gt=0.0)
    health_probe_timeout_sec: float = Field(default=3.0, gt=0.0)
    enforce_architecture_on_boot: bool = True

    # Feature flags (v5.4 defaults)
    feature_flags: dict[FeatureFlag, bool] = Field(
        default_factory=lambda: {
            FeatureFlag.COMPANION_TALK_FIRST: True,
            FeatureFlag.TONE_WELLBEING_PULSE: True,
            FeatureFlag.MUSIC_CONTROLS: False,
            FeatureFlag.LAPTOP_NAVIGATION_MODE: False,
            FeatureFlag.CLOUD_SANDBOX: False,
        }
    )

    @field_validator("host")
    @classmethod
    def _validate_bind_host(cls, value: str, info: object) -> str:
        data = getattr(info, "data", {}) or {}
        if not data.get("allow_non_local_bind", False) and value not in _LOCAL_BIND_HOSTS:
            raise ValueError(
                f"Security policy rejects non-local bind host '{value}'. "
                "Use 127.0.0.1/localhost unless allow_non_local_bind=True."
            )
        return value

    def is_feature_enabled(self, flag: FeatureFlag) -> bool:
        return self.feature_flags.get(flag, False)

    @classmethod
    def from_env(cls, dotenv_path: Path | None = None) -> KernelSettings:
        file_vars = _read_dotenv(dotenv_path) if dotenv_path is not None else {}

        def get(name: str, default: str | None = None) -> str | None:
            return os.environ.get(name, file_vars.get(name, default))

        allow_non_local = _parse_bool(get("JARVIS_ALLOW_NON_LOCAL_BIND"), False)
        return cls(
            env=get("JARVIS_ENV", "development") or "development",
            allow_non_local_bind=allow_non_local,
            host=get("JARVIS_HOST", "127.0.0.1") or "127.0.0.1",
            api_port=int(get("JARVIS_API_PORT", "8000") or "8000"),
            log_level=(get("JARVIS_LOG_LEVEL", "INFO") or "INFO").upper(),
            database_url=get(
                "DATABASE_URL",
                "postgresql+asyncpg://jarvis:change_me@127.0.0.1:5432/jarvis_core",
            )
            or "",
            redis_url=get("REDIS_URL", "redis://127.0.0.1:6379/0") or "",
            qdrant_url=get("QDRANT_URL", "http://127.0.0.1:6333") or "",
            feature_flags={
                FeatureFlag.COMPANION_TALK_FIRST: _parse_bool(
                    get("FEATURE_COMPANION_TALK_FIRST"), True
                ),
                FeatureFlag.TONE_WELLBEING_PULSE: _parse_bool(
                    get("FEATURE_TONE_WELLBEING_PULSE"), True
                ),
                FeatureFlag.MUSIC_CONTROLS: _parse_bool(
                    get("FEATURE_MUSIC_CONTROLS"), False
                ),
                FeatureFlag.LAPTOP_NAVIGATION_MODE: _parse_bool(
                    get("FEATURE_LAPTOP_NAVIGATION_MODE"), False
                ),
                FeatureFlag.CLOUD_SANDBOX: _parse_bool(
                    get("FEATURE_CLOUD_SANDBOX"), False
                ),
            },
        )
