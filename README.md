# Yodla Voice Bot

Telegram bot for narrating voice explanations for `questions_new` rows in the Yodla
Postgres database. The narrator authenticates by sharing their phone number, reads each
question's Uzbek explanation out loud as a Telegram voice message, confirms the recording,
and the bot uploads the audio to Yodla's S3 bucket and writes the URL into
`questions_new.voiceUrl`.

## Prerequisites

- Python 3.11+
- A Telegram bot token (create via @BotFather)
- Network access to Yodla's Postgres (usually via SSH tunnel to the prod VPS)
- S3 credentials for the Yodla bucket (same keys as `backend/.env`)

## Setup

```bash
cd yodla-voice-bot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Fill in `.env`:

- `BOT_TOKEN` — from BotFather
- `DB_*` — from `/var/www/yodla-backend/.env` on the VPS
- `S3_*` — from the same file
- `ALLOWED_PHONES` — comma-separated list of phone numbers that may use the bot

If Postgres isn't directly reachable from your laptop, open an SSH tunnel in another
terminal and keep it running:

```bash
ssh -N -L 5432:localhost:5432 <yodla-vps>
```

## Run

```bash
source .venv/bin/activate
python main.py
```

## Usage

1. Open the bot in Telegram and send `/start`.
2. Tap **"📱 Telefon raqamni yuborish"** — Telegram shares your phone number.
3. If your phone is in `ALLOWED_PHONES`, the bot sends the first active question.
4. Each question arrives with its image (if any), Uzbek question text, and all three
   explanations (UZ / OZ / RU).
5. Record a voice message reading the Uzbek explanation. The bot replies with
   **✅ Saqlash** / **🔁 Qayta yozish**.
6. Tap ✅ to upload to S3 and persist the URL; the bot then sends the next question.
7. If a question already has a `voiceUrl`, the bot first sends that URL and offers
   **⏭ Keyingisi** (keep) / **♻️ Qayta yozish** (overwrite).

## Layout

- `main.py` — entry point (`run_polling`)
- `bot.py` — Telegram handlers (auth, question delivery, voice, callbacks)
- `config.py` — env loading, phone whitelist
- `db.py` — `get_next_question`, `update_voice_url`
- `storage.py` — `upload_voice` (Servercore S3, path-style addressing)
