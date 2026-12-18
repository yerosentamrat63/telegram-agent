from app.db import Database, PostgresDatabase, _normalize_pg_dsn, open_database


async def test_threads_and_messages_crud(tmp_path):
    db = Database(tmp_path / "app.db")
    try:
        thread = await db.create_thread(title="Codenight summary")
        await db.add_message(thread["id"], "user", "Summarize Codenight")
        await db.add_message(
            thread["id"],
            "assistant",
            "Here is the summary.",
            tool_events=[{"name": "read_chat_messages", "summary": "10 msgs"}],
        )

        threads = await db.list_threads()
        assert len(threads) == 1
        assert threads[0]["message_count"] == 2

        loaded = await db.get_thread(thread["id"])
        assert loaded is not None
        assert [m["role"] for m in loaded["messages"]] == ["user", "assistant"]
        assert loaded["messages"][1]["tool_events"][0]["name"] == "read_chat_messages"

        assert await db.delete_thread(thread["id"]) is True
        assert await db.get_thread(thread["id"]) is None
    finally:
        db.close()


async def test_thread_summary_and_memories(tmp_path):
    db = Database(tmp_path / "app.db")
    try:
        thread = await db.create_thread(title="Long thread")
        assert await db.get_thread_summary(thread["id"]) is None

        await db.set_thread_summary(thread["id"], "Older context", 5)
        stored = await db.get_thread_summary(thread["id"])
        assert stored is not None
        assert stored["summary"] == "Older context"
        assert stored["upto_message_id"] == 5

        await db.set_thread_summary(thread["id"], "Updated context", 9)
        stored = await db.get_thread_summary(thread["id"])
        assert stored is not None and stored["summary"] == "Updated context"
        assert stored["upto_message_id"] == 9

        first = await db.add_memory("Prefers concise summaries", tags=["preferences"])
        second = await db.add_memory("Interested in AI internships", tags=["work"])
        assert first["id"] != second["id"]
        assert first["tags"] == ["preferences"]

        all_items = await db.list_memories()
        assert {item["content"] for item in all_items} == {
            "Prefers concise summaries",
            "Interested in AI internships",
        }
        filtered = await db.list_memories(query="internships")
        assert [item["content"] for item in filtered] == ["Interested in AI internships"]

        assert await db.delete_memory(first["id"]) is True
        assert await db.delete_memory(first["id"]) is False
        remaining = await db.list_memories()
        assert [item["content"] for item in remaining] == ["Interested in AI internships"]
    finally:
        db.close()


async def test_watchlist_crud(tmp_path):
    db = Database(tmp_path / "app.db")
    try:
        await db.add_watchlist_item(10, "Tech News", "channel")
        await db.add_watchlist_item(20, "Codenight", "group")
        items = await db.list_watchlist()
        assert [i["chat_title"] for i in items] == ["Codenight", "Tech News"]

        await db.remove_watchlist_item(10)
        assert [i["chat_id"] for i in await db.list_watchlist()] == [20]

        await db.set_watchlist([{"chat_id": 99, "chat_title": "Jobs", "chat_type": "channel"}])
        assert [i["chat_id"] for i in await db.list_watchlist()] == [99]
    finally:
        db.close()


async def test_schedules_crud(tmp_path):
    db = Database(tmp_path / "app.db")
    try:
        sched = await db.upsert_schedule(
            name="Morning",
            time_hhmm="08:30",
            days_of_week="weekdays",
            timezone_name="Africa/Addis_Ababa",
            prompt="What did I miss?",
            chat_ids=[1, 2],
        )
        assert sched["enabled"] is True
        assert sched["chat_ids"] == [1, 2]

        updated = await db.upsert_schedule(
            name="Morning Updated",
            time_hhmm="09:00",
            days_of_week="daily",
            timezone_name="UTC",
            prompt="Digest",
            chat_ids=[],
            enabled=False,
            schedule_id=sched["id"],
        )
        assert updated["name"] == "Morning Updated"
        assert updated["enabled"] is False

        await db.mark_schedule_ran(sched["id"], "2026-12-18T09:00:00+00:00")
        loaded = await db.get_schedule(sched["id"])
        assert loaded is not None and loaded["last_run_at"] == "2026-12-18T09:00:00+00:00"

        assert await db.delete_schedule(sched["id"]) is True
        assert await db.list_schedules() == []
    finally:
        db.close()


async def test_open_database_uses_sqlite_when_url_unset(tmp_path):
    db = await open_database(None, tmp_path / "fallback.db")
    try:
        assert isinstance(db, Database)
    finally:
        await db.aclose()


def test_normalize_pg_dsn():
    assert _normalize_pg_dsn("postgres://u:p@h/db") == "postgresql://u:p@h/db"
    assert _normalize_pg_dsn("postgresql://u:p@h/db") == "postgresql://u:p@h/db"
    pg = PostgresDatabase("postgres://u:p@h/db")
    assert pg._dsn == "postgresql://u:p@h/db"
