# Telegram Agent

A personal Telegram AI agent that summarizes group chats and channels, powered by Groq LLMs. Runs as a single-user bot connected to your own Telegram account via Telethon.

## Features

- **`/summarize [chat]`** — Summarize the last 50 messages from any chat or channel
- **`/summarize [chat] [count]`** — Control depth: 10 for detailed, 200 for concise overview
- **`/summarize unread [chat]`** — Summarize only unread messages
- **`/clean_joined`** — Remove joined-Telegram dialogs from your interface
- **Natural language** — Type in plain English; the intent parser figures out what you want

## Tech Stack

- **Telethon** — User-client Telegram API (reads chats, channels, groups)
- **python-telegram-bot** — Bot framework for command handling
- **Groq** — Llama 3.3 70B for summarization, Llama 3.1 8B for intent parsing
- **Render** — Free hosting (web service, spins down on inactivity)

## Setup

### Prerequisites

- Python 3.11+
- Telegram API credentials from [my.telegram.org](https://my.telegram.org)
- A Telegram bot token from [@BotFather](https://t.me/botfather)
- A Groq API key from [console.groq.com](https://console.groq.com)

### Installation

```bash
git clone https://github.com/yerosentamrat63/telegram-agent.git
cd telegram-agent
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
```

### Configuration

Create a `.env` file:

```env
API_ID=your_api_id
API_HASH=your_api_hash
GROQ_API_KEY=your_groq_key
PHONE_NUMBER=+1234567890
BOT_TOKEN=your_bot_token
YOUR_USER_ID=your_telegram_user_id
```

### Running Locally

```bash
python agent.py
```

On first run, you'll be prompted for a Telegram OTP code sent to your phone.

## Deployment (Render)

The project includes `render.yaml` for easy deployment as a Render web service (free tier).

1. Push to a GitHub repository
2. In Render dashboard, create a **Web Service** and connect your repo
3. Set the **Start Command** to `python agent.py`
4. Add all environment variables from `.env` plus a `TELETHON_SESSION`
5. Deploy

### Generating a Telethon Session String

Render has no terminal for OTP entry, so generate a session string locally first:

```python
import asyncio
from telethon import TelegramClient
from telethon.sessions import StringSession
from config import API_ID, API_HASH, PHONE_NUMBER

async def main():
    client = TelegramClient(StringSession(), API_ID, API_HASH)
    await client.start(phone=PHONE_NUMBER)
    print(client.session.save())
    await client.disconnect()

asyncio.run(main())
```

Paste the output as the `TELETHON_SESSION` environment variable in Render.

Render's free web service spins down after 15 minutes of inactivity. To wake it up, visit your service's URL in a browser. The bot will come online within seconds.
