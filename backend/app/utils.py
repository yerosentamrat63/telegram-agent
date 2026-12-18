"""Shared helpers: count clamping, chunked Bot API delivery, action logging."""

import asyncio
import logging

logger = logging.getLogger(__name__)

DEFAULT_MESSAGE_COUNT = 50
MIN_MESSAGE_COUNT = 1
MAX_MESSAGE_COUNT = 500

CHUNK_SIZE = 4000
CHUNK_DELAY = 0.5


def clamp_count(value, default: int = DEFAULT_MESSAGE_COUNT) -> int:
    """Coerce any user/AI supplied count into a sane message limit."""
    try:
        count = int(value)
    except (TypeError, ValueError):
        return default
    return max(MIN_MESSAGE_COUNT, min(count, MAX_MESSAGE_COUNT))


def log_action(action: str, target: str = "-", status: str = "executed", detail: str = "") -> None:
    """Emit an audit line on stdout."""
    entry = f"action={action} target={target} status={status}"
    if detail:
        entry += f" detail={detail}"
    logger.info("%s", entry)


def split_text(text: str | None, limit: int = CHUNK_SIZE) -> list[str]:
    """Split text into <=limit pieces, preferring line then word boundaries."""
    text = text or ""
    if not text.strip():
        return []

    chunks: list[str] = []
    remaining = text
    while len(remaining) > limit:
        window = remaining[:limit]
        cut = window.rfind("\n")
        if cut < limit // 2:
            cut = window.rfind(" ")
        if cut < limit // 2:
            cut = limit
        chunks.append(remaining[:cut].rstrip())
        remaining = remaining[cut:].lstrip("\n")
    if remaining.strip():
        chunks.append(remaining)
    return chunks


async def send_chunks(bot, chat_id: int, text: str, reply_markup=None) -> None:
    """Send long text in Telegram-safe chunks, attaching markup to the final chunk."""
    chunks = split_text(text)
    for index, chunk in enumerate(chunks):
        is_last = index + 1 == len(chunks)
        try:
            await bot.send_message(
                chat_id=chat_id,
                text=chunk,
                reply_markup=reply_markup if is_last else None,
            )
        except Exception:
            logger.exception("Failed to send chunk %d of %d", index + 1, len(chunks))
            return
        if not is_last:
            await asyncio.sleep(CHUNK_DELAY)
