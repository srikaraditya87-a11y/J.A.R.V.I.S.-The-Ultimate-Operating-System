from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
import sqlite3
from typing import Any

from .migrations import SchemaMigrationManager


class DatabaseManager:
    """Layer 1 database interface supporting PostgreSQL (asyncpg) and local SQLite."""

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn
        self.dialect = "postgresql" if dsn.startswith("postgresql") else "sqlite"
        self._sqlite_path: str | None = None
        self._sqlite_conn: sqlite3.Connection | None = None
        self._sqlite_lock = asyncio.Lock()
        self._pg_pool: Any = None
        self._connected = False
        self.migrations = SchemaMigrationManager(self)

    @property
    def is_connected(self) -> bool:
        return self._connected

    @staticmethod
    def _parse_sqlite_path(dsn: str) -> str:
        for prefix in ("sqlite+aiosqlite:///", "sqlite:///"):
            if dsn.startswith(prefix):
                return dsn[len(prefix) :]
        if dsn in {":memory:", "sqlite:///:memory:", "sqlite+aiosqlite:///:memory:"}:
            return ":memory:"
        return dsn

    async def connect(self, auto_migrate: bool = True) -> list[str]:
        if self._connected:
            return []

        if self.dialect == "sqlite":
            path = self._parse_sqlite_path(self.dsn)
            self._sqlite_path = path
            if path != ":memory:":
                Path(path).parent.mkdir(parents=True, exist_ok=True)
            self._sqlite_conn = await asyncio.to_thread(self._open_sqlite, path)
            self._connected = True
        else:
            try:
                import asyncpg  # type: ignore[import-not-found]
            except ImportError as exc:
                raise RuntimeError(
                    "asyncpg is required for PostgreSQL URLs. Install backend[storage] "
                    "or pass a sqlite:/// URL for offline testing."
                ) from exc
            clean_dsn = self.dsn.replace("postgresql+asyncpg://", "postgresql://", 1)
            self._pg_pool = await asyncpg.create_pool(dsn=clean_dsn, min_size=1, max_size=10)
            self._connected = True

        if auto_migrate:
            return await self.migrations.migrate()
        return []

    @staticmethod
    def _open_sqlite(path: str) -> sqlite3.Connection:
        conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        if path != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = FULL;")
        return conn

    async def close(self) -> None:
        if not self._connected:
            return
        if self.dialect == "sqlite" and self._sqlite_conn is not None:
            async with self._sqlite_lock:
                conn = self._sqlite_conn
                self._sqlite_conn = None
                await asyncio.to_thread(conn.close)
        elif self._pg_pool is not None:
            pool = self._pg_pool
            self._pg_pool = None
            await pool.close()
        self._connected = False

    def _require_sqlite(self) -> sqlite3.Connection:
        if self._sqlite_conn is None:
            raise RuntimeError("DatabaseManager is not connected.")
        return self._sqlite_conn

    @staticmethod
    def _convert_qmark_to_dollar(sql: str) -> str:
        idx = 0
        out: list[str] = []
        for ch in sql:
            if ch == "?":
                idx += 1
                out.append(f"${idx}")
            else:
                out.append(ch)
        return "".join(out)

    async def execute_ddl(self, sql: str) -> None:
        if self.dialect == "sqlite":
            async with self._sqlite_lock:
                conn = self._require_sqlite()
                await asyncio.to_thread(conn.executescript, sql)
        else:
            async with self._pg_pool.acquire() as conn:
                await conn.execute(sql)

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        if self.dialect == "sqlite":
            async with self._sqlite_lock:
                conn = self._require_sqlite()

                def _run() -> int:
                    cur = conn.execute(sql, tuple(params))
                    return cur.rowcount

                return await asyncio.to_thread(_run)
        else:
            pg_sql = self._convert_qmark_to_dollar(sql)
            async with self._pg_pool.acquire() as conn:
                status = await conn.execute(pg_sql, *params)
                parts = status.split()
                return int(parts[-1]) if parts and parts[-1].isdigit() else 0

    async def fetchone(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        if self.dialect == "sqlite":
            async with self._sqlite_lock:
                conn = self._require_sqlite()

                def _run() -> dict[str, Any] | None:
                    row = conn.execute(sql, tuple(params)).fetchone()
                    return dict(row) if row is not None else None

                return await asyncio.to_thread(_run)
        else:
            pg_sql = self._convert_qmark_to_dollar(sql)
            async with self._pg_pool.acquire() as conn:
                row = await conn.fetchrow(pg_sql, *params)
                return dict(row) if row is not None else None

    async def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        if self.dialect == "sqlite":
            async with self._sqlite_lock:
                conn = self._require_sqlite()

                def _run() -> list[dict[str, Any]]:
                    rows = conn.execute(sql, tuple(params)).fetchall()
                    return [dict(r) for r in rows]

                return await asyncio.to_thread(_run)
        else:
            pg_sql = self._convert_qmark_to_dollar(sql)
            async with self._pg_pool.acquire() as conn:
                rows = await conn.fetch(pg_sql, *params)
                return [dict(r) for r in rows]

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        if self.dialect == "sqlite":
            async with self._sqlite_lock:
                conn = self._require_sqlite()
                await asyncio.to_thread(conn.execute, "BEGIN IMMEDIATE;")
            try:
                yield
            except BaseException:
                async with self._sqlite_lock:
                    await asyncio.to_thread(self._require_sqlite().execute, "ROLLBACK;")
                raise
            else:
                async with self._sqlite_lock:
                    await asyncio.to_thread(self._require_sqlite().execute, "COMMIT;")
        else:
            yield

    async def fetch_applied_versions(self) -> set[str]:
        rows = await self.fetchall("SELECT version FROM schema_migrations;")
        return {str(r["version"]) for r in rows}

    async def record_migration(self, version: str, description: str, applied_at: str) -> None:
        await self.execute(
            "INSERT INTO schema_migrations (version, description, applied_at) VALUES (?, ?, ?);",
            (version, description, applied_at),
        )

    async def list_tables(self) -> list[str]:
        if self.dialect == "sqlite":
            rows = await self.fetchall(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
            )
            return [str(r["name"]) for r in rows]
        rows = await self.fetchall(
            "SELECT tablename AS name FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;"
        )
        return [str(r["name"]) for r in rows]

    async def health_check(self) -> tuple[bool, str]:
        if not self._connected:
            return False, "DatabaseManager is disconnected."
        try:
            row = await self.fetchone("SELECT 1 AS ok;")
            ok = bool(row and row.get("ok") == 1)
            return ok, f"{self.dialect} connection healthy." if ok else "Probe returned unexpected result."
        except Exception as exc:
            return False, f"{self.dialect} probe failed: {exc}"
