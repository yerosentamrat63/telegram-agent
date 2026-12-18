from datetime import datetime, timezone
from types import SimpleNamespace

from app import tg_source
from app.tg_source import Chat
from tests.fakes import FakeDialog, FakeEntity, FakeMessage, FakeUserClient


async def test_list_dialogs_filters_unread_type_and_query():
    ch = FakeDialog(FakeEntity(1, title="Tech News", broadcast=True), unread_count=5)
    grp = FakeDialog(FakeEntity(2, title="Codenight", megagroup=True), unread_count=0)
    dm = FakeDialog(FakeEntity(3, first_name="Aman", last_name="K"), unread_count=2)
    client = FakeUserClient(dialogs=[ch, grp, dm])

    unread = await tg_source.list_dialogs(client, unread_only=True)
    assert [c.name for c in unread] == ["Tech News", "Aman K"]
    assert [c.chat_type for c in unread] == ["channel", "dm"]

    groups = await tg_source.list_dialogs(client, chat_type="group")
    assert [c.name for c in groups] == ["Codenight"]

    matched = await tg_source.list_dialogs(client, query="tech")
    assert [c.id for c in matched] == [1]


async def test_list_folders_parses_dialog_filters():
    folders = [
        SimpleNamespace(
            id=2,
            title=SimpleNamespace(text="Work"),
            include_peers=[SimpleNamespace(channel_id=10), SimpleNamespace(user_id=20)],
        )
    ]
    client = FakeUserClient(folders=folders)
    parsed = await tg_source.list_folders(client)
    assert len(parsed) == 1
    assert parsed[0].title == "Work"
    assert parsed[0].include_peer_ids == [10, 20]


async def test_resolve_chat_handles_id_and_partial_name():
    entity = FakeEntity(entity_id=42, title="Codenight Crew", megagroup=True)
    client = FakeUserClient(dialogs=[FakeDialog(entity)])

    by_id = await tg_source.resolve_chat(client, "42")
    assert by_id is not None and by_id.name == "Codenight Crew"

    by_name = await tg_source.resolve_chat(client, "codenight")
    assert by_name is not None and by_name.id == 42


async def test_fetch_messages_respects_since_and_caps_senders(monkeypatch):
    monkeypatch.setattr(tg_source, "MAX_SENDER_LOOKUPS", 1)
    t_new = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)
    t_old = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)

    chat = Chat(id=1, name="Codenight", chat_type="group", entity=FakeEntity(1, title="Codenight"))
    client = FakeUserClient(
        messages=[
            FakeMessage("newest", sender_id=1, date=t_new, msg_id=3),
            FakeMessage("middle", sender_id=2, date=t_new, msg_id=2),
            FakeMessage("too old", sender_id=3, date=t_old, msg_id=1),
        ],
        senders={
            1: FakeEntity(1, first_name="Aman"),
            2: FakeEntity(2, first_name="Sara"),
        },
    )

    since = datetime(2026, 12, 18, 0, 0, tzinfo=timezone.utc)
    msgs = await tg_source.fetch_messages(client, chat, count=50, since=since)
    assert [m.text for m in msgs] == ["middle", "newest"]
    assert msgs[1].sender == "Aman"
    assert msgs[0].sender == "user 2"  # lookup cap reached after first sender
