"""Test bootstrap: fake credentials and disabled rate-limit pacing."""

import os
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

os.environ["API_ID"] = "12345"
os.environ["API_HASH"] = "test-api-hash"
os.environ["GROQ_API_KEY"] = "test-groq-key"
os.environ["PHONE_NUMBER"] = "+10000000000"
os.environ["BOT_TOKEN"] = "123456:test-bot-token"
os.environ["YOUR_USER_ID"] = "42"
os.environ["ENV"] = "test"
os.environ["DEV_AUTH_BYPASS"] = "false"


@pytest.fixture(autouse=True)
def no_pacing(monkeypatch):
    from app import throttle

    monkeypatch.setattr(
        throttle, "limiter", throttle.RateLimiter(burst=10_000, refill_interval=0.0)
    )
