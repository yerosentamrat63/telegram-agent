"""Strictly read-only Telethon layer.

Every read against the user account lives here behind ``throttle.paced`` /
``throttle.paced_iter``. Nothing in this module ever sends, edits, or deletes
messages or dialogs.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from telethon import functions
from telethon.errors import FloodWaitError

from app.throttle import paced, paced_iter
from app.utils import clamp_count

logger = logging.getLogger(__name__)

MAX_SENDER_LOOKUPS = 40
DIALOG_BATCH = 100


@dataclass(frozen=True)
class Chat:
    """A dialog we can read from; ``entity`` caches the Telethon object."""

    id: int
    name: str
    chat_type: str  # "channel" | "group" | "dm"
    unread: Optional[int] = None
    username: Optional[str] = None
    entity: Any = None


@dataclass(frozen=True)
class Folder:
    """A Telegram chat folder (dialog filter)."""

    id: int
    title: str
    include_peer_ids: list[int]


@dataclass(frozen=True)
class Message:
    id: int
    sender: str
    text: str
    date_iso: str


def display_name(entity: Any, fallback: str = "-") -> str:
    """Best-effort human name for a user/channel/group entity."""
    title = getattr(entity, "title", None)
    if title:
        return str(title)

    first = getattr(entity, "first_name", None) or ""
    last = getattr(entity, "last_name", None) or ""
    full = f"{first} {last}".strip()
    if full:
        return full

    username = getattr(entity, "username", None)
    if username:
        return f"@{username}"

    return fallback


def classify_entity(entity: Any) -> str:
    """Classify a Telethon entity into channel, group, or dm."""
    if getattr(entity, "broadcast", False):
        return "channel"
    if getattr(entity, "title", None) is not None or getattr(entity, "megagroup", False):
        return "group"
    return "dm"


def _entity_id(entity: Any) -> int:
    return int(getattr(entity, "id", 0) or 0)


def _peer_id(peer: Any) -> Optional[int]:
    for attr in ("channel_id", "chat_id", "user_id", "id"):
        val = getattr(peer, attr, None)
        if val is not None:
            return int(val)
    return None


def _chat_from_dialog(dialog: Any) -> Chat:
    entity = dialog.entity
    name = getattr(dialog, "name", None) or display_name(entity)
    unread = getattr(dialog, "unread_count", None)
    username = getattr(entity, "username", None)
    return Chat(
        id=_entity_id(entity),
        name=name,
        chat_type=classify_entity(entity),
        unread=int(unread) if unread is not None else None,
        username=username,
        entity=entity,
    )


async def list_dialogs(
    client,
    unread_only: bool = False,
    query: Optional[str] = None,
    chat_type: Optional[str] = None,
    limit: int = 100,
) -> list[Chat]:
    """List user dialogs across channels, groups, and DMs."""
    needle = query.strip().lower().lstrip("@") if query else ""
    results: list[Chat] = []
    scan_limit = max(1, min(int(limit), 300))

    async for dialog in paced_iter(lambda: client.iter_dialogs(), batch=DIALOG_BATCH):
        chat = _chat_from_dialog(dialog)
        if unread_only and (chat.unread or 0) <= 0:
            continue
        if chat_type and chat.chat_type != chat_type:
            continue
        if needle:
            haystack = f"{chat.name} {chat.username or ''}".lower()
            if needle not in haystack:
                continue
        results.append(chat)
        if len(results) >= scan_limit:
            break

    return results


async def list_folders(client) -> list[Folder]:
    """Fetch Telegram dialog folders (filters) configured on the account."""
    try:
        response = await paced(client, functions.messages.GetDialogFiltersRequest())
    except FloodWaitError:
        raise
    except Exception as exc:
        logger.debug("GetDialogFiltersRequest failed: %s", exc)
        return []

    raw_filters = getattr(response, "filters", response)
    if not isinstance(raw_filters, list):
        return []

    folders: list[Folder] = []
    for item in raw_filters:
        folder_id = getattr(item, "id", None)
        title_obj = getattr(item, "title", None)
        title = getattr(title_obj, "text", title_obj) if title_obj is not None else None
        if folder_id is None or not title:
            continue
        peers = getattr(item, "include_peers", None) or []
        peer_ids = [pid for p in peers if (pid := _peer_id(p)) is not None]
        folders.append(Folder(id=int(folder_id), title=str(title), include_peer_ids=peer_ids))
    return folders


async def resolve_chat(client, target: str | int) -> Optional[Chat]:
    """Find a chat by numeric id, @username, phone, or partial dialog name."""
    if isinstance(target, int) or (isinstance(target, str) and target.strip().lstrip("-").isdigit()):
        target_id = int(str(target).strip())
        async for dialog in paced_iter(lambda: client.iter_dialogs(), batch=DIALOG_BATCH):
            if _entity_id(dialog.entity) == abs(target_id) or _entity_id(dialog.entity) == target_id:
                return _chat_from_dialog(dialog)
        try:
            entity = await paced(client.get_entity, target_id)
            if entity is not None:
                return Chat(
                    id=_entity_id(entity),
                    name=display_name(entity, str(target_id)),
                    chat_type=classify_entity(entity),
                    username=getattr(entity, "username", None),
                    entity=entity,
                )
        except FloodWaitError:
            raise
        except Exception as exc:
            logger.debug("get_entity(%r) failed: %s", target_id, exc)
        return None

    if not isinstance(target, str) or not target.strip():
        return None

    cleaned = target.strip()
    try:
        entity = await paced(client.get_entity, cleaned)
    except FloodWaitError:
        raise
    except Exception as exc:
        logger.debug("get_entity(%r) failed: %s", cleaned, exc)
        entity = None

    if entity is not None:
        return Chat(
            id=_entity_id(entity),
            name=display_name(entity, cleaned),
            chat_type=classify_entity(entity),
            username=getattr(entity, "username", None),
            entity=entity,
        )

    needle = cleaned.lower().lstrip("@")
    async for dialog in paced_iter(lambda: client.iter_dialogs(), batch=DIALOG_BATCH):
        chat = _chat_from_dialog(dialog)
        if needle in chat.name.lower() or (chat.username and needle in chat.username.lower()):
            return chat

    return None


async def unread_for(client, chat: Chat) -> int:
    """Unread count for a chat, looking it up if not cached on ``Chat``."""
    if chat.unread is not None:
        return chat.unread

    async for dialog in paced_iter(lambda: client.iter_dialogs(), batch=DIALOG_BATCH):
        if _entity_id(dialog.entity) == chat.id:
            return int(getattr(dialog, "unread_count", 0) or 0)
    return 0


def _sender_from_message(message: Any) -> Optional[str]:
    sender = getattr(message, "sender", None)
    if sender is None:
        return None
    return display_name(sender, fallback="") or None


async def _lookup_sender(client, sender_id: int) -> Optional[str]:
    try:
        entity = await paced(client.get_entity, sender_id)
    except FloodWaitError:
        raise
    except Exception as exc:
        logger.debug("Could not resolve sender %s: %s", sender_id, exc)
        return None
    return display_name(entity, fallback="") or None


def _normalize_dt(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


async def fetch_messages(
    client,
    chat: Chat,
    count: int = 50,
    since: Optional[datetime] = None,
) -> list[Message]:
    """Fetch newest text messages (up to ``count`` and optional ``since``), oldest-first."""
    limit = clamp_count(count)
    since_utc = _normalize_dt(since)
    names: dict[int, str] = {}
    lookups = 0
    messages: list[Message] = []

    iterator = lambda: client.iter_messages(chat.entity, limit=limit)  # noqa: E731
    async for raw in paced_iter(iterator, batch=DIALOG_BATCH):
        msg_date = _normalize_dt(getattr(raw, "date", None))
        if since_utc is not None and msg_date is not None and msg_date < since_utc:
            break

        text = getattr(raw, "text", None)
        if not text:
            continue

        sender_id = getattr(raw, "sender_id", None)
        sender = _sender_from_message(raw)
        if sender is None and sender_id is not None:
            sender = names.get(sender_id)
            if sender is None:
                if lookups < MAX_SENDER_LOOKUPS:
                    lookups += 1
                    sender = await _lookup_sender(client, sender_id)
                names[sender_id] = sender or f"user {sender_id}"
                sender = names[sender_id]

        if sender is None and chat.chat_type == "channel":
            sender = chat.name

        messages.append(
            Message(
                id=int(getattr(raw, "id", 0) or 0),
                sender=sender or "unknown",
                text=str(text),
                date_iso=msg_date.isoformat() if msg_date else "",
            )
        )

    messages.reverse()
    return messages
