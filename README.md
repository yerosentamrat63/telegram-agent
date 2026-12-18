# Telegram Summarizer Mini App

A personal, strictly read-only AI Telegram Mini App for summarizing chats/channels, extracting targeted info (links, internships, announcements), and running scheduled digests at custom times.

## Architecture

- **`frontend/` (Vercel)** — Vite + React + Tailwind chat-first Telegram Mini App with live SSE tool-status pills and a slide-over drawer for **History**, **Schedules**, and **Watchlist**.
- **`backend/` (Always-on free VM/VPS or local)** — FastAPI + Telethon + Groq tool-calling agent + local SQLite + asyncio scheduler + Bot API DM push launcher.

```text
backend/app/
├── main.py          FastAPI lifespan (Telethon, Bot launcher, APScheduler-style runner)
├── auth.py          Telegram WebApp initData HMAC-SHA256 verification (YOUR_USER_ID only)
├── agent.py         Groq tool-calling loop, SSE stream, transcript character budgeter
├── tg_source.py     Strictly read-only Telethon layer (channels, groups, DMs, folders)
├── throttle.py      Token-bucket rate limiter + global FloodWaitError pause
├── db.py            Local SQLite store (threads, messages, watchlist, schedules)
├── scheduler.py     Timezone-aware digest runner -> SQLite thread + Bot DM push
├── bot_launcher.py  /start Mini App button + scheduled digest DM delivery
└── routes/          /api/chat (SSE), /api/threads, /api/chats, /api/watchlist, /api/schedules
```

## Setup

### 1. Environment Variables (`.env`)

Required:

```env
API_ID=your_api_id
API_HASH=your_api_hash
GROQ_API_KEY=your_groq_key
PHONE_NUMBER=+1234567890
BOT_TOKEN=your_bot_token
YOUR_USER_ID=your_telegram_user_id
```

Optional:

```env
TELETHON_SESSION=...            # StringSession for headless hosting
MINI_APP_URL=https://...        # Vercel Mini App URL for /start & menu button
ALLOWED_ORIGINS=https://...     # Comma-separated frontend origins
DEFAULT_TIMEZONE=Africa/Addis_Ababa
GROQ_MODEL=openai/gpt-oss-120b
DEV_AUTH_BYPASS=true            # Local browser testing only (ignored when ENV=production)
```

### 2. Run Backend Locally

```bash
cd backend
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8080
```

### 3. Run Frontend Locally

```bash
cd frontend
npm install
npm run dev
```

## Deployment

- **Frontend (`frontend/`)**: Import into Vercel (`Root Directory: frontend`), set `VITE_API_URL` to your backend HTTPS URL.
- **Backend (`backend/`)**: Run via `docker build -t tg-summarizer ./backend` (mounting `/data` for SQLite) on an always-on free VM (e.g. Oracle Cloud Always Free / GCP `e2-micro`), fronted by HTTPS (Cloudflare Tunnel or Caddy), and set `MINI_APP_URL` to your Vercel URL.

## Tests & Checks

```bash
cd backend
pytest -q
flake8 .
mypy app
```
