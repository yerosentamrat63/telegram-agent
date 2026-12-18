"""Pacing for user-client (Telethon) calls."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import AsyncIterator, Awaitable, Callable, TypeVar

from telethon.errors import FloodWaitError

logger = logging.getLogger(__name__)

T = TypeVar("T")

DEFAULT_BURST = 20
DEFAULT_REFILL_INTERVAL = 1.2


class RateLimiter:
    """Token bucket with a shared pause, safe to call from many coroutines."""

    def __init__(self, burst: int = DEFAULT_BURST, refill_interval: float = DEFAULT_REFILL_INTERVAL):
        self._burst = float(burst)
        self._refill_interval = float(refill_interval)
        self._tokens = float(burst)
        self._updated = time.monotonic()
        self._paused_until = 0.0
        self._lock = asyncio.Lock()

    @property
    def enabled(self) -> bool:
        """Pacing is off when the refill interval is zero (used by tests)."""
        return self._refill_interval > 0

    def pause(self, seconds: float) -> None:
        """Hold every caller for ``seconds`` (called after a flood wait)."""
        until = time.monotonic() + max(0.0, seconds)
        if until > self._paused_until:
            self._paused_until = until
            logger.warning("Flood wait: pausing Telegram calls for %.0fs", seconds)

    async def acquire(self) -> None:
        if not self.enabled:
            return

        async with self._lock:
            while True:
                now = time.monotonic()
                if now < self._paused_until:
                    await asyncio.sleep(self._paused_until - now)
                    self._updated = self._paused_until
                    continue

                self._tokens = min(
                    self._burst, self._tokens + (now - self._updated) / self._refill_interval
                )
                self._updated = now
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return

                await asyncio.sleep((1.0 - self._tokens) * self._refill_interval)


limiter = RateLimiter()


async def paced(call: Callable[..., Awaitable[T]], *args, **kwargs) -> T:
    """Await ``call(*args, **kwargs)`` behind the limiter."""
    await limiter.acquire()
    try:
        return await call(*args, **kwargs)
    except FloodWaitError as exc:
        limiter.pause(exc.seconds)
        raise


async def paced_iter(
    make_iterator: Callable[[], AsyncIterator[T]], batch: int = 100
) -> AsyncIterator[T]:
    """Iterate behind the limiter, paying one token per ``batch`` results."""
    await limiter.acquire()
    seen = 0
    try:
        async for item in make_iterator():
            yield item
            seen += 1
            if batch and seen % batch == 0:
                await limiter.acquire()
    except FloodWaitError as exc:
        limiter.pause(exc.seconds)
        raise
