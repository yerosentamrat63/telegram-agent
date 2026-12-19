from datetime import datetime, timezone

from app.db import Database
from app.scheduler import (
    _build_schedule_prompt,
    _window_cap_hours,
    execute_schedule,
    is_schedule_due,
)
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


def test_window_cap_adapts_to_schedule_cadence():
    assert _window_cap_hours("daily") == 36.0
    assert _window_cap_hours("weekdays") == 84.0
    assert _window_cap_hours("weekends") == 156.0
    assert _window_cap_hours("mon,wed") == 132.0
    assert _window_cap_hours("mon") == 168.0


def test_build_schedule_prompt_first_run_and_triage_format():
    now = datetime(2026, 12, 18, 6, 0, tzinfo=timezone.utc)
    schedule = {
        "prompt": "Extract internships only.",
        "chat_ids": [123, 456],
        "days_of_week": "daily",
        "timezone": "UTC+03:00",
        "last_run_at": None,
    }

    prompt = _build_schedule_prompt(schedule, now_utc=now)

    assert "Extract internships only." in prompt
    assert "they win" in prompt
    assert "No previous successful run is recorded" in prompt
    assert (
        "Cover from 2026-12-17T09:00+03:00 to 2026-12-18T09:00+03:00 (24.0 hours)."
        in prompt
    )
    assert 'mode="since"' in prompt
    assert "hours=24" in prompt
    assert "Scheduled target chat IDs: 123, 456" in prompt
    for heading in ("TL;DR", "Needs you now", "Important", "Worth knowing", "Low priority"):
        assert heading in prompt


def test_build_schedule_prompt_uses_last_run_and_watchlist():
    now = datetime(2026, 12, 18, 6, 0, tzinfo=timezone.utc)
    schedule = {
        "prompt": "Summarize what I missed.",
        "chat_ids": [],
        "days_of_week": "daily",
        "timezone": "UTC",
        "last_run_at": "2026-12-18T03:30:00+00:00",
    }

    prompt = _build_schedule_prompt(schedule, now_utc=now)

    assert (
        "Cover from 2026-12-18T03:30+00:00 to 2026-12-18T06:00+00:00 (2.5 hours)."
        in prompt
    )
    assert "hours=3" in prompt
    assert "Use my Watchlist chats" in prompt
    assert "list_unread_chats" in prompt


def test_build_schedule_prompt_caps_and_floors_window():
    now = datetime(2026, 12, 18, 6, 0, tzinfo=timezone.utc)
    weekdays = {
        "prompt": "Summarize.",
        "days_of_week": "weekdays",
        "timezone": "UTC",
        "last_run_at": "2026-12-12T06:00:00+00:00",
    }
    capped = _build_schedule_prompt(weekdays, now_utc=now)
    assert (
        "Cover from 2026-12-14T18:00+00:00 to 2026-12-18T06:00+00:00 (84.0 hours)."
        in capped
    )
    assert "capped at 84 hours" in capped
    assert "hours=84" in capped

    recent = {
        "prompt": "Summarize.",
        "days_of_week": "daily",
        "timezone": "UTC",
        "last_run_at": "2026-12-18T05:50:00+00:00",
    }
    floored = _build_schedule_prompt(recent, now_utc=now)
    assert (
        "Cover from 2026-12-18T05:00+00:00 to 2026-12-18T06:00+00:00 (1.0 hours)."
        in floored
    )
    assert "minimum window is 1 hour" in floored
    assert "hours=1" in floored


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
