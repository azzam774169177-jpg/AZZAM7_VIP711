"""Authorized Telegram command parser and relay for AZZAM7_VIP_711.

Only explicit BUY/SELL market commands with numeric SL and TP are accepted.
A queued request is not an execution confirmation.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import urllib.error
import urllib.request

from dotenv import load_dotenv
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

load_dotenv()
logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                    level=os.getenv("LOG_LEVEL", "INFO"))
log = logging.getLogger("azzam7.telegram")
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ALLOWED_CHAT_ID = os.getenv("TELEGRAM_ALLOWED_CHAT_ID", "").strip()
BRIDGE_API_URL = os.getenv("BRIDGE_API_URL", "http://127.0.0.1:8080").rstrip("/")
BRIDGE_API_TOKEN = os.getenv("BRIDGE_API_TOKEN", "").strip()
FIXED_LOT = float(os.getenv("FIXED_LOT", "0.01"))


def authorized(update: Update) -> bool:
    chat = update.effective_chat
    return bool(chat and ALLOWED_CHAT_ID and str(chat.id) == ALLOWED_CHAT_ID)


def parse_trade(text: str) -> dict:
    raw = text.strip()
    upper = raw.upper()
    if re.search(r"\b(BUY|شراء)\b", upper):
        action = "market_buy"
    elif re.search(r"\b(SELL|بيع)\b", upper):
        action = "market_sell"
    else:
        raise ValueError("اكتب شراء أو بيع صريحاً.")

    sl_match = re.search(r"(?:\bSL\b|استوب|وقف(?:\s*الخسارة)?)\s*[:=]?\s*([0-9]+(?:\.[0-9]+)?)", raw, re.I)
    tp_match = re.search(r"(?:\bTP\b|هدف(?:\s*[1-3])?)\s*[:=]?\s*([0-9]+(?:\.[0-9]+)?)", raw, re.I)
    if not sl_match or not tp_match:
        raise ValueError("يلزم تحديد الاستوب والهدف بالأرقام. مثال: BUY SL=4200 TP=4220")
    sl, tp = float(sl_match.group(1)), float(tp_match.group(1))
    if sl <= 0 or tp <= 0 or sl == tp:
        raise ValueError("قيم الاستوب والهدف غير صحيحة.")
    return {
        "action": action, "symbol": "XAUUSD",
        "sl": sl, "tp": tp, "volume": FIXED_LOT,
    }


def post_command(command: dict, chat_id: int) -> dict:
    command["telegram_chat_id"] = str(chat_id)
    body = json.dumps(command).encode("utf-8")
    request = urllib.request.Request(
        f"{BRIDGE_API_URL}/bridge/command", data=body,
        headers={"Authorization": f"Bearer {BRIDGE_API_TOKEN}",
                 "Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        await update.effective_message.reply_text("⛔ غير مصرح.")
        return
    await update.effective_message.reply_text(
        "AZZAM7_VIP_711 جاهز لاستقبال صيغة الاختبار.\n"
        "مثال: BUY SL=4200 TP=4220\n"
        "أو: بيع وقف=4220 هدف=4200\n"
        "اللوت مضبوط على 0.01. يجب أن يكون التداول مفعلاً يدوياً في إعدادات الجسر والـ EA."
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await start(update, context)


async def forward_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message, chat = update.effective_message, update.effective_chat
    if not message or not message.text or not chat:
        return
    if not authorized(update):
        await message.reply_text("⛔ غير مصرح لهذا الحساب باستخدام البوت.")
        return
    try:
        command = parse_trade(message.text)
        result = await asyncio.to_thread(post_command, command, chat.id)
        await message.reply_text(
            "📨 تم استلام طلب التداول في الجسر فقط.\n"
            f"🆔 {result.get('command_id', 'غير متاح')}\n"
            "بانتظار نتيجة MT5؛ هذا ليس تأكيد فتح صفقة."
        )
    except ValueError as exc:
        await message.reply_text(f"⚠️ {exc}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:250]
        await message.reply_text(f"❌ رفض الجسر الطلب (HTTP {exc.code}). {detail}")
    except Exception:
        log.exception("Telegram relay failed")
        await message.reply_text("❌ تعذر الاتصال بالجسر.")


def main() -> None:
    required = {"TELEGRAM_BOT_TOKEN": BOT_TOKEN,
                "TELEGRAM_ALLOWED_CHAT_ID": ALLOWED_CHAT_ID,
                "BRIDGE_API_TOKEN": BRIDGE_API_TOKEN}
    missing = [key for key, value in required.items() if not value]
    if missing:
        raise SystemExit("Missing environment variables: " + ", ".join(missing))
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, forward_text))
    log.info("Starting AZZAM7_VIP_711 Telegram bot.")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
