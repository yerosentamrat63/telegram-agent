"""Telegram Mini App initData HMAC-SHA256 verification and owner gate."""

import hashlib
import hmac
import json
import logging
import time
from typing import Any, Optional
from urllib.parse import parse_qsl

from fastapi import Header, HTTPException

from app import config

logger = logging.getLogger(__name__)

MAX_INIT_DATA_AGE_SECONDS = 86_400
_warned_dev_bypass = False


def verify_init_data(
    init_data: str,
    bot_token: str,
    owner_user_id: int,
    max_age_seconds: int = MAX_INIT_DATA_AGE_SECONDS,
    now: Optional[float] = None,
) -> dict[str, Any]:
    """Validate Telegram WebApp initData signature, freshness, and owner ID."""
    if not init_data or not init_data.strip():
        raise HTTPException(status_code=401, detail="Missing Telegram initData")

    pairs = parse_qsl(init_data, keep_blank_values=True)
    data: dict[str, str] = {}
    received_hash = ""
    for key, value in pairs:
        if key == "hash":
            received_hash = value
        else:
            data[key] = value

    if not received_hash:
        raise HTTPException(status_code=401, detail="Missing initData hash")

    check_string = "\n".join(f"{key}={data[key]}" for key in sorted(data))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    expected_hash = hmac.new(
        secret_key, check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(expected_hash, received_hash):
        raise HTTPException(status_code=401, detail="Invalid initData signature")

    auth_date_raw = data.get("auth_date")
    try:
        auth_date = int(auth_date_raw or "")
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Invalid auth_date") from exc

    current_ts = int(now if now is not None else time.time())
    if current_ts - auth_date > max_age_seconds or auth_date - current_ts > 300:
        raise HTTPException(status_code=401, detail="Expired initData")

    user_raw = data.get("user")
    if not user_raw:
        raise HTTPException(status_code=401, detail="Missing user payload in initData")

    try:
        user = json.loads(user_raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=401, detail="Malformed user payload") from exc

    user_id = user.get("id") if isinstance(user, dict) else None
    if user_id != owner_user_id:
        raise HTTPException(status_code=403, detail="Unauthorized user")

    return user


async def require_owner(
    x_telegram_init_data: Optional[str] = Header(default=None, alias="X-Telegram-Init-Data"),
) -> dict[str, Any]:
    """FastAPI dependency gating every endpoint to YOUR_USER_ID."""
    global _warned_dev_bypass
    if not x_telegram_init_data and config.DEV_AUTH_BYPASS:
        if not _warned_dev_bypass:
            logger.warning("DEV_AUTH_BYPASS is active — accepting unauthenticated local requests.")
            _warned_dev_bypass = True
        return {"id": config.YOUR_USER_ID, "first_name": "LocalDev"}

    return verify_init_data(
        init_data=x_telegram_init_data or "",
        bot_token=config.BOT_TOKEN,
        owner_user_id=config.YOUR_USER_ID,
    )
