from utils import find_entity, log_action
from groq import Groq
from config import GROQ_API_KEY

client = Groq(api_key=GROQ_API_KEY)

_SUMMARY_MODEL = "llama-3.3-70b-versatile"

async def action_summarize(user_client, target, mode="last50", limit=50):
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
        async for msg in user_client.iter_messages(entity, limit=limit):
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
    response = client.chat.completions.create(
        model=_SUMMARY_MODEL,
        messages=[{"role": "user", "content": prompt}]
    )
    name = entity.title if hasattr(entity, 'title') else target
    log_action("summarize", target, "executed")
    return f"📱 {name}\n\n{response.choices[0].message.content}"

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

def action_help():
    return (
        "🤖 Yero Agent — Commands\n\n"
        "/start — show welcome menu\n"
        "/help — show this menu\n"
        "/summarize [chat] — summarize last 50 messages\n"
        "/summarize [chat] [count] — summarize last N messages (e.g. 10 for detailed, 200 for overview)\n"
        "/summarize unread [chat] — summarize unread only\n"
        "/clean_joined — remove joined Telegram dialogs from interface\n\n"
        "💬 Or just type naturally — I understand plain English too!"
    )