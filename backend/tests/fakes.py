"""Test doubles for Telethon, Groq streaming/tool-calling, Telegram Bot, and initData."""

import hashlib
import hmac
import json
import time
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Optional
from urllib.parse import urlencode


def make_init_data(
    user_id: int = 42,
    bot_token: str = "123456:test-bot-token",
    auth_date: Optional[int] = None,
    first_name: str = "Yero",
) -> str:
    ts = str(int(auth_date if auth_date is not None else time.time()))
    user_json = json.dumps({"id": user_id, "first_name": first_name})
    fields = {"auth_date": ts, "query_id": "AAHdF6IQAAAAAN0XohDhrOrc", "user": user_json}
    check_string = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    sig = hmac.new(secret_key, check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    fields["hash"] = sig
    return urlencode(fields)


class FakeEntity:
    def __init__(
        self,
        entity_id: int = 1,
        title: Optional[str] = None,
        broadcast: bool = False,
        megagroup: bool = False,
        username: Optional[str] = None,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
    ):
        self.id = entity_id
        self.title = title
        self.broadcast = broadcast
        self.megagroup = megagroup
        self.username = username
        self.first_name = first_name
        self.last_name = last_name


class FakeMessage:
    def __init__(
        self,
        text: Optional[str] = "hello",
        sender_id: Optional[int] = 7,
        sender: Any = None,
        msg_id: int = 1,
        date: Optional[datetime] = None,
    ):
        self.id = msg_id
        self.text = text
        self.sender_id = sender_id
        self.sender = sender
        self.date = date or datetime(2026, 12, 18, 8, 0, tzinfo=timezone.utc)


class FakeDialog:
    def __init__(self, entity: FakeEntity, name: Optional[str] = None, unread_count: int = 0):
        self.entity = entity
        self.name = name if name is not None else getattr(entity, "title", None)
        self.unread_count = unread_count


class FakeUserClient:
    def __init__(
        self,
        dialogs=None,
        messages=None,
        messages_by_entity=None,
        get_entity_result=None,
        get_entity_error=None,
        senders=None,
        folders=None,
    ):
        self.dialogs = dialogs or []
        self.messages = messages or []
        self.messages_by_entity = messages_by_entity or {}
        self.get_entity_result = get_entity_result
        self.get_entity_error = get_entity_error
        self.senders = dict(senders or {})
        self.folders = folders or []
        self.entity_lookups = []
        self.iter_messages_limits = []
        self.dialog_scans = 0

    async def __call__(self, request):
        # Supports Telethon client(GetDialogFiltersRequest())
        return SimpleNamespace(filters=self.folders)

    async def get_entity(self, target):
        self.entity_lookups.append(target)
        if isinstance(target, int) and target in self.senders:
            return self.senders[target]
        if self.get_entity_error is not None:
            raise self.get_entity_error
        if isinstance(target, str):
            return self.get_entity_result
        raise ValueError(f"Cannot find entity {target!r}")

    async def iter_dialogs(self):
        self.dialog_scans += 1
        for dialog in self.dialogs:
            yield dialog

    async def iter_messages(self, entity, limit=None, **kwargs):
        self.iter_messages_limits.append(limit)
        messages = self.messages_by_entity.get(entity.id, self.messages)
        for message in messages[:limit]:
            yield message


def make_tool_call(call_id: str, name: str, args: dict):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=json.dumps(args)),
    )


class FakeGroq:
    """Supports queued responses (either text strings or tool_calls lists) and streaming."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        item = self._responses.pop(0)
        if callable(item):
            return item(kwargs)
        if isinstance(item, str):
            # Yield two streaming chunks to test token streaming
            mid = max(1, len(item) // 2)
            parts = [item[:mid], item[mid:]] if item else []
            return iter(
                [
                    SimpleNamespace(
                        choices=[SimpleNamespace(delta=SimpleNamespace(content=p, tool_calls=None))]
                    )
                    for p in parts
                    if p
                ]
            )
        # Tool calls response
        msg = SimpleNamespace(content="", tool_calls=item)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


class FakeBot:
    def __init__(self, fail_after=None):
        self.sent = []
        self.fail_after = fail_after

    async def send_message(self, chat_id, text, reply_markup=None):
        if self.fail_after is not None and len(self.sent) >= self.fail_after:
            raise RuntimeError("telegram error")
        self.sent.append((chat_id, text, reply_markup))
