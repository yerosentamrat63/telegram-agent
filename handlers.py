import json
from telegram import Update
from telegram.ext import CommandHandler, MessageHandler, filters, ContextTypes
from config import YOUR_USER_ID
from utils import send_chunks, log_action
from actions import (
    action_summarize, action_send, action_delete_messages,
    action_delete_chat, action_clean_joined, action_unread, action_help
)
import google.generativeai as genai
from config import GEMINI_API_KEY

genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel('gemini-2.5-flash')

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

# ── Gemini intent parser ───────────────────────
async def parse_intent(user_message):
    prompt = f"""
    You are a Telegram assistant. Parse the user's message into a structured JSON command.
    
    Supported actions:
    - summarize: summarize a chat (needs "target" chat name, optional "mode": "unread" or "last50")
    - send: send a message (needs "target" contact/chat name and "message" text)
    - delete_messages: delete messages in a chat (needs "target" chat name, optional "count" as integer)
    - delete_chat: remove entire chat from interface (needs "target" chat name)
    - clean_joined: delete all "X joined Telegram" service messages
    - unread: get unread summary of all chats
    - help: show available commands

    User message: "{user_message}"
    
    Respond ONLY with valid JSON, nothing else. Examples:
    {{"action": "summarize", "target": "Codenight", "mode": "last50"}}
    {{"action": "send", "target": "@john", "message": "I'll be late"}}
    {{"action": "delete_messages", "target": "@john", "count": 1}}
    {{"action": "delete_chat", "target": "@john"}}
    {{"action": "clean_joined"}}
    {{"action": "unread"}}
    {{"action": "help"}}
    """
    response = model.generate_content(prompt)
    raw = response.text.strip()
    raw = raw.replace("```json", "").replace("```", "").strip()
    return json.loads(raw)

# ── Fix target — restore @ for usernames ───────
def fix_target(target: str) -> str:
    if not target:
        return target
    t = target.strip()
    if " " not in t and not t.startswith("@") and not t.lstrip("-").isdigit():
        return "@" + t
    return t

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

# ── Ask delete mode helper ─────────────────────
async def ask_delete_mode(bot, chat_id, user_id, target):
    pending_confirmations[user_id] = {
        "action": "delete_ask",
        "target": target,
        "extra": {}
    }
    await bot.send_message(
        chat_id=chat_id,
        text=f"🗑️ What do you want to do with {target}?\n\n"
             f"Reply with:\n"
             f"• A number (e.g. 10) — delete last X messages\n"
             f"• all — remove entire chat from interface\n"
             f"• no — cancel"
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
        "📬 /unread — list all chats with unread messages\n"
        "📨 /send [message] to [contact] — send a message\n"
        "🗑️ /delete [chat] [count/all] — delete messages or entire chat\n"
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
            "⚠️ Please provide a chat name.\n"
            "Example: /summarize Codenight"
        )
        return
    if args[0].lower() == "unread" and len(args) > 1:
        target = " ".join(args[1:])
        mode = "unread"
    else:
        target = " ".join(args)
        mode = "last50"
    await update.message.reply_text("⏳ Summarizing...")
    result = await action_summarize(_user_client, target, mode)
    await send_chunks(context.bot, update.effective_chat.id, result)

async def unread_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_authorized(update):
        await update.message.reply_text("⛔ Unauthorized.")
        return
    await update.message.reply_text("⏳ Checking unread chats...")
    result = await action_unread(_user_client)
    await send_chunks(context.bot, update.effective_chat.id, result)

async def send_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_authorized(update):
        await update.message.reply_text("⛔ Unauthorized.")
        return
    if not context.args:
        await update.message.reply_text(
            "⚠️ Usage: /send [message] to [contact]\n"
            "Example: /send I'll be late to @john"
        )
        return
    full_text = " ".join(context.args)
    await update.message.reply_text("⏳ Processing...")
    intent = await parse_intent(f"send {full_text}")
    target = fix_target(intent.get("target", ""))
    message = intent.get("message", "")
    print(f"DEBUG intent: {intent}")
    print(f"DEBUG fixed target: {target}")
    result = await action_send(_user_client, target, message)
    await send_chunks(context.bot, update.effective_chat.id, result)

async def delete_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_authorized(update):
        await update.message.reply_text("⛔ Unauthorized.")
        return
    if not context.args:
        await update.message.reply_text(
            "⚠️ Please provide a chat name.\n"
            "Examples:\n"
            "/delete Codenight 10 — delete last 10 messages\n"
            "/delete Codenight all — remove entire chat\n"
            "/delete Codenight — choose what to delete"
        )
        return

    args = context.args

    if args[-1].isdigit():
        count = int(args[-1])
        target = fix_target(" ".join(args[:-1]))
        await request_confirmation(
            context.bot, update.effective_chat.id, update.effective_user.id,
            "delete_messages", target,
            f"You are about to delete the last {count} messages from {target}.",
            extra={"count": count}
        )
    elif args[-1].lower() == "all":
        target = fix_target(" ".join(args[:-1]))
        await request_confirmation(
            context.bot, update.effective_chat.id, update.effective_user.id,
            "delete_chat", target,
            f"You are about to remove the entire chat with {target} from your interface."
        )
    else:
        target = fix_target(" ".join(args))
        await ask_delete_mode(context.bot, update.effective_chat.id, update.effective_user.id, target)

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

        # delete_ask — waiting for count, "all", or "no"
        if pending["action"] == "delete_ask":
            if user_message_lower == "no":
                del pending_confirmations[user_id]
                await update.message.reply_text("❌ Cancelled.")
            elif user_message_lower == "all":
                target = pending["target"]
                del pending_confirmations[user_id]
                await update.message.reply_text("⏳ Removing chat from interface...")
                result = await action_delete_chat(_user_client, target)
                await send_chunks(context.bot, update.effective_chat.id, result)
            elif user_message.isdigit():
                count = int(user_message)
                target = pending["target"]
                del pending_confirmations[user_id]
                await request_confirmation(
                    context.bot, update.effective_chat.id, user_id,
                    "delete_messages", target,
                    f"You are about to delete the last {count} messages from {target}.",
                    extra={"count": count}
                )
            else:
                await update.message.reply_text(
                    "Please reply with a number (e.g. 10), all, or no."
                )
            return

        # Normal yes/no confirmation
        if user_message_lower == "yes":
            del pending_confirmations[user_id]
            await update.message.reply_text("⏳ Executing...")
            if pending["action"] == "delete_messages":
                count = pending.get("extra", {}).get("count", 50)
                result = await action_delete_messages(_user_client, pending["target"], count)
            elif pending["action"] == "delete_chat":
                result = await action_delete_chat(_user_client, pending["target"])
            elif pending["action"] == "clean_joined":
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
            result = await action_summarize(_user_client, intent.get("target"), intent.get("mode", "last50"))
            await send_chunks(context.bot, update.effective_chat.id, result)

        elif action == "send":
            target = fix_target(intent.get("target", ""))
            result = await action_send(_user_client, target, intent.get("message"))
            await send_chunks(context.bot, update.effective_chat.id, result)

        elif action == "delete_messages":
            target = fix_target(intent.get("target", ""))
            count = intent.get("count")
            if count:
                # Count known — ask for confirmation directly
                await request_confirmation(
                    context.bot, update.effective_chat.id, user_id,
                    "delete_messages", target,
                    f"You are about to delete the last {count} messages from {target}.",
                    extra={"count": count}
                )
            else:
                # Count unknown — ask what they want
                await ask_delete_mode(context.bot, update.effective_chat.id, user_id, target)

        elif action == "delete_chat":
            target = fix_target(intent.get("target", ""))
            await request_confirmation(
                context.bot, update.effective_chat.id, user_id,
                "delete_chat", target,
                f"You are about to remove the entire chat with {target} from your interface."
            )

        elif action == "clean_joined":
            await request_confirmation(
                context.bot, update.effective_chat.id, user_id,
                "clean_joined", "-",
                "You are about to remove all joined Telegram dialogs from your interface."
            )

        elif action == "unread":
            result = await action_unread(_user_client)
            await send_chunks(context.bot, update.effective_chat.id, result)

        elif action == "help":
            await send_chunks(context.bot, update.effective_chat.id, action_help())

        else:
            await update.message.reply_text(
                "❓ I didn't understand that. Type /help to see what I can do."
            )

    except json.JSONDecodeError:
        await update.message.reply_text("⚠️ Gemini returned an unexpected response. Try rephrasing.")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

# ── Register all handlers ──────────────────────
def register_handlers(app):
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("summarize", summarize_command))
    app.add_handler(CommandHandler("unread", unread_command))
    app.add_handler(CommandHandler("send", send_command))
    app.add_handler(CommandHandler("delete", delete_command))
    app.add_handler(CommandHandler("clean_joined", clean_joined_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))