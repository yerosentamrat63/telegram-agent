import json
from telegram import Update
from telegram.ext import CommandHandler, MessageHandler, filters, ContextTypes
from config import YOUR_USER_ID
from utils import send_chunks, log_action
from actions import (
    action_summarize, action_clean_joined, action_help
)
from groq import Groq
from config import GROQ_API_KEY

client = Groq(api_key=GROQ_API_KEY)
_INTENT_MODEL = "llama-3.1-8b-instant"

# ── Pending confirmations ──────────────────────
pending_confirmations = {}

# ── User client reference ──────────────────────
_user_client = None

def set_user_client(client):
    global _user_client
    _user_client = client

# ── Security check ─────────────────────────────
def is_authorized(update: Update):
    return update.effective_user.id == YOUR_USER_ID

# ── Intent parser ──────────────────────────────
async def parse_intent(user_message):
    prompt = f"""
    You are a Telegram assistant. Parse the user's message into a structured JSON command.
    
    Supported actions:
    - summarize: summarize a chat (needs "target" chat name, optional "mode": "unread" or "last50", optional "count" as integer for number of messages)
    - clean_joined: delete all "X joined Telegram" service messages
    - help: show available commands

    User message: "{user_message}"
    
    Respond ONLY with valid JSON, nothing else. Examples:
    {{"action": "summarize", "target": "Codenight", "mode": "last50", "count": 100}}
    {{"action": "summarize", "target": "Codenight", "mode": "last50"}}
    {{"action": "summarize", "target": "Codenight", "mode": "unread"}}
    {{"action": "clean_joined"}}
    {{"action": "help"}}
    """
    response = client.chat.completions.create(
        model=_INTENT_MODEL,
        messages=[{"role": "user", "content": prompt}]
    )
    raw = response.choices[0].message.content.strip()
    raw = raw.replace("```json", "").replace("```", "").strip()
    return json.loads(raw)

# ── Confirmation helper ────────────────────────
async def request_confirmation(bot, chat_id, user_id, action, target, warning, extra=None):
    pending_confirmations[user_id] = {
        "action": action,
        "target": target,
        "extra": extra or {}
    }
    await bot.send_message(
        chat_id=chat_id,
        text=f"⚠️ {warning}\n\nType yes to confirm or no to cancel."
    )

# ── Command handlers ───────────────────────────
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_authorized(update):
        await update.message.reply_text("⛔ Unauthorized.")
        return
    await update.message.reply_text(
        "👋 Hey Yerosen! Your agent is online.\n\n"
        "Here's what I can do:\n\n"
        "📋 /summarize [chat] — summarize last 50 messages\n"
        "📋 /summarize [chat] [count] — set how many messages (e.g. 10 for detailed, 200 for overview)\n"
        "🧹 /clean_joined — remove joined Telegram dialogs\n"
        "❓ /help — show this menu again\n\n"
        "💬 Or just type naturally — I understand plain English too!"
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_authorized(update):
        await update.message.reply_text("⛔ Unauthorized.")
        return
    await send_chunks(context.bot, update.effective_chat.id, action_help())

async def summarize_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_authorized(update):
        await update.message.reply_text("⛔ Unauthorized.")
        return
    args = context.args
    if not args:
        await update.message.reply_text(
            "⚠️ Usage: /summarize [chat] or /summarize [chat] [count]\n"
            "Examples:\n"
            "/summarize Codenight — last 50 messages (default)\n"
            "/summarize Codenight 200 — last 200 messages (concise overview)\n"
            "/summarize Codenight 10 — last 10 messages (detailed)\n"
            "/summarize unread Codenight — unread messages only"
        )
        return

    # Check for optional count as last argument
    count = 50
    if args[-1].isdigit():
        count = int(args[-1])
        args = args[:-1]
    else:
        count = 50

    if args and args[0].lower() == "unread" and len(args) > 1:
        target = " ".join(args[1:])
        mode = "unread"
    elif args:
        target = " ".join(args)
        mode = "last50"
    else:
        target = " ".join(args)
        mode = "last50"

    await update.message.reply_text(f"⏳ Summarizing last {count if mode == 'last50' else 'unread'} messages...")
    result = await action_summarize(_user_client, target, mode, limit=count)
    await send_chunks(context.bot, update.effective_chat.id, result)

async def clean_joined_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_authorized(update):
        await update.message.reply_text("⛔ Unauthorized.")
        return
    await request_confirmation(
        context.bot, update.effective_chat.id, update.effective_user.id,
        "clean_joined", "-",
        "You are about to remove all joined Telegram dialogs from your interface."
    )

# ── Natural language + confirmation handler ────
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_authorized(update):
        await update.message.reply_text("⛔ Unauthorized.")
        return

    user_id = update.effective_user.id
    user_message = update.message.text.strip()
    user_message_lower = user_message.lower()

    # ── Confirmation flow ──────────────────────
    if user_id in pending_confirmations:
        pending = pending_confirmations[user_id]

        if user_message_lower == "yes":
            del pending_confirmations[user_id]
            await update.message.reply_text("⏳ Executing...")
            if pending["action"] == "clean_joined":
                result = await action_clean_joined(_user_client)
            else:
                result = "❓ Unknown action."
            await send_chunks(context.bot, update.effective_chat.id, result)
        elif user_message_lower == "no":
            del pending_confirmations[user_id]
            log_action(pending["action"], pending["target"], "cancelled")
            await update.message.reply_text("❌ Action cancelled.")
        else:
            await update.message.reply_text("Please reply with yes or no.")
        return

    # ── Natural language ───────────────────────
    await update.message.reply_text("⏳ Processing...")
    try:
        intent = await parse_intent(user_message)
        action = intent.get("action")
        print(f"DEBUG intent: {intent}")

        if action == "summarize":
            count = intent.get("count", 50)
            result = await action_summarize(_user_client, intent.get("target"), intent.get("mode", "last50"), limit=count)
            await send_chunks(context.bot, update.effective_chat.id, result)

        elif action == "clean_joined":
            await request_confirmation(
                context.bot, update.effective_chat.id, user_id,
                "clean_joined", "-",
                "You are about to remove all joined Telegram dialogs from your interface."
            )

        elif action == "help":
            await send_chunks(context.bot, update.effective_chat.id, action_help())

        else:
            await update.message.reply_text(
                "❓ I didn't understand that. Type /help to see what I can do."
            )

    except json.JSONDecodeError:
        await update.message.reply_text("⚠️ AI returned an unexpected response. Try rephrasing.")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

# ── Register all handlers ──────────────────────
def register_handlers(app):
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("summarize", summarize_command))
    app.add_handler(CommandHandler("clean_joined", clean_joined_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))