import pytest
from httpx import ASGITransport, AsyncClient

from app.db import Database
from app.main import create_app
from tests.fakes import FakeBot, FakeDialog, FakeEntity, FakeGroq, FakeMessage, FakeUserClient, make_init_data


@pytest.fixture
def test_app(tmp_path):
    app = create_app(use_lifespan=False)
    db = Database(tmp_path / "test.db")
    app.state.db = db
    app.state.user_client = FakeUserClient(
        dialogs=[FakeDialog(FakeEntity(1, title="Tech News", broadcast=True), unread_count=3)],
        get_entity_result=FakeEntity(1, title="Tech News", broadcast=True),
        messages=[FakeMessage("AI release today", sender_id=None)],
    )
    app.state.bot = FakeBot()
    app.state.groq_client = FakeGroq(["Tech News: AI release today."])
    yield app
    db.close()


def _headers(user_id: int = 42):
    return {"X-Telegram-Init-Data": make_init_data(user_id=user_id)}


async def test_health_is_open_and_api_requires_auth(test_app):
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.get("/health")).status_code == 200
        assert (await client.get("/api/me")).status_code == 401
        assert (await client.get("/api/me", headers=_headers(user_id=99))).status_code == 403
        ok = await client.get("/api/me", headers=_headers(user_id=42))
        assert ok.status_code == 200
        assert ok.json()["connected"] is True


async def test_watchlist_and_schedule_routes(test_app):
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/watchlist",
            headers=_headers(),
            json={"chat_id": 1, "chat_title": "Tech News", "chat_type": "channel"},
        )
        assert res.status_code == 200
        assert len(res.json()["watchlist"]) == 1

        created = await client.post(
            "/api/schedules",
            headers=_headers(),
            json={"name": "Daily", "time_hhmm": "09:00", "prompt": "What did I miss?"},
        )
        assert created.status_code == 200
        sid = created.json()["schedule"]["id"]

        ran = await client.post(f"/api/schedules/{sid}/run", headers=_headers())
        assert ran.status_code == 200
        assert "Tech News" in ran.json()["content"]

        threads = await client.get("/api/threads", headers=_headers())
        assert len(threads.json()["threads"]) == 1


async def test_chat_sse_stream_persists_thread(test_app):
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/chat",
            headers=_headers(),
            json={"message": "Summarize Tech News"},
        )
        assert resp.status_code == 200
        body = resp.text
        assert "event: thread" in body
        assert "event: token" in body
        assert "event: done" in body
        assert "Tech News: AI release today." in body

        threads = (await client.get("/api/threads", headers=_headers())).json()["threads"]
        assert len(threads) == 1
        assert threads[0]["message_count"] == 2
