"""Lightweight asyncio scheduler backed by SQLite schedule definitions."""

from __future__ import annotations

import asyncio
import logging
import math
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
DEFAULT_WINDOW_HOURS = 24.0
MIN_WINDOW_HOURS = 1.0
MAX_WINDOW_HOURS = 168.0
WINDOW_GRACE_HOURS = 12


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


def _max_gap_days(days_spec: str) -> int:
    """Longest wait between consecutive scheduled days in a week."""
    spec = (days_spec or "daily").strip().lower()
    if spec == "daily":
        allowed = set(range(7))
    elif spec == "weekdays":
        allowed = set(range(5))
    elif spec == "weekends":
        allowed = {5, 6}
    else:
        names = {part.strip()[:3] for part in spec.split(",") if part.strip()}
        allowed = {i for i, name in enumerate(_WEEKDAY_NAMES) if name in names}
    if not allowed:
        return 1
    ordered = sorted(allowed)
    gaps = [b - a for a, b in zip(ordered, ordered[1:])]
    gaps.append(ordered[0] + 7 - ordered[-1])
    return max(gaps)


def _window_cap_hours(days_spec: str) -> float:
    return min(MAX_WINDOW_HOURS, _max_gap_days(days_spec) * 24.0 + WINDOW_GRACE_HOURS)


def _parse_utc(raw: Any) -> Optional[datetime]:
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _schedule_window(
    schedule: dict[str, Any], now_utc: Optional[datetime] = None
) -> tuple[datetime, datetime, int, float, str]:
    """Return (since, now, tool_hours, window_hours, note) for a scheduled run."""
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    cap = _window_cap_hours(str(schedule.get("days_of_week") or "daily"))
    last = _parse_utc(schedule.get("last_run_at"))
    if last is None:
        since = now - timedelta(hours=DEFAULT_WINDOW_HOURS)
        note = (
            "No previous successful run is recorded, so this covers the default "
            f"last {DEFAULT_WINDOW_HOURS:g} hours."
        )
    else:
        elapsed = (now - last).total_seconds() / 3600
        if elapsed <= 0:
            since = now - timedelta(hours=DEFAULT_WINDOW_HOURS)
            note = (
                "The previous run time is not before now, so this covers the default "
                f"last {DEFAULT_WINDOW_HOURS:g} hours."
            )
        elif elapsed > cap:
            since = now - timedelta(hours=cap)
            note = (
                f"The last successful run was {elapsed:.1f} hours ago; this is capped "
                f"at {cap:g} hours for this schedule."
            )
        elif elapsed < MIN_WINDOW_HOURS:
            since = now - timedelta(hours=MIN_WINDOW_HOURS)
            note = (
                "The last successful run was under an hour ago; the minimum window "
                f"is {MIN_WINDOW_HOURS:g} hour."
            )
        else:
            since = last
            note = "This covers the time since the last successful run."
    hours = (now - since).total_seconds() / 3600
    tool_hours = max(1, math.ceil(hours))
    return since, now, tool_hours, hours, note


def _build_schedule_prompt(
    schedule: dict[str, Any], now_utc: Optional[datetime] = None
) -> str:
    base = str(schedule.get("prompt") or "Summarize what I missed.").strip()
    tz_name = str(schedule.get("timezone") or "UTC")
    tz = _resolve_tz(tz_name)
    since, now, tool_hours, window_hours, window_note = _schedule_window(
        schedule, now_utc=now_utc
    )
    since_local = since.astimezone(tz)
    now_local = now.astimezone(tz)

    chat_ids = schedule.get("chat_ids") or []
    if chat_ids:
        ids_str = ", ".join(str(cid) for cid in chat_ids)
        targets = (
            f"Scheduled target chat IDs: {ids_str}. Read these chats with "
            f'read_chat_messages using mode="since" and hours={tool_hours}.'
        )
    else:
        targets = (
            "Use my Watchlist chats (get_watchlist; if my watchlist is empty, call "
            "list_unread_chats and pick the most relevant chats), and read them with "
            f'read_chat_messages using mode="since" and hours={tool_hours}.'
        )

    return (
        "My instructions for this digest (follow these first; where they conflict "
        "with the default output format below, they win):\n"
        f"{base}\n\n"
        "Time window:\n"
        f"- Now: {now_local.isoformat(timespec='minutes')} ({tz_name})\n"
        f"- Cover from {since_local.isoformat(timespec='minutes')} to "
        f"{now_local.isoformat(timespec='minutes')} ({window_hours:.1f} hours). "
        f"{window_note}\n"
        "- Use read_chat_messages with mode=\"since\" and "
        f"hours={tool_hours} for every chat (rounded up to a whole hour so nothing "
        "at the start of the window is missed; do not default to unread or a "
        "24-hour window).\n\n"
        "Research:\n"
        f"{targets}\n\n"
        "Default output format (use this unless my instructions above ask for a "
        "different format):\n"
        "- Start with a 2-3 line **TL;DR**.\n"
        "- Then use only these section headings, in this order, omitting any "
        "section with nothing to report:\n"
        "  - **Needs you now**: questions or requests waiting on my reply, "
        "mentions, deadlines, or anything urgent.\n"
        "  - **Important**: significant news, decisions, and updates from people "
        "or groups.\n"
        "  - **Worth knowing**: notable posts and messages, grouped by topic, one "
        "or two sentences each.\n"
        "  - **Low priority**: optional one-line catch-all for anything else "
        "notable.\n"
        "- Be specific (names, numbers, times) and keep it scannable; preserve "
        "relevant URLs and @mentions.\n"
        "- If nothing important happened in the window, say so in **TL;DR** "
        "instead of inventing or padding items."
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
