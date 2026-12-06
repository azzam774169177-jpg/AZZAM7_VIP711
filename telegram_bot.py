"""Telegram front-end for AZZAM7_VIP_711.

This bot forwards authorized text commands to the relay API only.
A queued command is NOT a trade execution confirmation.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import urllib.error
import urllib.request

from dotenv import load_dotenv
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

load_dotenv()
logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=os.getenv("LOG_LEVEL", "INFO"),
)
log = logging.getLogger("azzam7.telegram")

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ALLOWED_CHAT_ID = os.getenv("TELEGRAM_ALLOWED_CHAT_ID", "").strip()
BRIDGE_API_URL = os.getenv("BRIDGE_API_URL", "http://127.0.0.1:8080").rstrip("/")
BRIDGE_API_TOKEN = os.getenv("BRIDGE_API_TOKEN", "").strip()


def authorized(update: Update) -> bool:
    chat = update.effective_chat
    return bool(chat and ALLOWED_CHAT_ID and str(chat.id) == ALLOWED_CHAT_ID)


def post_command(text: str, chat_id: int) -> dict:
    body = json.dumps({
        "action": "telegram_text",
        "symbol": "XAUUSD",
        "payload": {"text": text, "telegram_chat_id": str(chat_id)},
    }).encode("utf-8")
    request = urllib.request.Request(
        f"{BRIDGE_API_URL}/bridge/command",
        data=body,
        headers={
            "Authorization": f"Bearer {BRIDGE_API_TOKEN}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        await update.effective_message.reply_text("⛔ غير مصرح لهذا الحساب باستخدام البوت.")
        return
    await update.effective_message.reply_text(
        "مرحباً بك في AZZAM7_VIP_711.\n"
        "أرسل الأمر النصي ليتم تمريره إلى الجسر.\n"
        "تنبيه: التمرير إلى الجسر لا يعني تنفيذ صفقة؛ التداول الحقيقي غير مفعّل."
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        await update.effective_message.reply_text("⛔ غير مصرح.")
        return
    await update.effective_message.reply_text(
        "أرسل أمر التداول كنص في هذه المحادثة.\n"
        "هذه النسخة تمرّر الأوامر للاختبار فقط ولا تنفذ صفقات على MT5."
    )


async def forward_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    chat = update.effective_chat
    if not message or not message.text or not chat:
        return
    if not authorized(update):
        await message.reply_text("⛔ غير مصرح لهذا الحساب باستخدام البوت.")
        return
    try:
        result = await asyncio.to_thread(post_command, message.text.strip(), chat.id)
        await message.reply_text(
            "📨 تم استلام الأمر في الجسر وإضافته إلى قائمة الانتظار.\n"
            f"🆔 {result.get('command_id', 'غير متاح')}\n"
            "⚠️ هذا تأكيد استلام فقط، وليس تأكيد تنفيذ صفقة على MT5."
        )
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        log.warning("Bridge rejected request: HTTP %s", exc.code)
        await message.reply_text(f"❌ تعذر تمرير الأمر إلى الجسر (HTTP {exc.code}).\n{detail}")
    except Exception:
        log.exception("Failed to forward Telegram message")
        await message.reply_text("❌ تعذر الاتصال بالجسر المحلي. تحقق من تشغيل bridge_api.py.")


def main() -> None:
    missing = [
        name for name, value in (
            ("TELEGRAM_BOT_TOKEN", BOT_TOKEN),
            ("TELEGRAM_ALLOWED_CHAT_ID", ALLOWED_CHAT_ID),
            ("BRIDGE_API_TOKEN", BRIDGE_API_TOKEN),
        ) if not value
    ]
    if missing:
        raise SystemExit("Missing required environment variables: " + ", ".join(missing))
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, forward_text))
    log.info("Starting %s Telegram polling; relay-only mode", "AZZAM7_VIP_711")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
