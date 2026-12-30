from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
import json
import math
from pathlib import Path
import sqlite3
from typing import Any
from urllib import request as urllib_request

EMBEDDING_DIMENSION = 1536


@dataclass(frozen=True)
class VectorPoint:
    point_id: str
    collection: str
    vector: list[float]
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class VectorHit:
    point_id: str
    score: float
    payload: dict[str, Any]


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


class LocalVectorStore:
    """Persistent 1536-dim vector store with optional Qdrant REST probing."""

    def __init__(
        self,
        store_path: Path | str,
        *,
        dimension: int = EMBEDDING_DIMENSION,
        qdrant_url: str | None = None,
    ) -> None:
        self._store_path = str(store_path)
        self.dimension = dimension
        self.qdrant_url = qdrant_url
        self._conn: sqlite3.Connection | None = None
        self._lock = asyncio.Lock()

    async def open(self) -> None:
        if self._conn is not None:
            return
        if self._store_path != ":memory:":
            Path(self._store_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = await asyncio.to_thread(self._init_db, self._store_path)

    @staticmethod
    def _init_db(path: str) -> sqlite3.Connection:
        conn = sqlite3.connect(path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS vector_points (
                collection TEXT NOT NULL,
                point_id TEXT NOT NULL,
                dimension INTEGER NOT NULL,
                vector_json TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (collection, point_id)
            );
            """
        )
        conn.commit()
        return conn

    async def close(self) -> None:
        if self._conn is None:
            return
        async with self._lock:
            conn = self._conn
            self._conn = None
            await asyncio.to_thread(conn.close)

    def _validate_vector(self, vector: list[float]) -> None:
        if len(vector) != self.dimension:
            raise ValueError(
                f"Expected {self.dimension}-dimensional embedding, received {len(vector)}."
            )

    def _require_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("LocalVectorStore is not open.")
        return self._conn

    async def upsert(self, point: VectorPoint) -> None:
        self._validate_vector(point.vector)
        now = datetime.now(UTC).isoformat()
        async with self._lock:
            conn = self._require_conn()

            def _run() -> None:
                conn.execute(
                    """
                    INSERT INTO vector_points (
                        collection, point_id, dimension, vector_json, payload_json, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(collection, point_id) DO UPDATE SET
                        dimension = excluded.dimension,
                        vector_json = excluded.vector_json,
                        payload_json = excluded.payload_json,
                        updated_at = excluded.updated_at;
                    """,
                    (
                        point.collection,
                        point.point_id,
                        len(point.vector),
                        json.dumps(point.vector),
                        json.dumps(point.payload),
                        now,
                    ),
                )
                conn.commit()

            await asyncio.to_thread(_run)

    async def search(
        self,
        collection: str,
        query_vector: list[float],
        *,
        top_k: int = 8,
        min_score: float = 0.0,
        filter_payload: dict[str, Any] | None = None,
    ) -> list[VectorHit]:
        self._validate_vector(query_vector)
        async with self._lock:
            conn = self._require_conn()

            def _fetch() -> list[sqlite3.Row]:
                return conn.execute(
                    "SELECT point_id, vector_json, payload_json FROM vector_points WHERE collection = ?;",
                    (collection,),
                ).fetchall()

            rows = await asyncio.to_thread(_fetch)

        hits: list[VectorHit] = []
        for row in rows:
            payload = json.loads(str(row["payload_json"]))
            if filter_payload and any(payload.get(k) != v for k, v in filter_payload.items()):
                continue
            vec = json.loads(str(row["vector_json"]))
            score = _cosine_similarity(query_vector, vec)
            if score >= min_score:
                hits.append(
                    VectorHit(point_id=str(row["point_id"]), score=round(score, 6), payload=payload)
                )

        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:top_k]

    async def delete(self, collection: str, point_id: str) -> bool:
        async with self._lock:
            conn = self._require_conn()

            def _del() -> bool:
                cur = conn.execute(
                    "DELETE FROM vector_points WHERE collection = ? AND point_id = ?;",
                    (collection, point_id),
                )
                conn.commit()
                return cur.rowcount > 0

            return await asyncio.to_thread(_del)

    async def health_check(self) -> tuple[bool, str]:
        if self._conn is None:
            return False, "LocalVectorStore is closed."
        if self.qdrant_url:
            try:
                def _probe() -> int:
                    req = urllib_request.Request(f"{self.qdrant_url.rstrip('/')}/healthz")
                    with urllib_request.urlopen(req, timeout=1.0) as resp:
                        return int(resp.status)

                status = await asyncio.to_thread(_probe)
                if status == 200:
                    return True, f"Qdrant ({self.qdrant_url}) + local {self.dimension}d index ready."
            except Exception:
                return True, f"Local {self.dimension}d index active (Qdrant offline — degraded fallback)."
        return True, f"Local {self.dimension}d vector store ready."
