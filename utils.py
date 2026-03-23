import asyncio
from datetime import datetime

# ── Action logger ──────────────────────────────
def log_action(action, target="-", status="executed", detail=""):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = f"{timestamp} | {action} | {target} | {status}"
    if detail:
        entry += f" | {detail}"
    with open("actions.log", "a") as f:
        f.write(entry + "\n")
    print(f"📝 Logged: {entry}")

# ── Send long messages in chunks ───────────────
async def send_chunks(bot, chat_id, text):
    chunk_size = 4000
    chunks = [text[i:i+chunk_size] for i in range(0, len(text), chunk_size)]
    for chunk in chunks:
        await bot.send_message(chat_id=chat_id, text=chunk)
        await asyncio.sleep(0.5)

# ── Find entity by partial name ────────────────
async def find_entity(user_client, target):
    # First try direct username/phone lookup
    try:
        entity = await user_client.get_entity(target)
        if entity:
            return entity
    except:
        pass

    # Fallback — search through dialogs by partial name
    target_lower = target.lower().replace("@", "")
    async for dialog in user_client.iter_dialogs():
        if target_lower in dialog.name.lower():
            return dialog.entity

    return None