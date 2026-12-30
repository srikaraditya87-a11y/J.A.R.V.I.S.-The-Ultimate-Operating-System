from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from .schema import (
    CORE_INDEXES,
    CORE_TABLES,
    POSTGRES_AUDIT_IMMUTABILITY_SQL,
    SETTINGS_KV_DDL,
    SQLITE_AUDIT_IMMUTABILITY_TRIGGERS,
)


class MigrationExecutor(Protocol):
    dialect: str

    async def execute_ddl(self, sql: str) -> None: ...
    async def fetch_applied_versions(self) -> set[str]: ...
    async def record_migration(self, version: str, description: str, applied_at: str) -> None: ...


@dataclass(frozen=True)
class MigrationStep:
    version: str
    description: str
    statements_sqlite: tuple[str, ...]
    statements_postgres: tuple[str, ...]


MIGRATIONS_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    applied_at TEXT NOT NULL
);
"""


def build_migrations() -> tuple[MigrationStep, ...]:
    core_ddls = tuple(t.ddl for t in CORE_TABLES) + (SETTINGS_KV_DDL,)
    return (
        MigrationStep(
            version="0001_initial_30_core_tables",
            description="Create 30 normalised core entities plus system_settings table.",
            statements_sqlite=core_ddls,
            statements_postgres=core_ddls,
        ),
        MigrationStep(
            version="0002_indexes_and_audit_immutability",
            description="Create core query indexes and append-only audit_events DB triggers.",
            statements_sqlite=CORE_INDEXES + SQLITE_AUDIT_IMMUTABILITY_TRIGGERS,
            statements_postgres=CORE_INDEXES + POSTGRES_AUDIT_IMMUTABILITY_SQL,
        ),
    )


class SchemaMigrationManager:
    """Applies ordered, idempotent database migrations across SQLite and PostgreSQL."""

    def __init__(self, executor: MigrationExecutor) -> None:
        self._executor = executor
        self._steps = build_migrations()

    async def migrate(self) -> list[str]:
        await self._executor.execute_ddl(MIGRATIONS_TABLE_DDL)
        applied = await self._executor.fetch_applied_versions()
        newly_applied: list[str] = []

        for step in self._steps:
            if step.version in applied:
                continue
            statements = (
                step.statements_postgres
                if self._executor.dialect == "postgresql"
                else step.statements_sqlite
            )
            for stmt in statements:
                await self._executor.execute_ddl(stmt)
            await self._executor.record_migration(
                step.version, step.description, datetime.now(UTC).isoformat()
            )
            newly_applied.append(step.version)

        return newly_applied

    async def applied_versions(self) -> list[str]:
        await self._executor.execute_ddl(MIGRATIONS_TABLE_DDL)
        return sorted(await self._executor.fetch_applied_versions())
