import asyncio
import logging

from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from telegram.request import HTTPXRequest

import config
import db
import storage

log = logging.getLogger(__name__)

SKIPPED_PAGE_SIZE = 20
CAPTION_LIMIT = 1024


def _session(context: ContextTypes.DEFAULT_TYPE) -> dict:
    data = context.user_data
    data.setdefault("auth", False)
    data.setdefault("cursor", 0)
    data.setdefault("pending_file_id", None)
    data.setdefault("awaiting_search_id", False)
    return data


def _escape_md(text: str) -> str:
    if not text:
        return ""
    for ch in ("\\", "`", "*", "_", "[", "]"):
        text = text.replace(ch, f"\\{ch}")
    return text


def _render_text(q: dict) -> str:
    parts = [f"🆔 #{q['id']}", "", f"*❓ Savol:*\n{_escape_md(q['questionTextOz'])}"]
    if q.get("explanationOz"):
        parts += ["", f"*📝 Izoh:*\n{_escape_md(q['explanationOz'])}"]
    return "\n".join(parts)


def _nav_keyboard(qid: int, include_edit: bool) -> InlineKeyboardMarkup:
    rows = []
    if include_edit:
        rows.append([InlineKeyboardButton("✏️ Tahrirlash", callback_data=f"edit:{qid}")])
    rows.append([
        InlineKeyboardButton("⬅️ Oldingi", callback_data="nav:prev"),
        InlineKeyboardButton("➡️ Keyingi", callback_data="nav:next"),
    ])
    return InlineKeyboardMarkup(rows)


# ---------- Commands ----------

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    s = _session(context)
    s["awaiting_search_id"] = False
    if s["auth"]:
        if s["cursor"]:
            q = await asyncio.to_thread(db.get_question_by_id, s["cursor"])
            if q:
                await _render_question(update, context, q)
                return
        await _goto_next_from(update, context, after_id=0)
        return
    kb = ReplyKeyboardMarkup(
        [[KeyboardButton("📱 Telefon raqamni yuborish", request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
    await update.message.reply_text(
        "Botga xush kelibsiz! Ruxsatni tekshirish uchun telefon raqamingizni yuboring.",
        reply_markup=kb,
    )


async def cmd_search(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    s = _session(context)
    if not s["auth"]:
        await update.message.reply_text("Avval /start buyrug'ini yuboring.")
        return
    s["awaiting_search_id"] = True
    await update.message.reply_text("🔎 Savol ID raqamini yuboring:")


async def cmd_skipped(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    s = _session(context)
    if not s["auth"]:
        await update.message.reply_text("Avval /start buyrug'ini yuboring.")
        return
    await _render_skipped_page(update, context, page=0)


# ---------- Contact (auth) ----------

async def on_contact(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    contact = update.message.contact
    if contact is None:
        return
    if contact.user_id != update.effective_user.id:
        await update.message.reply_text("Iltimos, o'zingizning telefon raqamingizni yuboring.")
        return
    if not config.is_phone_allowed(contact.phone_number):
        await update.message.reply_text(
            "❌ Ushbu telefon raqam botdan foydalanishga ruxsat etilmagan.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return
    s = _session(context)
    s["auth"] = True
    s["cursor"] = 0
    s["pending_file_id"] = None
    s["awaiting_search_id"] = False
    await update.message.reply_text(
        "✅ Autentifikatsiya muvaffaqiyatli. Birinchi savolni yuboryapman...",
        reply_markup=ReplyKeyboardRemove(),
    )
    await _goto_next_from(update, context, after_id=0)


# ---------- Text (search id input) ----------

async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    s = _session(context)
    if not s["auth"]:
        return
    if not s.get("awaiting_search_id"):
        return
    s["awaiting_search_id"] = False
    raw = (update.message.text or "").strip()
    try:
        qid = int(raw)
    except ValueError:
        await update.message.reply_text("❌ Noto'g'ri ID. Raqam yuboring.")
        return
    q = await asyncio.to_thread(db.get_question_by_id, qid)
    if not q:
        await update.message.reply_text(f"Savol #{qid} topilmadi.")
        return
    s["cursor"] = qid
    s["pending_file_id"] = None
    await _render_question(update, context, q)


# ---------- Voice ----------

async def on_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    s = _session(context)
    if not s["auth"]:
        await update.message.reply_text("Avval /start buyrug'ini yuboring.")
        return
    if not s["cursor"]:
        await update.message.reply_text("Hozirda faol savol yo'q. /start yuboring.")
        return
    voice = update.message.voice or update.message.audio
    if voice is None:
        return
    s["pending_file_id"] = voice.file_id
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Saqlash", callback_data=f"accept:{s['cursor']}"),
        InlineKeyboardButton("🔁 Qayta yozish", callback_data=f"retry:{s['cursor']}"),
    ]])
    await update.effective_chat.send_voice(
        voice=voice.file_id,
        caption="Yangi yozuv. Tasdiqlaysizmi?",
        reply_markup=kb,
    )


# ---------- Callbacks ----------

async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    s = _session(context)
    q_cb = update.callback_query
    if q_cb is None:
        return
    if not s["auth"]:
        await q_cb.answer("Avval /start", show_alert=True)
        return

    data = q_cb.data or ""
    action, _, arg = data.partition(":")

    if action == "nav":
        await q_cb.answer()
        if arg == "prev":
            q = await asyncio.to_thread(db.get_prev_question, s["cursor"] or 0)
            if q is None:
                await q_cb.answer("Oldingi savol yo'q", show_alert=False)
                return
        elif arg == "next":
            q = await asyncio.to_thread(db.get_next_question, s["cursor"] or 0)
            if q is None:
                await q_cb.answer("Keyingi savol yo'q", show_alert=False)
                return
        else:
            return
        s["cursor"] = q["id"]
        s["pending_file_id"] = None
        await _render_question(update, context, q)
        return

    if action == "edit":
        await q_cb.answer()
        s["pending_file_id"] = None
        await q_cb.message.reply_text("🎤 Yangi ovozli izohni yuboring.")
        return

    if action == "retry":
        await q_cb.answer()
        s["pending_file_id"] = None
        await q_cb.message.reply_text("🎤 Qayta yozib yuboring.")
        return

    if action == "accept":
        await q_cb.answer()
        try:
            qid = int(arg)
        except ValueError:
            return
        file_id = s.get("pending_file_id")
        if not file_id:
            await q_cb.message.reply_text("Ovozli xabar topilmadi. Qayta yuboring.")
            return
        status = await q_cb.message.reply_text("⏳ Yuklanmoqda...")
        try:
            tg_file = await context.bot.get_file(file_id)
            data_bytes = bytes(await tg_file.download_as_bytearray())
            url = await asyncio.to_thread(storage.upload_voice, qid, data_bytes)
            await asyncio.to_thread(db.update_voice_url, qid, url)
        except Exception as e:
            log.exception("Failed to save voice for #%s", qid)
            await status.edit_text(f"❌ Xatolik: {e}")
            return
        s["pending_file_id"] = None
        await status.edit_text(f"✅ Saqlandi:\n{url}")
        await _goto_next_from(update, context, after_id=qid)
        return

    if action == "jump":
        await q_cb.answer()
        try:
            qid = int(arg)
        except ValueError:
            return
        q = await asyncio.to_thread(db.get_question_by_id, qid)
        if not q:
            await q_cb.message.reply_text(f"Savol #{qid} topilmadi.")
            return
        s["cursor"] = qid
        s["pending_file_id"] = None
        await _render_question(update, context, q)
        return

    if action == "skpage":
        await q_cb.answer()
        try:
            page = int(arg)
        except ValueError:
            return
        await _render_skipped_page(update, context, page=page)
        return


# ---------- Rendering ----------

async def _goto_next_from(update: Update, context: ContextTypes.DEFAULT_TYPE, after_id: int) -> None:
    q = await asyncio.to_thread(db.get_next_question, after_id)
    s = _session(context)
    if q is None:
        s["cursor"] = after_id
        await update.effective_chat.send_message("🎉 Keyingi savol yo'q — hammasi yakunlandi!")
        return
    s["cursor"] = q["id"]
    s["pending_file_id"] = None
    await _render_question(update, context, q)


async def _render_question(update: Update, context: ContextTypes.DEFAULT_TYPE, q: dict) -> None:
    chat = update.effective_chat
    text = _render_text(q)
    has_voice = bool(q.get("voiceUrl"))

    if q.get("imageUrl"):
        if len(text) <= CAPTION_LIMIT:
            try:
                await chat.send_photo(q["imageUrl"], caption=text, parse_mode=ParseMode.MARKDOWN)
                text = None  # already sent
            except Exception as e:
                log.warning("send_photo failed for #%s: %s", q["id"], e)
        else:
            try:
                await chat.send_photo(q["imageUrl"])
            except Exception as e:
                log.warning("send_photo failed for #%s: %s", q["id"], e)

    if text is not None:
        await chat.send_message(text, parse_mode=ParseMode.MARKDOWN)

    if has_voice:
        try:
            data = await asyncio.to_thread(storage.download_voice, q["id"])
            await chat.send_voice(voice=data, caption="🎙 Mavjud ovozli izoh")
        except Exception as e:
            log.warning("send_voice failed for #%s: %s", q["id"], e)
            await chat.send_message(
                f"🎙 Mavjud ovozli izoh (yuklab bo'lmadi): {q['voiceUrl']}",
                disable_web_page_preview=True,
            )

    prompt = (
        "✏️ Tahrirlash yoki navigatsiya qiling."
        if has_voice
        else "🎤 Ovozli xabar yuboring yoki navigatsiya qiling."
    )
    await chat.send_message(prompt, reply_markup=_nav_keyboard(q["id"], include_edit=has_voice))


async def _render_skipped_page(update: Update, context: ContextTypes.DEFAULT_TYPE, page: int) -> None:
    total = await asyncio.to_thread(db.count_skipped)
    if total == 0:
        await update.effective_chat.send_message("🎉 Barcha savollarga ovoz yozilgan!")
        return
    pages = (total + SKIPPED_PAGE_SIZE - 1) // SKIPPED_PAGE_SIZE
    page = max(0, min(page, pages - 1))
    offset = page * SKIPPED_PAGE_SIZE
    rows = await asyncio.to_thread(db.list_skipped, offset, SKIPPED_PAGE_SIZE)

    buttons = []
    for qid, q_text in rows:
        preview = (q_text or "").replace("\n", " ").strip()
        if len(preview) > 40:
            preview = preview[:40] + "…"
        buttons.append([InlineKeyboardButton(f"#{qid}  {preview}", callback_data=f"jump:{qid}")])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️", callback_data=f"skpage:{page - 1}"))
    nav.append(InlineKeyboardButton(f"{page + 1}/{pages}", callback_data=f"skpage:{page}"))
    if page < pages - 1:
        nav.append(InlineKeyboardButton("➡️", callback_data=f"skpage:{page + 1}"))
    buttons.append(nav)

    header = f"📭 Ovozsiz savollar: *{total}* ta"
    await update.effective_chat.send_message(
        header,
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=InlineKeyboardMarkup(buttons),
    )


# ---------- App wiring ----------

async def _post_init(app: Application) -> None:
    await app.bot.set_my_commands([
        BotCommand("start", "Botni boshlash"),
        BotCommand("skipped", "Ovozi yo'q savollar"),
        BotCommand("search", "ID bo'yicha qidirish"),
    ])


def build_app() -> Application:
    request = HTTPXRequest(connect_timeout=30, read_timeout=30, write_timeout=30, pool_timeout=5)
    updates_request = HTTPXRequest(connect_timeout=30, read_timeout=60, write_timeout=30, pool_timeout=5)
    app = (
        Application.builder()
        .token(config.BOT_TOKEN)
        .request(request)
        .get_updates_request(updates_request)
        .post_init(_post_init)
        .build()
    )
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("search", cmd_search))
    app.add_handler(CommandHandler("skipped", cmd_skipped))
    app.add_handler(MessageHandler(filters.CONTACT, on_contact))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, on_voice))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(CallbackQueryHandler(on_callback))
    return app
