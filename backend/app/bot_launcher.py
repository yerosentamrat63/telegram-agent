"""Minimal Telegram Bot API surface: /start Mini App button + schedule DM pushes."""

import logging
from typing import Optional

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, MenuButtonWebApp, Update, WebAppInfo
from telegram.ext import Application, ApplicationBuilder, CommandHandler, ContextTypes

from app import config
from app.utils import send_chunks

logger = logging.getLogger(__name__)


def _mini_app_markup(thread_id: Optional[str] = None) -> Optional[InlineKeyboardMarkup]:
    url = config.MINI_APP_URL
    if not url.startswith("https://"):
        return None
    target = f"{url.rstrip('/')}/?thread={thread_id}" if thread_id else url
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("Open Summarizer", web_app=WebAppInfo(url=target))]]
    )


async def _start_command(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    message = update.message
    if message is None:
        return
    if user is None or user.id != config.YOUR_USER_ID:
        await message.reply_text("⛔ Unauthorized.")
        return

    markup = _mini_app_markup()
    if markup is not None:
        await message.reply_text(
            "👋 Tap below to open your Telegram Summarizer Mini App.\n"
            "Scheduled digests will also be pushed here automatically.",
            reply_markup=markup,
        )
    else:
        await message.reply_text(
            "👋 Bot is online! Set MINI_APP_URL (https://...) to launch the Mini App directly from here."
        )


def build_bot_app() -> Application:
    app = ApplicationBuilder().token(config.BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", _start_command))
    return app


async def configure_menu_button(bot) -> None:
    if config.MINI_APP_URL.startswith("https://"):
        try:
            await bot.set_chat_menu_button(
                chat_id=config.YOUR_USER_ID,
                menu_button=MenuButtonWebApp(text="Summarizer", web_app=WebAppInfo(url=config.MINI_APP_URL)),
            )
        except Exception as exc:
            logger.warning("Could not set Mini App menu button: %s", exc)


async def send_digest_dm(bot, schedule_name: str, body: str, thread_id: Optional[str] = None) -> None:
    """Push a scheduled digest to YOUR_USER_ID with an optional deep-link button."""
    if bot is None:
        return
    text = f"📅 {schedule_name}\n\n{body or '(empty digest)'}"
    await send_chunks(bot, config.YOUR_USER_ID, text, reply_markup=_mini_app_markup(thread_id))
