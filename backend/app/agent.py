"""Groq tool-calling agent for summarizing and extracting info from Telegram."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator, Optional

from groq import Groq

from app import config
from app.db import DatabaseProtocol
from app.tg_source import (
    fetch_messages,
    list_dialogs,
    list_folders,
    resolve_chat,
    unread_for,
)
from app.utils import clamp_count

logger = logging.getLogger(__name__)

client = Groq(api_key=config.GROQ_API_KEY)

MAX_MESSAGE_CHARS = 2000
MAX_TOOL_CHARS = 18000
MAX_TOOL_ROUNDS = 6
MAX_WATCHLIST_AUTO_CHATS = 6

_TIME_RE = re.compile(r"^(?:[01]?\d|2[0-3]):[0-5]\d$")

SYSTEM_PROMPT = """You are a focused, read-only Telegram assistant inside the user's personal Mini App.
Your job is to summarize Telegram chats/channels/DMs, extract specific information (e.g., internships, links,
announcements, action items), answer follow-up questions, and manage the user's digest schedules and watchlist.

Rules:
1. You are STRICTLY READ-ONLY on Telegram: you cannot send, edit, or delete Telegram messages or chats.
   Never claim you did.
2. When the user asks "what have I missed?" or for a general briefing without naming specific chats:
   - First call `get_watchlist`.
   - If the watchlist has entries, read unread messages (falling back to the last 24h if needed)
     for up to 6 watchlist chats.
   - If the watchlist is empty, call `list_unread_chats` and read up to 6 of the most relevant unread
     chats, then list any remaining unread chats and offer to check them.
3. Always ground your answer ONLY in tool outputs. Never invent messages, senders, or links.
4. Keep summaries clear and scannable (use concise sections and bullets, and preserve URLs/@mentions
   when extracting info).
5. When creating a schedule, normalize the time to 24-hour HH:MM format and use the user's timezone
   ({user_timezone}) unless they specify another.
"""

TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_unread_chats",
            "description": "List Telegram chats, channels, groups, or DMs that currently have unread messages.",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Max chats to return (1-50).", "default": 20},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_chats",
            "description": "Search Telegram chats/channels/groups/DMs by name or @username.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Partial chat name or @username (empty lists top dialogs).",
                    },
                    "chat_type": {
                        "type": "string",
                        "enum": ["channel", "group", "dm"],
                        "description": "Optional filter by dialog type.",
                    },
                    "limit": {"type": "integer", "default": 20},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_folders",
            "description": "List the user's Telegram chat folders and the chat IDs included in each folder.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_watchlist",
            "description": "Get the user's pinned watchlist of chats used by default for 'what did I miss?' briefings.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_watchlist",
            "description": "Add or remove a chat from the user's watchlist.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["add", "remove"]},
                    "target": {"type": "string", "description": "Chat name, @username, or numeric chat ID."},
                },
                "required": ["action", "target"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_chat_messages",
            "description": "Fetch text messages from a specific chat/channel/DM for summarizing or extracting info.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "description": "Chat ID, @username, or name."},
                    "mode": {
                        "type": "string",
                        "enum": ["last", "unread", "since"],
                        "description": (
                            "'last' fetches newest N messages; 'unread' fetches unread count; "
                            "'since' fetches messages from the last N hours."
                        ),
                        "default": "last",
                    },
                    "count": {"type": "integer", "description": "Number of messages (1-500).", "default": 50},
                    "hours": {"type": "integer", "description": "Used when mode='since', e.g. 24 for last 24h."},
                },
                "required": ["target"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_schedules",
            "description": "List all configured automated digest schedules.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "upsert_schedule",
            "description": "Create or update an automated digest schedule.",
            "parameters": {
                "type": "object",
                "properties": {
                    "schedule_id": {"type": "string", "description": "Existing schedule ID when updating."},
                    "name": {"type": "string", "description": "Short label, e.g. 'Morning Tech Digest'."},
                    "time_hhmm": {"type": "string", "description": "24-hour time HH:MM, e.g. '09:00' or '20:30'."},
                    "days_of_week": {
                        "type": "string",
                        "description": (
                            "'daily', 'weekdays', 'weekends', or comma-separated mon,tue,wed,thu,fri,sat,sun."
                        ),
                        "default": "daily",
                    },
                    "timezone": {"type": "string", "description": "IANA timezone, e.g. 'Africa/Addis_Ababa' or 'UTC'."},
                    "prompt": {"type": "string", "description": "What to summarize or extract when the schedule runs."},
                    "targets": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional list of chat names/IDs; omit or leave empty to use the Watchlist.",
                    },
                    "enabled": {"type": "boolean", "default": True},
                },
                "required": ["name", "time_hhmm", "prompt"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_schedule",
            "description": "Delete an automated digest schedule by ID.",
            "parameters": {
                "type": "object",
                "properties": {"schedule_id": {"type": "string"}},
                "required": ["schedule_id"],
            },
        },
    },
]


def format_transcript(messages, max_chars: int = MAX_TOOL_CHARS) -> str:
    """Format oldest-first messages within character budget, keeping newest lines."""
    lines: list[str] = []
    used = 0
    for msg in reversed(messages):
        text = msg.text
        if len(text) > MAX_MESSAGE_CHARS:
            text = text[:MAX_MESSAGE_CHARS].rstrip() + " …"
        stamp = msg.date_iso[:16].replace("T", " ") if msg.date_iso else ""
        prefix = f"[{stamp}] " if stamp else ""
        line = f"{prefix}{msg.sender}: {' '.join(text.split())}"
        used += len(line) + 1
        if used > max_chars and lines:
            break
        lines.append(line)
    lines.reverse()
    return "\n".join(lines)


def _tool_label(name: str, args: dict[str, Any]) -> str:
    if name == "list_unread_chats":
        return "Checking unread chats"
    if name == "search_chats":
        q = args.get("query") or ""
        return f"Searching chats for '{q}'" if q else "Listing chats"
    if name == "list_folders":
        return "Checking Telegram folders"
    if name == "get_watchlist":
        return "Loading watchlist"
    if name == "update_watchlist":
        return f"Updating watchlist ({args.get('target', '')})"
    if name == "read_chat_messages":
        return f"Reading {args.get('target', 'chat')}"
    if name == "list_schedules":
        return "Checking schedules"
    if name == "upsert_schedule":
        return f"Saving schedule '{args.get('name', '')}'"
    if name == "delete_schedule":
        return "Deleting schedule"
    return name


def _normalize_hhmm(raw: str) -> str:
    cleaned = raw.strip()
    if not _TIME_RE.match(cleaned):
        raise ValueError(f"Invalid time '{raw}'. Expected 24-hour HH:MM format (e.g. 09:00).")
    hh, mm = cleaned.split(":")
    return f"{int(hh):02d}:{int(mm):02d}"


async def execute_tool(
    name: str,
    args: dict[str, Any],
    user_client,
    db: DatabaseProtocol,
    user_timezone: str,
) -> tuple[str, str]:
    """Run one agent tool, returning (json_payload_for_llm, short_summary_for_ui)."""
    if name == "list_unread_chats":
        limit = max(1, min(int(args.get("limit") or 20), 50))
        chats = await list_dialogs(user_client, unread_only=True, limit=limit)
        payload = [
            {"id": c.id, "name": c.name, "type": c.chat_type, "unread": c.unread or 0, "username": c.username}
            for c in chats
        ]
        return json.dumps({"unread_chats": payload}), f"Found {len(payload)} unread chat(s)"

    if name == "search_chats":
        query = args.get("query") or None
        chat_type = args.get("chat_type") or None
        limit = max(1, min(int(args.get("limit") or 20), 50))
        chats = await list_dialogs(user_client, query=query, chat_type=chat_type, limit=limit)
        payload = [
            {"id": c.id, "name": c.name, "type": c.chat_type, "unread": c.unread or 0, "username": c.username}
            for c in chats
        ]
        return json.dumps({"chats": payload}), f"Found {len(payload)} matching chat(s)"

    if name == "list_folders":
        folders = await list_folders(user_client)
        folder_payload = [
            {"id": f.id, "title": f.title, "chat_ids": f.include_peer_ids} for f in folders
        ]
        return json.dumps({"folders": folder_payload}), f"Found {len(folder_payload)} folder(s)"

    if name == "get_watchlist":
        items = await db.list_watchlist()
        return json.dumps({"watchlist": items}), f"{len(items)} chat(s) on watchlist"

    if name == "update_watchlist":
        action = args.get("action")
        target = str(args.get("target") or "").strip()
        chat = await resolve_chat(user_client, target)
        if chat is None:
            return json.dumps({"error": f"Could not find chat: {target}"}), f"Chat not found: {target}"
        if action == "add":
            await db.add_watchlist_item(chat.id, chat.name, chat.chat_type)
            return json.dumps({"added": {"chat_id": chat.id, "chat_title": chat.name}}), f"Pinned {chat.name}"
        removed = await db.remove_watchlist_item(chat.id)
        return json.dumps({"removed": removed, "chat_id": chat.id}), f"Removed {chat.name}"

    if name == "read_chat_messages":
        target = str(args.get("target") or "").strip()
        chat = await resolve_chat(user_client, target)
        if chat is None:
            return json.dumps({"error": f"Could not find chat: {target}"}), f"Not found: {target}"

        mode = str(args.get("mode") or "last").lower()
        since_dt: Optional[datetime] = None
        if mode == "unread":
            unread_count = await unread_for(user_client, chat)
            if unread_count == 0:
                return (
                    json.dumps({"chat": chat.name, "chat_id": chat.id, "messages_count": 0, "transcript": ""}),
                    f"{chat.name}: 0 unread",
                )
            limit = clamp_count(unread_count)
        elif mode == "since":
            hours = max(1, min(int(args.get("hours") or 24), 168))
            since_dt = datetime.now(timezone.utc) - timedelta(hours=hours)
            limit = clamp_count(args.get("count") or 200)
        else:
            limit = clamp_count(args.get("count") or 50)

        messages = await fetch_messages(user_client, chat, count=limit, since=since_dt)
        transcript_text = format_transcript(messages)
        result = {
            "chat": chat.name,
            "chat_id": chat.id,
            "type": chat.chat_type,
            "messages_count": len(messages),
            "transcript": transcript_text,
        }
        return json.dumps(result), f"{chat.name}: {len(messages)} msg(s)"

    if name == "list_schedules":
        schedules = await db.list_schedules()
        return json.dumps({"schedules": schedules}), f"{len(schedules)} schedule(s)"

    if name == "upsert_schedule":
        try:
            hhmm = _normalize_hhmm(str(args.get("time_hhmm", "")))
        except ValueError as exc:
            return json.dumps({"error": str(exc)}), "Invalid time format"

        resolved_ids: list[int] = []
        for t in args.get("targets") or []:
            chat = await resolve_chat(user_client, str(t))
            if chat is not None:
                resolved_ids.append(chat.id)

        sched = await db.upsert_schedule(
            name=str(args.get("name") or "Digest"),
            time_hhmm=hhmm,
            days_of_week=str(args.get("days_of_week") or "daily").lower(),
            timezone_name=str(args.get("timezone") or user_timezone or config.DEFAULT_TIMEZONE),
            prompt=str(args.get("prompt") or "Summarize what I missed."),
            chat_ids=resolved_ids,
            enabled=bool(args.get("enabled", True)),
            schedule_id=args.get("schedule_id"),
        )
        return json.dumps({"schedule": sched}), f"Saved '{sched['name']}' @ {sched['time_hhmm']}"

    if name == "delete_schedule":
        sid = str(args.get("schedule_id") or "")
        deleted = await db.delete_schedule(sid)
        return json.dumps({"deleted": deleted, "schedule_id": sid}), "Deleted" if deleted else "Not found"

    return json.dumps({"error": f"Unknown tool: {name}"}), f"Unknown tool: {name}"


def _next_completion(groq_client, messages: list[dict[str, Any]]):
    return groq_client.chat.completions.create(
        model=config.GROQ_MODEL,
        messages=messages,
        tools=TOOLS_SCHEMA,
        tool_choice="auto",
        stream=True,
    )


def _consume_completion(response) -> tuple[list[str], list[dict[str, Any]]]:
    """Read either a streaming iterator or a non-streaming response from Groq."""
    # Support non-streaming test doubles cleanly
    if hasattr(response, "choices"):
        msg = response.choices[0].message
        content = msg.content or ""
        tcs = getattr(msg, "tool_calls", None) or []
        calls = [
            {
                "id": tc.id,
                "type": "function",
                "function": {"name": tc.function.name, "arguments": tc.function.arguments or "{}"},
            }
            for tc in tcs
        ]
        return ([content] if content else []), calls

    tokens: list[str] = []
    tool_acc: dict[int, dict[str, Any]] = {}
    for chunk in response:
        if not getattr(chunk, "choices", None):
            continue
        delta = chunk.choices[0].delta
        piece = getattr(delta, "content", None)
        if piece:
            tokens.append(piece)
        for tc in getattr(delta, "tool_calls", None) or []:
            idx = getattr(tc, "index", 0)
            entry = tool_acc.setdefault(
                idx, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
            )
            if getattr(tc, "id", None):
                entry["id"] = tc.id
            fn = getattr(tc, "function", None)
            if fn:
                if getattr(fn, "name", None):
                    entry["function"]["name"] += fn.name
                if getattr(fn, "arguments", None):
                    entry["function"]["arguments"] += fn.arguments

    ordered_calls = [tool_acc[i] for i in sorted(tool_acc)]
    return tokens, ordered_calls


async def run_agent_stream(
    user_client,
    db: DatabaseProtocol,
    user_message: str,
    history: Optional[list[dict[str, Any]]] = None,
    user_timezone: Optional[str] = None,
    groq_client=None,
) -> AsyncIterator[dict[str, Any]]:
    """Run the multi-round Groq tool-calling loop, yielding UI progress & tokens."""
    llm = groq_client or client
    tz_name = user_timezone or config.DEFAULT_TIMEZONE
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT.format(user_timezone=tz_name)}
    ]
    for item in (history or [])[-12:]:
        if item.get("role") in {"user", "assistant"} and item.get("content"):
            messages.append({"role": item["role"], "content": item["content"]})
    messages.append({"role": "user", "content": user_message})

    tool_events: list[dict[str, Any]] = []
    yield {"event": "status", "data": {"text": "Thinking…"}}

    for _round in range(MAX_TOOL_ROUNDS):
        # Note: consuming the sync stream in a thread keeps event loop responsive.
        # If the model returns text without tool calls, we emit streamed chunks.
        raw_response = await asyncio.to_thread(_next_completion, llm, messages)
        if hasattr(raw_response, "choices"):
            tokens, tool_calls = _consume_completion(raw_response)
        else:
            # Stream live tokens when it's a pure text reply, or accumulate tool calls.
            tokens = []
            tool_acc: dict[int, dict[str, Any]] = {}

            def _iter_next(it):
                try:
                    return next(it), False
                except StopIteration:
                    return None, True

            it = iter(raw_response)
            while True:
                chunk, done = await asyncio.to_thread(_iter_next, it)
                if done:
                    break
                if not getattr(chunk, "choices", None):
                    continue
                delta = chunk.choices[0].delta
                piece = getattr(delta, "content", None)
                if piece:
                    tokens.append(piece)
                    yield {"event": "token", "data": {"text": piece}}
                for tc in getattr(delta, "tool_calls", None) or []:
                    idx = getattr(tc, "index", 0)
                    entry = tool_acc.setdefault(
                        idx, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                    )
                    if getattr(tc, "id", None):
                        entry["id"] = tc.id
                    fn = getattr(tc, "function", None)
                    if fn:
                        if getattr(fn, "name", None):
                            entry["function"]["name"] += fn.name
                        if getattr(fn, "arguments", None):
                            entry["function"]["arguments"] += fn.arguments
            tool_calls = [tool_acc[i] for i in sorted(tool_acc)]
            # If non-streaming response wasn't streamed above, nothing extra needed.
            if not tool_calls:
                full_text = "".join(tokens).strip()
                yield {"event": "done", "data": {"content": full_text, "tool_events": tool_events}}
                return

        if not tool_calls:
            full_text = "".join(tokens).strip()
            for piece in tokens:
                yield {"event": "token", "data": {"text": piece}}
            yield {"event": "done", "data": {"content": full_text, "tool_events": tool_events}}
            return

        messages.append(
            {"role": "assistant", "content": "".join(tokens) or None, "tool_calls": tool_calls}
        )

        for tc in tool_calls:
            fn_name = tc["function"]["name"]
            try:
                fn_args = json.loads(tc["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                fn_args = {}

            label = _tool_label(fn_name, fn_args)
            yield {"event": "tool_start", "data": {"name": fn_name, "label": label}}

            try:
                output, summary = await execute_tool(fn_name, fn_args, user_client, db, tz_name)
            except Exception as exc:
                logger.exception("Tool %s failed", fn_name)
                output = json.dumps({"error": str(exc)})
                summary = f"Failed: {exc}"

            event_record = {"name": fn_name, "label": label, "summary": summary}
            tool_events.append(event_record)
            yield {"event": "tool_done", "data": event_record}
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": output})

    # Safety fallback if MAX_TOOL_ROUNDS was exhausted
    fallback = "I ran out of tool steps before finishing. Try narrowing down the chat or question."
    yield {"event": "token", "data": {"text": fallback}}
    yield {"event": "done", "data": {"content": fallback, "tool_events": tool_events}}


async def run_agent_once(
    user_client,
    db: DatabaseProtocol,
    user_message: str,
    history: Optional[list[dict[str, Any]]] = None,
    user_timezone: Optional[str] = None,
    groq_client=None,
) -> tuple[str, list[dict[str, Any]]]:
    """Collect the full agent output (used by background schedules)."""
    final_content = ""
    tool_events: list[dict[str, Any]] = []
    async for event in run_agent_stream(
        user_client=user_client,
        db=db,
        user_message=user_message,
        history=history,
        user_timezone=user_timezone,
        groq_client=groq_client,
    ):
        if event["event"] == "done":
            final_content = event["data"]["content"]
            tool_events = event["data"]["tool_events"]
    return final_content, tool_events
