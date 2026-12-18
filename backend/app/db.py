"""Persistence for chat history threads, watchlist, and schedules.

Supports external PostgreSQL (via ``DATABASE_URL`` + ``asyncpg``) as well as
local SQLite fallback when ``DATABASE_URL`` is not configured.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Protocol

import asyncpg


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_pg_dsn(dsn: str) -> str:
    if dsn.startswith("postgres://"):
        return "postgresql://" + dsn[len("postgres://") :]
    return dsn


class DatabaseProtocol(Protocol):
    async def create_thread(
        self, title: str = "New chat", source: str = "chat", thread_id: Optional[str] = None
    ) -> dict[str, Any]: ...

    async def list_threads(self, limit: int = 50) -> list[dict[str, Any]]: ...
    async def get_thread(self, thread_id: str) -> Optional[dict[str, Any]]: ...
    async def delete_thread(self, thread_id: str) -> bool: ...

    async def add_message(
        self,
        thread_id: str,
        role: str,
        content: str,
        tool_events: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, Any]: ...

    async def update_thread_title(self, thread_id: str, title: str) -> None: ...
    async def get_thread_summary(self, thread_id: str) -> Optional[dict[str, Any]]: ...

    async def set_thread_summary(
        self, thread_id: str, summary: str, upto_message_id: int
    ) -> None: ...

    async def list_memories(
        self, query: Optional[str] = None, limit: int = 50
    ) -> list[dict[str, Any]]: ...

    async def add_memory(
        self, content: str, tags: Optional[list[str]] = None
    ) -> dict[str, Any]: ...

    async def delete_memory(self, memory_id: int) -> bool: ...
    async def list_watchlist(self) -> list[dict[str, Any]]: ...
    async def set_watchlist(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]: ...

    async def add_watchlist_item(
        self, chat_id: int, chat_title: str, chat_type: str = "channel"
    ) -> None: ...

    async def remove_watchlist_item(self, chat_id: int) -> bool: ...
    async def list_schedules(self) -> list[dict[str, Any]]: ...
    async def get_schedule(self, schedule_id: str) -> Optional[dict[str, Any]]: ...

    async def upsert_schedule(
        self,
        name: str,
        time_hhmm: str,
        days_of_week: str = "daily",
        timezone_name: str = "UTC",
        prompt: str = "Summarize what I missed.",
        chat_ids: Optional[list[int]] = None,
        enabled: bool = True,
        schedule_id: Optional[str] = None,
    ) -> dict[str, Any]: ...

    async def delete_schedule(self, schedule_id: str) -> bool: ...

    async def mark_schedule_ran(
        self, schedule_id: str, ran_at_iso: Optional[str] = None
    ) -> None: ...


class Database:
    """Async-safe SQLite wrapper backed by a single WAL connection."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = asyncio.Lock()
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA foreign_keys=ON;")
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS threads (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'chat',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tool_events_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_thread_id ON messages(thread_id, id);

                CREATE TABLE IF NOT EXISTS thread_summaries (
                    thread_id TEXT PRIMARY KEY REFERENCES threads(id) ON DELETE CASCADE,
                    summary TEXT NOT NULL,
                    upto_message_id INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS watchlist (
                    chat_id INTEGER PRIMARY KEY,
                    chat_title TEXT NOT NULL,
                    chat_type TEXT NOT NULL,
                    added_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS schedules (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    time_hhmm TEXT NOT NULL,
                    days_of_week TEXT NOT NULL DEFAULT 'daily',
                    timezone TEXT NOT NULL DEFAULT 'UTC',
                    prompt TEXT NOT NULL,
                    chat_ids_json TEXT NOT NULL DEFAULT '[]',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    last_run_at TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )

    def close(self) -> None:
        self._conn.close()

    async def aclose(self) -> None:
        self.close()

    async def _run(self, fn, *args):
        async with self._lock:
            return await asyncio.to_thread(fn, *args)

    # ── Threads & Messages ────────────────────────────────────────────
    def _create_thread_sync(
        self, title: str, source: str, thread_id: Optional[str]
    ) -> dict[str, Any]:
        tid = thread_id or uuid.uuid4().hex[:12]
        now = _utc_now()
        clean_title = title.strip() or "New chat"
        with self._conn:
            self._conn.execute(
                "INSERT INTO threads (id, title, source, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (tid, clean_title, source, now, now),
            )
        return {
            "id": tid,
            "title": clean_title,
            "source": source,
            "created_at": now,
            "updated_at": now,
        }

    async def create_thread(
        self, title: str = "New chat", source: str = "chat", thread_id: Optional[str] = None
    ) -> dict[str, Any]:
        return await self._run(self._create_thread_sync, title, source, thread_id)

    def _list_threads_sync(self, limit: int) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT t.id, t.title, t.source, t.created_at, t.updated_at,
                   (SELECT COUNT(*) FROM messages m WHERE m.thread_id = t.id) AS message_count
            FROM threads t
            ORDER BY t.updated_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]

    async def list_threads(self, limit: int = 50) -> list[dict[str, Any]]:
        return await self._run(self._list_threads_sync, limit)

    def _get_thread_sync(self, thread_id: str) -> Optional[dict[str, Any]]:
        row = self._conn.execute(
            "SELECT id, title, source, created_at, updated_at FROM threads WHERE id = ?",
            (thread_id,),
        ).fetchone()
        if row is None:
            return None
        msg_rows = self._conn.execute(
            "SELECT id, thread_id, role, content, tool_events_json, created_at "
            "FROM messages WHERE thread_id = ? ORDER BY id ASC",
            (thread_id,),
        ).fetchall()
        messages = []
        for m in msg_rows:
            item = dict(m)
            item["tool_events"] = json.loads(item.pop("tool_events_json") or "[]")
            messages.append(item)
        result = dict(row)
        result["messages"] = messages
        return result

    async def get_thread(self, thread_id: str) -> Optional[dict[str, Any]]:
        return await self._run(self._get_thread_sync, thread_id)

    def _delete_thread_sync(self, thread_id: str) -> bool:
        with self._conn:
            cur = self._conn.execute("DELETE FROM threads WHERE id = ?", (thread_id,))
        return cur.rowcount > 0

    async def delete_thread(self, thread_id: str) -> bool:
        return await self._run(self._delete_thread_sync, thread_id)

    def _add_message_sync(
        self, thread_id: str, role: str, content: str, tool_events: Optional[list[dict[str, Any]]]
    ) -> dict[str, Any]:
        now = _utc_now()
        events_json = json.dumps(tool_events or [])
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO messages (thread_id, role, content, tool_events_json, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (thread_id, role, content, events_json, now),
            )
            self._conn.execute("UPDATE threads SET updated_at = ? WHERE id = ?", (now, thread_id))
        return {
            "id": cur.lastrowid,
            "thread_id": thread_id,
            "role": role,
            "content": content,
            "tool_events": tool_events or [],
            "created_at": now,
        }

    async def add_message(
        self,
        thread_id: str,
        role: str,
        content: str,
        tool_events: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        return await self._run(self._add_message_sync, thread_id, role, content, tool_events)

    def _update_thread_title_sync(self, thread_id: str, title: str) -> None:
        with self._conn:
            self._conn.execute("UPDATE threads SET title = ? WHERE id = ?", (title, thread_id))

    async def update_thread_title(self, thread_id: str, title: str) -> None:
        await self._run(self._update_thread_title_sync, thread_id, title)

    # ── Thread summaries & memories ──────────────────────────────────
    def _get_thread_summary_sync(self, thread_id: str) -> Optional[dict[str, Any]]:
        row = self._conn.execute(
            "SELECT thread_id, summary, upto_message_id, updated_at "
            "FROM thread_summaries WHERE thread_id = ?",
            (thread_id,),
        ).fetchone()
        return dict(row) if row else None

    async def get_thread_summary(self, thread_id: str) -> Optional[dict[str, Any]]:
        return await self._run(self._get_thread_summary_sync, thread_id)

    def _set_thread_summary_sync(
        self, thread_id: str, summary: str, upto_message_id: int
    ) -> None:
        now = _utc_now()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO thread_summaries (thread_id, summary, upto_message_id, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(thread_id) DO UPDATE SET
                    summary = excluded.summary,
                    upto_message_id = excluded.upto_message_id,
                    updated_at = excluded.updated_at
                """,
                (thread_id, summary, int(upto_message_id), now),
            )
            self._conn.execute("UPDATE threads SET updated_at = ? WHERE id = ?", (now, thread_id))

    async def set_thread_summary(
        self, thread_id: str, summary: str, upto_message_id: int
    ) -> None:
        await self._run(self._set_thread_summary_sync, thread_id, summary, upto_message_id)

    def _row_to_memory(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["tags"] = json.loads(item.pop("tags_json") or "[]")
        return item

    def _list_memories_sync(
        self, query: Optional[str], limit: int
    ) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 200))
        if query and query.strip():
            needle = f"%{query.strip()}%"
            rows = self._conn.execute(
                "SELECT id, content, tags_json, created_at, updated_at FROM memories "
                "WHERE content LIKE ? OR tags_json LIKE ? "
                "ORDER BY updated_at DESC, id DESC LIMIT ?",
                (needle, needle, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT id, content, tags_json, created_at, updated_at FROM memories "
                "ORDER BY updated_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._row_to_memory(row) for row in rows]

    async def list_memories(
        self, query: Optional[str] = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        return await self._run(self._list_memories_sync, query, limit)

    def _add_memory_sync(
        self, content: str, tags: Optional[list[str]]
    ) -> dict[str, Any]:
        now = _utc_now()
        tags_json = json.dumps(tags or [])
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO memories (content, tags_json, created_at, updated_at) "
                "VALUES (?, ?, ?, ?)",
                (content, tags_json, now, now),
            )
            memory_id = int(cur.lastrowid or 0)
        return {
            "id": memory_id,
            "content": content,
            "tags": tags or [],
            "created_at": now,
            "updated_at": now,
        }

    async def add_memory(
        self, content: str, tags: Optional[list[str]] = None
    ) -> dict[str, Any]:
        return await self._run(self._add_memory_sync, content, tags)

    def _delete_memory_sync(self, memory_id: int) -> bool:
        with self._conn:
            cur = self._conn.execute("DELETE FROM memories WHERE id = ?", (int(memory_id),))
        return cur.rowcount > 0

    async def delete_memory(self, memory_id: int) -> bool:
        return await self._run(self._delete_memory_sync, memory_id)

    # ── Watchlist ─────────────────────────────────────────────────────
    def _list_watchlist_sync(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT chat_id, chat_title, chat_type, added_at FROM watchlist "
            "ORDER BY chat_title COLLATE NOCASE ASC"
        ).fetchall()
        return [dict(row) for row in rows]

    async def list_watchlist(self) -> list[dict[str, Any]]:
        return await self._run(self._list_watchlist_sync)

    def _set_watchlist_sync(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        now = _utc_now()
        with self._conn:
            self._conn.execute("DELETE FROM watchlist")
            for item in items:
                self._conn.execute(
                    "INSERT INTO watchlist (chat_id, chat_title, chat_type, added_at) "
                    "VALUES (?, ?, ?, ?)",
                    (
                        int(item["chat_id"]),
                        str(item["chat_title"]),
                        str(item.get("chat_type", "channel")),
                        now,
                    ),
                )
        return self._list_watchlist_sync()

    async def set_watchlist(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return await self._run(self._set_watchlist_sync, items)

    def _upsert_watchlist_item_sync(
        self, chat_id: int, chat_title: str, chat_type: str
    ) -> None:
        now = _utc_now()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO watchlist (chat_id, chat_title, chat_type, added_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    chat_title = excluded.chat_title,
                    chat_type = excluded.chat_type
                """,
                (int(chat_id), chat_title, chat_type, now),
            )

    async def add_watchlist_item(
        self, chat_id: int, chat_title: str, chat_type: str = "channel"
    ) -> None:
        await self._run(self._upsert_watchlist_item_sync, chat_id, chat_title, chat_type)

    def _remove_watchlist_item_sync(self, chat_id: int) -> bool:
        with self._conn:
            cur = self._conn.execute("DELETE FROM watchlist WHERE chat_id = ?", (int(chat_id),))
        return cur.rowcount > 0

    async def remove_watchlist_item(self, chat_id: int) -> bool:
        return await self._run(self._remove_watchlist_item_sync, chat_id)

    # ── Schedules ─────────────────────────────────────────────────────
    def _row_to_schedule(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["chat_ids"] = json.loads(item.pop("chat_ids_json") or "[]")
        item["enabled"] = bool(item["enabled"])
        return item

    def _list_schedules_sync(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM schedules ORDER BY time_hhmm ASC, created_at ASC"
        ).fetchall()
        return [self._row_to_schedule(row) for row in rows]

    async def list_schedules(self) -> list[dict[str, Any]]:
        return await self._run(self._list_schedules_sync)

    def _get_schedule_sync(self, schedule_id: str) -> Optional[dict[str, Any]]:
        row = self._conn.execute("SELECT * FROM schedules WHERE id = ?", (schedule_id,)).fetchone()
        return self._row_to_schedule(row) if row else None

    async def get_schedule(self, schedule_id: str) -> Optional[dict[str, Any]]:
        return await self._run(self._get_schedule_sync, schedule_id)

    def _upsert_schedule_sync(
        self,
        name: str,
        time_hhmm: str,
        days_of_week: str,
        timezone_name: str,
        prompt: str,
        chat_ids: list[int],
        enabled: bool,
        schedule_id: Optional[str],
    ) -> dict[str, Any]:
        sid = schedule_id or uuid.uuid4().hex[:10]
        now = _utc_now()
        existing = self._get_schedule_sync(sid)
        chat_ids_json = json.dumps([int(cid) for cid in chat_ids])
        with self._conn:
            if existing is None:
                self._conn.execute(
                    """
                    INSERT INTO schedules
                        (id, name, time_hhmm, days_of_week, timezone, prompt,
                         chat_ids_json, enabled, last_run_at, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
                    """,
                    (
                        sid, name, time_hhmm, days_of_week, timezone_name,
                        prompt, chat_ids_json, int(enabled), now,
                    ),
                )
            else:
                self._conn.execute(
                    """
                    UPDATE schedules
                    SET name = ?, time_hhmm = ?, days_of_week = ?, timezone = ?,
                        prompt = ?, chat_ids_json = ?, enabled = ?
                    WHERE id = ?
                    """,
                    (
                        name, time_hhmm, days_of_week, timezone_name,
                        prompt, chat_ids_json, int(enabled), sid,
                    ),
                )
        updated = self._get_schedule_sync(sid)
        assert updated is not None
        return updated

    async def upsert_schedule(
        self,
        name: str,
        time_hhmm: str,
        days_of_week: str = "daily",
        timezone_name: str = "UTC",
        prompt: str = "Summarize what I missed.",
        chat_ids: Optional[list[int]] = None,
        enabled: bool = True,
        schedule_id: Optional[str] = None,
    ) -> dict[str, Any]:
        return await self._run(
            self._upsert_schedule_sync,
            name,
            time_hhmm,
            days_of_week,
            timezone_name,
            prompt,
            chat_ids or [],
            enabled,
            schedule_id,
        )

    def _delete_schedule_sync(self, schedule_id: str) -> bool:
        with self._conn:
            cur = self._conn.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,))
        return cur.rowcount > 0

    async def delete_schedule(self, schedule_id: str) -> bool:
        return await self._run(self._delete_schedule_sync, schedule_id)

    def _mark_schedule_ran_sync(self, schedule_id: str, ran_at_iso: str) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE schedules SET last_run_at = ? WHERE id = ?", (ran_at_iso, schedule_id)
            )

    async def mark_schedule_ran(self, schedule_id: str, ran_at_iso: Optional[str] = None) -> None:
        await self._run(self._mark_schedule_ran_sync, schedule_id, ran_at_iso or _utc_now())


class PostgresDatabase:
    """Async PostgreSQL store backed by an ``asyncpg`` connection pool."""

    def __init__(self, dsn: str):
        self._dsn = _normalize_pg_dsn(dsn)
        self._pool: Optional[asyncpg.Pool] = None

    async def init(self) -> None:
        self._pool = await asyncpg.create_pool(dsn=self._dsn, min_size=1, max_size=5)
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS threads (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'chat',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id BIGSERIAL PRIMARY KEY,
                    thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tool_events_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_thread_id ON messages(thread_id, id);

                CREATE TABLE IF NOT EXISTS thread_summaries (
                    thread_id TEXT PRIMARY KEY REFERENCES threads(id) ON DELETE CASCADE,
                    summary TEXT NOT NULL,
                    upto_message_id BIGINT NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS memories (
                    id BIGSERIAL PRIMARY KEY,
                    content TEXT NOT NULL,
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS watchlist (
                    chat_id BIGINT PRIMARY KEY,
                    chat_title TEXT NOT NULL,
                    chat_type TEXT NOT NULL,
                    added_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS schedules (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    time_hhmm TEXT NOT NULL,
                    days_of_week TEXT NOT NULL DEFAULT 'daily',
                    timezone TEXT NOT NULL DEFAULT 'UTC',
                    prompt TEXT NOT NULL,
                    chat_ids_json TEXT NOT NULL DEFAULT '[]',
                    enabled BOOLEAN NOT NULL DEFAULT TRUE,
                    last_run_at TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )

    async def aclose(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None

    def _require_pool(self) -> asyncpg.Pool:
        if self._pool is None:
            raise RuntimeError("PostgresDatabase.init() must be awaited before queries.")
        return self._pool

    async def create_thread(
        self, title: str = "New chat", source: str = "chat", thread_id: Optional[str] = None
    ) -> dict[str, Any]:
        tid = thread_id or uuid.uuid4().hex[:12]
        now = _utc_now()
        clean_title = title.strip() or "New chat"
        pool = self._require_pool()
        await pool.execute(
            "INSERT INTO threads (id, title, source, created_at, updated_at) "
            "VALUES ($1, $2, $3, $4, $5)",
            tid, clean_title, source, now, now,
        )
        return {
            "id": tid,
            "title": clean_title,
            "source": source,
            "created_at": now,
            "updated_at": now,
        }

    async def list_threads(self, limit: int = 50) -> list[dict[str, Any]]:
        pool = self._require_pool()
        rows = await pool.fetch(
            """
            SELECT t.id, t.title, t.source, t.created_at, t.updated_at,
                   (SELECT COUNT(*)::int FROM messages m WHERE m.thread_id = t.id) AS message_count
            FROM threads t
            ORDER BY t.updated_at DESC
            LIMIT $1
            """,
            limit,
        )
        return [dict(row) for row in rows]

    async def get_thread(self, thread_id: str) -> Optional[dict[str, Any]]:
        pool = self._require_pool()
        row = await pool.fetchrow(
            "SELECT id, title, source, created_at, updated_at FROM threads WHERE id = $1",
            thread_id,
        )
        if row is None:
            return None
        msg_rows = await pool.fetch(
            "SELECT id, thread_id, role, content, tool_events_json, created_at "
            "FROM messages WHERE thread_id = $1 ORDER BY id ASC",
            thread_id,
        )
        messages = []
        for m in msg_rows:
            item = dict(m)
            item["tool_events"] = json.loads(item.pop("tool_events_json") or "[]")
            messages.append(item)
        result = dict(row)
        result["messages"] = messages
        return result

    async def delete_thread(self, thread_id: str) -> bool:
        pool = self._require_pool()
        status = await pool.execute("DELETE FROM threads WHERE id = $1", thread_id)
        return status.endswith("1")

    async def add_message(
        self,
        thread_id: str,
        role: str,
        content: str,
        tool_events: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        now = _utc_now()
        events_json = json.dumps(tool_events or [])
        pool = self._require_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                msg_id = await conn.fetchval(
                    "INSERT INTO messages (thread_id, role, content, tool_events_json, created_at) "
                    "VALUES ($1, $2, $3, $4, $5) RETURNING id",
                    thread_id, role, content, events_json, now,
                )
                await conn.execute(
                    "UPDATE threads SET updated_at = $1 WHERE id = $2", now, thread_id
                )
        return {
            "id": int(msg_id),
            "thread_id": thread_id,
            "role": role,
            "content": content,
            "tool_events": tool_events or [],
            "created_at": now,
        }

    async def update_thread_title(self, thread_id: str, title: str) -> None:
        pool = self._require_pool()
        await pool.execute("UPDATE threads SET title = $1 WHERE id = $2", title, thread_id)

    async def get_thread_summary(self, thread_id: str) -> Optional[dict[str, Any]]:
        pool = self._require_pool()
        row = await pool.fetchrow(
            "SELECT thread_id, summary, upto_message_id, updated_at "
            "FROM thread_summaries WHERE thread_id = $1",
            thread_id,
        )
        return dict(row) if row else None

    async def set_thread_summary(
        self, thread_id: str, summary: str, upto_message_id: int
    ) -> None:
        now = _utc_now()
        pool = self._require_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO thread_summaries (thread_id, summary, upto_message_id, updated_at)
                    VALUES ($1, $2, $3, $4)
                    ON CONFLICT (thread_id) DO UPDATE SET
                        summary = EXCLUDED.summary,
                        upto_message_id = EXCLUDED.upto_message_id,
                        updated_at = EXCLUDED.updated_at
                    """,
                    thread_id, summary, int(upto_message_id), now,
                )
                await conn.execute(
                    "UPDATE threads SET updated_at = $1 WHERE id = $2", now, thread_id
                )

    def _row_to_memory(self, row: asyncpg.Record) -> dict[str, Any]:
        item = dict(row)
        item["tags"] = json.loads(item.pop("tags_json") or "[]")
        return item

    async def list_memories(
        self, query: Optional[str] = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        pool = self._require_pool()
        limit = max(1, min(int(limit), 200))
        if query and query.strip():
            needle = f"%{query.strip()}%"
            rows = await pool.fetch(
                "SELECT id, content, tags_json, created_at, updated_at FROM memories "
                "WHERE content ILIKE $1 OR tags_json ILIKE $1 "
                "ORDER BY updated_at DESC, id DESC LIMIT $2",
                needle, limit,
            )
        else:
            rows = await pool.fetch(
                "SELECT id, content, tags_json, created_at, updated_at FROM memories "
                "ORDER BY updated_at DESC, id DESC LIMIT $1",
                limit,
            )
        return [self._row_to_memory(row) for row in rows]

    async def add_memory(
        self, content: str, tags: Optional[list[str]] = None
    ) -> dict[str, Any]:
        now = _utc_now()
        pool = self._require_pool()
        row = await pool.fetchrow(
            "INSERT INTO memories (content, tags_json, created_at, updated_at) "
            "VALUES ($1, $2, $3, $4) RETURNING id",
            content, json.dumps(tags or []), now, now,
        )
        return {
            "id": int(row["id"]),
            "content": content,
            "tags": tags or [],
            "created_at": now,
            "updated_at": now,
        }

    async def delete_memory(self, memory_id: int) -> bool:
        pool = self._require_pool()
        status = await pool.execute("DELETE FROM memories WHERE id = $1", int(memory_id))
        return status.endswith("1")

    async def list_watchlist(self) -> list[dict[str, Any]]:
        pool = self._require_pool()
        rows = await pool.fetch(
            "SELECT chat_id, chat_title, chat_type, added_at "
            "FROM watchlist ORDER BY LOWER(chat_title) ASC"
        )
        return [dict(row) for row in rows]

    async def set_watchlist(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        now = _utc_now()
        pool = self._require_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("DELETE FROM watchlist")
                for item in items:
                    await conn.execute(
                        "INSERT INTO watchlist (chat_id, chat_title, chat_type, added_at) "
                        "VALUES ($1, $2, $3, $4)",
                        int(item["chat_id"]),
                        str(item["chat_title"]),
                        str(item.get("chat_type", "channel")),
                        now,
                    )
        return await self.list_watchlist()

    async def add_watchlist_item(
        self, chat_id: int, chat_title: str, chat_type: str = "channel"
    ) -> None:
        now = _utc_now()
        pool = self._require_pool()
        await pool.execute(
            """
            INSERT INTO watchlist (chat_id, chat_title, chat_type, added_at)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT(chat_id) DO UPDATE SET
                chat_title = EXCLUDED.chat_title,
                chat_type = EXCLUDED.chat_type
            """,
            int(chat_id), chat_title, chat_type, now,
        )

    async def remove_watchlist_item(self, chat_id: int) -> bool:
        pool = self._require_pool()
        status = await pool.execute("DELETE FROM watchlist WHERE chat_id = $1", int(chat_id))
        return status.endswith("1")

    def _row_to_schedule(self, row: asyncpg.Record) -> dict[str, Any]:
        item = dict(row)
        item["chat_ids"] = json.loads(item.pop("chat_ids_json") or "[]")
        item["enabled"] = bool(item["enabled"])
        return item

    async def list_schedules(self) -> list[dict[str, Any]]:
        pool = self._require_pool()
        rows = await pool.fetch(
            "SELECT * FROM schedules ORDER BY time_hhmm ASC, created_at ASC"
        )
        return [self._row_to_schedule(row) for row in rows]

    async def get_schedule(self, schedule_id: str) -> Optional[dict[str, Any]]:
        pool = self._require_pool()
        row = await pool.fetchrow("SELECT * FROM schedules WHERE id = $1", schedule_id)
        return self._row_to_schedule(row) if row else None

    async def upsert_schedule(
        self,
        name: str,
        time_hhmm: str,
        days_of_week: str = "daily",
        timezone_name: str = "UTC",
        prompt: str = "Summarize what I missed.",
        chat_ids: Optional[list[int]] = None,
        enabled: bool = True,
        schedule_id: Optional[str] = None,
    ) -> dict[str, Any]:
        sid = schedule_id or uuid.uuid4().hex[:10]
        now = _utc_now()
        chat_ids_json = json.dumps([int(cid) for cid in (chat_ids or [])])
        pool = self._require_pool()
        existing = await self.get_schedule(sid)
        if existing is None:
            await pool.execute(
                """
                INSERT INTO schedules
                    (id, name, time_hhmm, days_of_week, timezone, prompt,
                     chat_ids_json, enabled, last_run_at, created_at)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NULL, $9)
                """,
                sid, name, time_hhmm, days_of_week, timezone_name,
                prompt, chat_ids_json, bool(enabled), now,
            )
        else:
            await pool.execute(
                """
                UPDATE schedules
                SET name = $1, time_hhmm = $2, days_of_week = $3, timezone = $4,
                    prompt = $5, chat_ids_json = $6, enabled = $7
                WHERE id = $8
                """,
                name, time_hhmm, days_of_week, timezone_name,
                prompt, chat_ids_json, bool(enabled), sid,
            )
        updated = await self.get_schedule(sid)
        assert updated is not None
        return updated

    async def delete_schedule(self, schedule_id: str) -> bool:
        pool = self._require_pool()
        status = await pool.execute("DELETE FROM schedules WHERE id = $1", schedule_id)
        return status.endswith("1")

    async def mark_schedule_ran(self, schedule_id: str, ran_at_iso: Optional[str] = None) -> None:
        pool = self._require_pool()
        await pool.execute(
            "UPDATE schedules SET last_run_at = $1 WHERE id = $2",
            ran_at_iso or _utc_now(),
            schedule_id,
        )


async def open_database(
    database_url: Optional[str], db_path: str | Path
) -> Database | PostgresDatabase:
    """Open PostgreSQL when ``DATABASE_URL`` is set, otherwise local SQLite."""
    if database_url:
        pg = PostgresDatabase(database_url)
        await pg.init()
        return pg
    return Database(db_path)
