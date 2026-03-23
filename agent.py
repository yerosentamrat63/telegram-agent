import asyncio
from config import API_ID, API_HASH, PHONE_NUMBER, BOT_TOKEN
from handlers import register_handlers, set_user_client
from telethon import TelegramClient
from telegram import BotCommand
from telegram.ext import ApplicationBuilder

# Two separate clients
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
        BotCommand("unread", "List unread chats"),
        BotCommand("send", "Send a message"),
        BotCommand("delete", "Delete messages in a chat"),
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