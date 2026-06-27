import os
import asyncio
from http.server import HTTPServer, BaseHTTPRequestHandler
import threading
from config import API_ID, API_HASH, PHONE_NUMBER, BOT_TOKEN
from handlers import register_handlers, set_user_client
from telethon import TelegramClient
from telethon.sessions import StringSession
from telegram import BotCommand
from telegram.ext import ApplicationBuilder


class HealthHandler(BaseHTTPRequestHandler):
    """Minimal HTTP server so Render treats this as a web service (not worker)."""
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")
    def log_message(self, format, *args):
        pass  # silence HTTP log spam


def run_health_server():
    port = int(os.getenv("PORT", 8080))
    server = HTTPServer(("0.0.0.0", port), HealthHandler)
    server.serve_forever()


# Start health HTTP server in background thread (for Render web service keep-alive)
http_thread = threading.Thread(target=run_health_server, daemon=True)
http_thread.start()

# Use StringSession from env var (for hosting) or fall back to file-based session
session_str = os.getenv('TELETHON_SESSION')
if session_str:
    user_client = TelegramClient(StringSession(session_str), API_ID, API_HASH)
else:
    user_client = TelegramClient('user_session', API_ID, API_HASH)

async def main():
    # Start user client
    await user_client.start(phone=PHONE_NUMBER)
    print("✅ User client logged in!")

    # Pass user client to handlers
    set_user_client(user_client)

    # Start bot
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    register_handlers(app)

    # Register slash commands in Telegram menu
    await app.bot.set_my_commands([
        BotCommand("start", "Show welcome menu"),
        BotCommand("help", "Show all commands"),
        BotCommand("summarize", "Summarize a chat"),
        BotCommand("clean_joined", "Remove joined Telegram dialogs"),
    ])

    print("🤖 Agent bot is running! DM your bot on Telegram.")
    print("Press Ctrl+C to stop.\n")

    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())