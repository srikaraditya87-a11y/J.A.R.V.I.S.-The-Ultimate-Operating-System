from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import json
from pathlib import Path
import sqlite3
from typing import Any
from uuid import UUID

from .events import BusEvent, StreamChannel


class EventBus:
    """Layer 2 async event bus with durable local stream persistence and optional Redis bridge."""

    def __init__(
        self,
        *,
        redis_url: str | None = None,
        local_store_path: Path | str = ":memory:",
        max_queue_size: int = 1024,
    ) -> None:
        self.redis_url = redis_url
        self._local_store_path = str(local_store_path)
        self._max_queue_size = max_queue_size
        self._conn: sqlite3.Connection | None = None
        self._lock = asyncio.Lock()
        self._redis_client: Any = None
        self._subscribers: dict[StreamChannel, set[asyncio.Queue[BusEvent]]] = defaultdict(set)
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def backend_mode(self) -> str:
        return "redis+local_wal" if self._redis_client is not None else "local_sqlite_streams"

    async def start(self) -> None:
        if self._running:
            return

        if self._local_store_path != ":memory:":
            Path(self._local_store_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = await asyncio.to_thread(self._init_sqlite, self._local_store_path)

        if self.redis_url:
            try:
                import redis.asyncio as aioredis  # type: ignore[import-not-found]

                client = aioredis.from_url(self.redis_url, decode_responses=True)
                await asyncio.wait_for(client.ping(), timeout=1.0)
                self._redis_client = client
            except Exception:
                self._redis_client = None

        self._running = True

    @staticmethod
    def _init_sqlite(path: str) -> sqlite3.Connection:
        conn = sqlite3.connect(path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        if path != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = FULL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS stream_events (
                sequence_id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL UNIQUE,
                stream TEXT NOT NULL,
                event_type TEXT NOT NULL,
                producer TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                correlation_id TEXT,
                published_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_stream_events_stream_seq ON stream_events(stream, sequence_id);"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS consumer_offsets (
                consumer_group TEXT NOT NULL,
                stream TEXT NOT NULL,
                last_acked_seq INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (consumer_group, stream)
            );
            """
        )
        conn.commit()
        return conn

    async def stop(self) -> None:
        if not self._running:
            return
        if self._redis_client is not None:
            try:
                await self._redis_client.aclose()
            except Exception:
                pass
            self._redis_client = None

        async with self._lock:
            if self._conn is not None:
                conn = self._conn
                self._conn = None
                await asyncio.to_thread(conn.close)

        self._subscribers.clear()
        self._running = False

    def _require_conn(self) -> sqlite3.Connection:
        if not self._running or self._conn is None:
            raise RuntimeError("EventBus is not started.")
        return self._conn

    async def publish(self, event: BusEvent) -> BusEvent:
        async with self._lock:
            conn = self._require_conn()

            def _insert() -> int:
                cur = conn.execute(
                    """
                    INSERT INTO stream_events (
                        event_id, stream, event_type, producer, payload_json,
                        correlation_id, published_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        str(event.event_id),
                        event.stream.value,
                        event.event_type,
                        event.producer,
                        json.dumps(event.payload),
                        event.correlation_id,
                        event.published_at.isoformat(),
                    ),
                )
                conn.commit()
                return int(cur.lastrowid)

            seq_id = await asyncio.to_thread(_insert)

        persisted = event.model_copy(update={"sequence_id": seq_id})

        if self._redis_client is not None:
            try:
                await self._redis_client.xadd(
                    persisted.stream.value,
                    {"envelope": persisted.model_dump_json()},
                )
            except Exception:
                pass

        for queue in list(self._subscribers.get(persisted.stream, ())):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            queue.put_nowait(persisted)

        return persisted

    @asynccontextmanager
    async def subscribe(self, stream: StreamChannel) -> AsyncIterator[asyncio.Queue[BusEvent]]:
        self._require_conn()
        queue: asyncio.Queue[BusEvent] = asyncio.Queue(maxsize=self._max_queue_size)
        self._subscribers[stream].add(queue)
        try:
            yield queue
        finally:
            self._subscribers[stream].discard(queue)

    async def read_stream(
        self,
        stream: StreamChannel,
        *,
        after_sequence: int = 0,
        limit: int = 100,
    ) -> list[BusEvent]:
        async with self._lock:
            conn = self._require_conn()

            def _fetch() -> list[sqlite3.Row]:
                return conn.execute(
                    """
                    SELECT * FROM stream_events
                    WHERE stream = ? AND sequence_id > ?
                    ORDER BY sequence_id ASC
                    LIMIT ?;
                    """,
                    (stream.value, after_sequence, limit),
                ).fetchall()

            rows = await asyncio.to_thread(_fetch)

        return [self._row_to_event(r) for r in rows]

    async def ack(self, consumer_group: str, stream: StreamChannel, sequence_id: int) -> None:
        async with self._lock:
            conn = self._require_conn()

            def _ack() -> None:
                conn.execute(
                    """
                    INSERT INTO consumer_offsets (consumer_group, stream, last_acked_seq)
                    VALUES (?, ?, ?)
                    ON CONFLICT(consumer_group, stream) DO UPDATE SET
                        last_acked_seq = MAX(consumer_offsets.last_acked_seq, excluded.last_acked_seq);
                    """,
                    (consumer_group, stream.value, sequence_id),
                )
                conn.commit()

            await asyncio.to_thread(_ack)

    async def read_unacked(
        self, consumer_group: str, stream: StreamChannel, *, limit: int = 100
    ) -> list[BusEvent]:
        async with self._lock:
            conn = self._require_conn()

            def _get_offset() -> int:
                row = conn.execute(
                    """
                    SELECT last_acked_seq FROM consumer_offsets
                    WHERE consumer_group = ? AND stream = ?;
                    """,
                    (consumer_group, stream.value),
                ).fetchone()
                return int(row["last_acked_seq"]) if row else 0

            last_seq = await asyncio.to_thread(_get_offset)

        return await self.read_stream(stream, after_sequence=last_seq, limit=limit)

    @staticmethod
    def _row_to_event(row: sqlite3.Row) -> BusEvent:
        return BusEvent(
            event_id=UUID(str(row["event_id"])),
            stream=StreamChannel(str(row["stream"])),
            event_type=str(row["event_type"]),
            producer=str(row["producer"]),
            payload=json.loads(str(row["payload_json"])),
            correlation_id=row["correlation_id"],
            sequence_id=int(row["sequence_id"]),
            published_at=str(row["published_at"]),  # type: ignore[arg-type]
        )

    async def health_check(self) -> tuple[bool, str]:
        if not self._running or self._conn is None:
            return False, "EventBus is stopped."
        return True, f"EventBus running ({self.backend_mode})."
