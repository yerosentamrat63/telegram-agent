import time

import pytest
from telethon.errors import FloodWaitError

from app import throttle


async def test_disabled_limiter_never_waits():
    limiter = throttle.RateLimiter(burst=1, refill_interval=0.0)
    assert limiter.enabled is False
    started = time.monotonic()
    for _ in range(100):
        await limiter.acquire()
    assert time.monotonic() - started < 0.05


async def test_burst_is_immediate_then_refills():
    limiter = throttle.RateLimiter(burst=2, refill_interval=0.05)

    started = time.monotonic()
    await limiter.acquire()
    await limiter.acquire()
    assert time.monotonic() - started < 0.02

    started = time.monotonic()
    await limiter.acquire()
    assert time.monotonic() - started >= 0.04


async def test_paced_pauses_on_flood_wait(monkeypatch):
    limiter = throttle.RateLimiter(burst=1, refill_interval=0.0)
    monkeypatch.setattr(throttle, "limiter", limiter)

    async def raises(*_args):
        raise FloodWaitError(request=None, capture=30)

    with pytest.raises(FloodWaitError):
        await throttle.paced(raises)

    assert limiter._paused_until - time.monotonic() > 25
