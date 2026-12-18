"""FastAPI entrypoint: Telethon user client, Bot API launcher, SQLite, scheduler."""

import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from telethon import TelegramClient
from telethon.sessions import StringSession

from app import config
from app.auth import require_owner
from app.bot_launcher import build_bot_app, configure_menu_button
from app.db import open_database
from app.routes import chat, chats, schedules, watchlist
from app.scheduler import SchedulerRunner

logging.basicConfig(
    level=config.LOG_LEVEL,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


def _create_user_client() -> TelegramClient:
    session = (
        StringSession(config.TELETHON_SESSION)
        if config.TELETHON_SESSION
        else config.SESSION_PATH
    )
    return TelegramClient(
        session,
        config.API_ID,
        config.API_HASH,
        flood_sleep_threshold=config.FLOOD_SLEEP_THRESHOLD,
    )


@asynccontextmanager
async def lifespan(app_instance: FastAPI):
    db = await open_database(config.DATABASE_URL, config.DB_PATH)
    app_instance.state.db = db
    logger.info("Database ready (%s)", "PostgreSQL" if config.DATABASE_URL else "SQLite")
    app_instance.state.user_client = None
    app_instance.state.bot = None

    user_client = _create_user_client()
    await user_client.start(phone=config.PHONE_NUMBER)
    app_instance.state.user_client = user_client
    logger.info("Telethon user client connected")

    bot_app = build_bot_app()
    await bot_app.initialize()
    await bot_app.start()
    if bot_app.updater is not None:
        await bot_app.updater.start_polling()
    await configure_menu_button(bot_app.bot)
    app_instance.state.bot = bot_app.bot
    logger.info("Telegram Bot launcher started")

    scheduler = SchedulerRunner(
        db=db,
        get_user_client=lambda: app_instance.state.user_client,
        get_bot=lambda: app_instance.state.bot,
    )
    scheduler.start()
    logger.info("Schedule runner started")

    try:
        yield
    finally:
        await scheduler.stop()
        if bot_app.updater is not None:
            await bot_app.updater.stop()
        await bot_app.stop()
        await bot_app.shutdown()
        await user_client.disconnect()
        await db.aclose()


def create_app(use_lifespan: bool = True) -> FastAPI:
    application = FastAPI(
        title="Telegram Summarizer Agent",
        lifespan=lifespan if use_lifespan else None,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=config.ALLOWED_ORIGINS,
        allow_origin_regex=config.ALLOWED_ORIGIN_REGEX or None,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/health")
    async def health():
        return {"status": "ok"}

    @application.get("/api/me")
    async def me(request: Request, user=Depends(require_owner)):
        return {
            "user": user,
            "connected": getattr(request.app.state, "user_client", None) is not None,
            "default_timezone": config.DEFAULT_TIMEZONE,
            "mini_app_url": config.MINI_APP_URL,
        }

    application.include_router(chat.router)
    application.include_router(chats.router)
    application.include_router(watchlist.router)
    application.include_router(schedules.router)
    return application


app = create_app()
