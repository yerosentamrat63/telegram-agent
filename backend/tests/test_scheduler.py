from datetime import datetime, timezone

from app.db import Database
from app.scheduler import execute_schedule, is_schedule_due
from tests.fakes import FakeBot, FakeGroq, FakeUserClient


def test_is_schedule_due_matches_timezone_and_prevents_double_run():
    # 06:00 UTC == 09:00 UTC+03:00, Friday 2026-12-18
    now_utc = datetime(2026, 12, 18, 6, 0, tzinfo=timezone.utc)
    sched = {
        "id": "s1",
        "enabled": True,
        "time_hhmm": "09:00",
        "days_of_week": "weekdays",
        "timezone": "UTC+03:00",
        "last_run_at": None,
    }
    assert is_schedule_due(sched, now_utc=now_utc) is True

    sched["last_run_at"] = "2026-12-18T06:00:10+00:00"
    assert is_schedule_due(sched, now_utc=now_utc) is False

    sched["last_run_at"] = None
    sched["days_of_week"] = "weekends"
    assert is_schedule_due(sched, now_utc=now_utc) is False


async def test_execute_schedule_saves_thread_and_pushes_dm(tmp_path):
    db = Database(tmp_path / "app.db")
    try:
        sched = await db.upsert_schedule(
            name="Morning Digest",
            time_hhmm="09:00",
            prompt="Summarize unread",
        )
        bot = FakeBot()
        groq = FakeGroq(["Here is your morning digest."])

        result = await execute_schedule(
            schedule=sched,
            db=db,
            user_client=FakeUserClient(),
            bot=bot,
            groq_client=groq,
        )

        assert "morning digest" in result["content"].lower()
        thread = await db.get_thread(result["thread_id"])
        assert thread is not None
        assert thread["source"] == "schedule"
        assert len(thread["messages"]) == 2
        assert len(bot.sent) == 1
        assert bot.sent[0][0] == 42
        assert "Morning Digest" in bot.sent[0][1]
    finally:
        db.close()
