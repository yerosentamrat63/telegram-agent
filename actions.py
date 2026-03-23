from utils import find_entity, log_action
import google.generativeai as genai
from config import GEMINI_API_KEY

genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel('gemini-2.5-flash')

async def action_summarize(user_client, target, mode="last50"):
    entity = await find_entity(user_client, target)
    if not entity:
        return f"⚠️ Could not find chat: {target}"

    if mode == "unread":
        unread_count = 0
        async for dialog in user_client.iter_dialogs():
            if dialog.entity.id == entity.id:
                unread_count = dialog.unread_count
                break
        if unread_count == 0:
            return f"✅ No unread messages in {target}"
        messages = []
        async for msg in user_client.iter_messages(entity, limit=unread_count):
            if msg.text:
                messages.append(f"{msg.sender_id}: {msg.text}")
    else:
        messages = []
        async for msg in user_client.iter_messages(entity, limit=50):
            if msg.text:
                messages.append(f"{msg.sender_id}: {msg.text}")

    if not messages:
        return f"⚠️ No messages found in {target}"

    text = "\n".join(reversed(messages))
    prompt = f"""
    Summarize these Telegram messages clearly and concisely.
    
    Format the output EXACTLY like this:

    ━━━━━━━━━━━━━━━━━━━━
    🔥 IMPORTANT
    ━━━━━━━━━━━━━━━━━━━━
    • [point 1]
    • [point 2]

    ━━━━━━━━━━━━━━━━━━━━
    📢 ANNOUNCEMENTS
    ━━━━━━━━━━━━━━━━━━━━
    • [point 1]
    • [point 2]

    ━━━━━━━━━━━━━━━━━━━━
    💬 DISCUSSIONS
    ━━━━━━━━━━━━━━━━━━━━
    • [point 1]
    • [point 2]

    Rules:
    - Only include sections that have content
    - Each bullet point max 1 line, keep it short
    - Skip greetings, spam, and irrelevant chatter
    - If a section has nothing, skip it entirely

    Messages: {text}
    """
    response = model.generate_content(prompt)
    name = entity.title if hasattr(entity, 'title') else target
    log_action("summarize", target, "executed")
    return f"📱 {name}\n\n{response.text}"

async def action_send(user_client, target, message):
    entity = await find_entity(user_client, target)
    if not entity:
        try:
            entity = await user_client.get_entity(target)
        except:
            return f"⚠️ Could not find contact: {target}"
    await user_client.send_message(entity, message)
    log_action("send", target, "executed", f"message: {message[:50]}")
    return f"✅ Message sent to {target}!"

async def action_delete_messages(user_client, target, count=50):
    entity = await find_entity(user_client, target)
    if not entity:
        try:
            entity = await user_client.get_entity(target)
        except:
            return f"⚠️ Could not find chat: {target}"
    deleted = 0
    async for msg in user_client.iter_messages(entity, limit=count):
        if msg.text:
            await msg.delete()
            deleted += 1
    log_action("delete_messages", target, "confirmed", f"deleted {deleted} messages")
    return f"🗑️ Deleted {deleted} messages from {target}"

async def action_delete_chat(user_client, target):
    entity = await find_entity(user_client, target)
    if not entity:
        try:
            entity = await user_client.get_entity(target)
        except:
            return f"⚠️ Could not find chat: {target}"
    await user_client.delete_dialog(entity)
    log_action("delete_chat", target, "confirmed", "entire chat removed")
    return f"🗑️ Removed entire chat with {target} from your interface!"

async def action_clean_joined(user_client):
    cleaned = 0
    async for dialog in user_client.iter_dialogs():
        try:
            if dialog.is_user:
                # Check more messages not just the last one
                async for msg in user_client.iter_messages(dialog.entity, limit=5):
                    if msg.action is not None:
                        await user_client.delete_dialog(dialog.entity)
                        cleaned += 1
                        break
        except:
            pass
    log_action("clean_joined", "-", "confirmed", f"removed {cleaned} dialogs")
    return f"🧹 Removed {cleaned} joined Telegram dialogs!"

async def action_unread(user_client):
    results = []
    async for dialog in user_client.iter_dialogs():
        if dialog.unread_count > 0:
            results.append(f"📱 {dialog.name} — {dialog.unread_count} unread")
    log_action("unread", "-", "executed")
    if not results:
        return "🎉 No unread messages anywhere!"
    return "📬 Unread Chats:\n\n" + "\n".join(results)

def action_help():
    return (
        "🤖 Yero Agent — Commands\n\n"
        "/start — show welcome menu\n"
        "/help — show this menu\n"
        "/summarize [chat] — summarize last 50 messages\n"
        "/summarize unread [chat] — summarize unread only\n"
        "/send [message] to [contact] — send a message\n"
        "/delete [chat] 10 — delete last 10 messages\n"
        "/delete [chat] all — remove entire chat from interface\n"
        "/delete [chat] — choose what to delete\n"
        "/clean_joined — remove joined Telegram dialogs\n"
        "/unread — list all chats with unread messages\n\n"
        "💬 Or just type naturally — I understand plain English too!"
    )