"""Lightweight asyncio scheduler backed by SQLite schedule definitions."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone, tzinfo
import re
from typing import Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.agent import run_agent_once
from app.bot_launcher import send_digest_dm
from app.db import DatabaseProtocol
from app.utils import log_action

logger = logging.getLogger(__name__)

_WEEKDAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_OFFSET_RE = re.compile(r"^(?:UTC|GMT)?([+-])(\d{1,2})(?::?(\d{2}))?$", re.IGNORECASE)


def _resolve_tz(tz_name: str) -> tzinfo:
    name = (tz_name or "UTC").strip()
    if name.upper() in {"UTC", "Z", "GMT"}:
        return timezone.utc
    offset_match = _OFFSET_RE.match(name)
    if offset_match:
        sign = 1 if offset_match.group(1) == "+" else -1
        hours = int(offset_match.group(2))
        minutes = int(offset_match.group(3) or 0)
        return timezone(sign * timedelta(hours=hours, minutes=minutes))
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        logger.warning("Timezone %r unavailable locally; falling back to UTC", name)
        return timezone.utc


def _matches_day(days_spec: str, local_dt: datetime) -> bool:
    spec = (days_spec or "daily").strip().lower()
    weekday = _WEEKDAY_NAMES[local_dt.weekday()]
    if spec == "daily":
        return True
    if spec == "weekdays":
        return local_dt.weekday() < 5
    if spec == "weekends":
        return local_dt.weekday() >= 5
    allowed = {part.strip()[:3] for part in spec.split(",") if part.strip()}
    return weekday in allowed


def is_schedule_due(schedule: dict[str, Any], now_utc: Optional[datetime] = None) -> bool:
    """Return True when an enabled schedule matches the current minute and hasn't run yet."""
    if not schedule.get("enabled"):
        return False

    utc_now = now_utc or datetime.now(timezone.utc)
    tz_name = schedule.get("timezone") or "UTC"
    tz = _resolve_tz(tz_name)

    local_now = utc_now.astimezone(tz)
    if not _matches_day(schedule.get("days_of_week", "daily"), local_now):
        return False

    try:
        hh, mm = (int(part) for part in str(schedule["time_hhmm"]).split(":"))
    except (KeyError, TypeError, ValueError):
        return False

    if local_now.hour != hh or local_now.minute != mm:
        return False

    last_run_raw = schedule.get("last_run_at")
    if last_run_raw:
        try:
            last_local = datetime.fromisoformat(last_run_raw).astimezone(tz)
            if (
                last_local.year == local_now.year
                and last_local.month == local_now.month
                and last_local.day == local_now.day
                and last_local.hour == local_now.hour
                and last_local.minute == local_now.minute
            ):
                return False
        except ValueError:
            pass

    return True


def _build_schedule_prompt(schedule: dict[str, Any]) -> str:
    base = schedule.get("prompt") or "Summarize what I missed."
    chat_ids = schedule.get("chat_ids") or []
    if chat_ids:
        ids_str = ", ".join(str(cid) for cid in chat_ids)
        return (
            f"{base}\n\n"
            f"Scheduled target chat IDs: {ids_str}. "
            "Read unread (or last 24h) messages from these chats."
        )
    return (
        f"{base}\n\n"
        "Use my Watchlist chats (or top unread chats if my watchlist is empty) and read what I missed."
    )


async def execute_schedule(
    schedule: dict[str, Any],
    db: DatabaseProtocol,
    user_client,
    bot=None,
    groq_client=None,
) -> dict[str, Any]:
    """Run one schedule, save it as a Mini App thread, and push via Bot DM."""
    prompt = _build_schedule_prompt(schedule)
    content, tool_events = await run_agent_once(
        user_client=user_client,
        db=db,
        user_message=prompt,
        user_timezone=schedule.get("timezone") or "UTC",
        groq_client=groq_client,
    )

    thread = await db.create_thread(title=f"📅 {schedule['name']}", source="schedule")
    await db.add_message(thread["id"], "user", schedule.get("prompt") or "Scheduled digest")
    await db.add_message(thread["id"], "assistant", content, tool_events=tool_events)
    await db.mark_schedule_ran(schedule["id"])
    await send_digest_dm(bot, schedule["name"], content, thread_id=thread["id"])
    log_action("schedule", schedule["name"], "executed", f"thread={thread['id']}")
    return {"thread_id": thread["id"], "content": content, "tool_events": tool_events}


class SchedulerRunner:
    """Polls SQLite schedules every 20 seconds and executes due jobs."""

    def __init__(self, db: DatabaseProtocol, get_user_client, get_bot, poll_seconds: float = 20.0):
        self.db = db
        self.get_user_client = get_user_client
        self.get_bot = get_bot
        self.poll_seconds = poll_seconds
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()
        self._running_ids: set[str] = set()

    def start(self) -> None:
        if self._task is None:
            self._stop_event.clear()
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def tick(self, now_utc: Optional[datetime] = None) -> None:
        user_client = self.get_user_client()
        if user_client is None:
            return
        schedules = await self.db.list_schedules()
        for schedule in schedules:
            sid = schedule["id"]
            if sid in self._running_ids or not is_schedule_due(schedule, now_utc=now_utc):
                continue
            self._running_ids.add(sid)
            try:
                await execute_schedule(schedule, self.db, user_client, bot=self.get_bot())
            except Exception:
                logger.exception("Scheduled job %r (%s) failed", schedule["name"], sid)
            finally:
                self._running_ids.discard(sid)

    async def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self.tick()
            except Exception:
                logger.exception("Scheduler loop error")
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self.poll_seconds)
            except asyncio.TimeoutError:
                continue
