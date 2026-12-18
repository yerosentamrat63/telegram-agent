"""Configuration loaded from environment variables and .env files."""

import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = BACKEND_DIR.parent

for env_path in (BACKEND_DIR / ".env", ROOT_DIR / ".env"):
    if env_path.exists():
        load_dotenv(env_path)


def _require(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(
            f"Missing required environment variable: {name}. "
            "Add it to your .env file (and to your host's config)."
        )
    return value


def _as_bool(value: Optional[str], default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


API_ID = int(_require("API_ID"))
API_HASH = _require("API_HASH")
GROQ_API_KEY = _require("GROQ_API_KEY")
PHONE_NUMBER = _require("PHONE_NUMBER")
BOT_TOKEN = _require("BOT_TOKEN")
YOUR_USER_ID = int(_require("YOUR_USER_ID"))

FLOOD_SLEEP_THRESHOLD = int(os.getenv("FLOOD_SLEEP_THRESHOLD", "60"))
TELETHON_SESSION: Optional[str] = os.getenv("TELETHON_SESSION") or None
SESSION_PATH = os.getenv("SESSION_PATH", str(ROOT_DIR / "user_session"))

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
DATABASE_URL: Optional[str] = os.getenv("DATABASE_URL", "").strip() or None
DB_PATH = os.getenv("DB_PATH", str(BACKEND_DIR / "data" / "app.db"))

ENV = os.getenv("ENV", "development").strip().lower()
DEV_AUTH_BYPASS = _as_bool(os.getenv("DEV_AUTH_BYPASS"), default=False) and ENV != "production"

MINI_APP_URL = os.getenv("MINI_APP_URL", "").strip()
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if origin.strip()
]
ALLOWED_ORIGIN_REGEX = os.getenv("ALLOWED_ORIGIN_REGEX", r"^https://.*\.vercel\.app$")
DEFAULT_TIMEZONE = os.getenv("DEFAULT_TIMEZONE", "UTC")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
