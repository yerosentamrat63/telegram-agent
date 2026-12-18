import time

import pytest
from fastapi import HTTPException

from app import auth, config
from tests.fakes import make_init_data


def test_verify_init_data_accepts_valid_owner():
    token = "123456:test-bot-token"
    raw = make_init_data(user_id=42, bot_token=token)
    user = auth.verify_init_data(raw, bot_token=token, owner_user_id=42)
    assert user["id"] == 42


def test_verify_init_data_rejects_tampered_signature():
    raw = make_init_data(user_id=42) + "tampered"
    with pytest.raises(HTTPException) as exc:
        auth.verify_init_data(raw, bot_token="123456:test-bot-token", owner_user_id=42)
    assert exc.value.status_code == 401


def test_verify_init_data_rejects_expired_payload():
    old_ts = int(time.time()) - 100_000
    raw = make_init_data(user_id=42, auth_date=old_ts)
    with pytest.raises(HTTPException) as exc:
        auth.verify_init_data(raw, bot_token="123456:test-bot-token", owner_user_id=42)
    assert exc.value.status_code == 401


def test_verify_init_data_rejects_other_telegram_user():
    raw = make_init_data(user_id=999)
    with pytest.raises(HTTPException) as exc:
        auth.verify_init_data(raw, bot_token="123456:test-bot-token", owner_user_id=42)
    assert exc.value.status_code == 403


async def test_require_owner_respects_dev_bypass(monkeypatch):
    monkeypatch.setattr(config, "DEV_AUTH_BYPASS", True)
    user = await auth.require_owner(x_telegram_init_data=None)
    assert user["id"] == 42


async def test_require_owner_blocks_missing_header_by_default(monkeypatch):
    monkeypatch.setattr(config, "DEV_AUTH_BYPASS", False)
    with pytest.raises(HTTPException) as exc:
        await auth.require_owner(x_telegram_init_data=None)
    assert exc.value.status_code == 401
