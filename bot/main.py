import datetime as dt
import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
import pytz

import config
from db import Entry, SessionLocal, User, apply_schema, get_setting

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bot")

IST = pytz.timezone(config.TIMEZONE)
MAX_NAME_LENGTH = 20

HISTORY_BUTTON = InlineKeyboardMarkup([[InlineKeyboardButton("📊 View today's summary", callback_data="history")]])


def today_ist() -> dt.date:
    return dt.datetime.now(IST).date()


# ---------- commands ----------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tg_user = update.effective_user
    with SessionLocal() as session:
        user = session.query(User).filter_by(telegram_id=tg_user.id).one_or_none()
        if not user:
            user = User(telegram_id=tg_user.id)
            session.add(user)
            session.commit()
        awaiting_name = user.awaiting_name

    if awaiting_name:
        await update.message.reply_text(
            f"Welcome! What should I call you? (max {MAX_NAME_LENGTH} characters)"
        )
    else:
        await update.message.reply_text(
            f"Welcome back, {user.name}! Every evening I'll ask what you ate, any exercise, "
            "and other activities — just reply in one message and I'll log + summarize it for you.\n\n"
            "Use /today anytime to see today's summary."
        )


async def today_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_history(update.effective_user.id, update.message.reply_text)


async def history_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await send_history(update.effective_user.id, query.message.reply_text)


async def send_history(telegram_id: int, reply_fn):
    with SessionLocal() as session:
        user = session.query(User).filter_by(telegram_id=telegram_id).one_or_none()
        if not user:
            await reply_fn("You're not registered yet — send /start first.")
            return
        entry = (
            session.query(Entry)
            .filter_by(user_id=user.id, entry_date=today_ist())
            .one_or_none()
        )
        if not entry or not entry.user_message:
            await reply_fn("No entry logged for today yet.")
        elif entry.ai_response:
            await reply_fn(f"Today's summary:\n\n{entry.ai_response}")
        else:
            await reply_fn("Got your entry, still processing — check back in a moment.")


# ---------- free-text intake ----------

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    from bot.ai import run_ai  # local import avoids import cycle at module load

    tg_user = update.effective_user
    text = update.message.text

    with SessionLocal() as session:
        user = session.query(User).filter_by(telegram_id=tg_user.id).one_or_none()
        if not user:
            await update.message.reply_text("Please send /start first to register.")
            return

        if user.awaiting_name:
            name = text.strip()[:MAX_NAME_LENGTH]
            user.name = name
            user.awaiting_name = False
            session.commit()
            await update.message.reply_text(
                f"Nice to meet you, {name}! Every evening I'll ask what you ate, any exercise, "
                "and other activities — just reply in one message and I'll log + summarize it for you.\n\n"
                "Use /today anytime to see today's summary."
            )
            return

        date = today_ist()
        entry = session.query(Entry).filter_by(user_id=user.id, entry_date=date).one_or_none()
        if not entry:
            entry = Entry(user_id=user.id, entry_date=date, status="pending")
            session.add(entry)

        entry.user_message = text
        entry.status = "responded"
        entry.responded_at = dt.datetime.now(dt.timezone.utc)
        session.commit()

        await update.message.reply_text("Got it — processing your summary...")

        ai_response = run_ai(session, text)

        entry.ai_response = ai_response
        entry.status = "processed"
        entry.processed_at = dt.datetime.now(dt.timezone.utc)
        session.commit()

    await update.message.reply_text(ai_response, reply_markup=HISTORY_BUTTON)


# ---------- scheduled jobs (multi-user) ----------

async def send_daily_prompt(context: ContextTypes.DEFAULT_TYPE):
    date = today_ist()
    with SessionLocal() as session:
        users = session.query(User).filter_by(is_active=True).all()
        for user in users:
            entry = session.query(Entry).filter_by(user_id=user.id, entry_date=date).one_or_none()
            if not entry:
                entry = Entry(user_id=user.id, entry_date=date, status="pending")
                session.add(entry)
            entry.prompt_sent_at = dt.datetime.now(dt.timezone.utc)
            session.commit()
            try:
                await context.bot.send_message(
                    chat_id=user.telegram_id,
                    text="Evening! What did you eat today, any exercise, and other activities? "
                    "Reply with one message covering all of it.",
                )
            except Exception:
                log.exception("Failed to message user %s", user.telegram_id)


async def send_reminders(context: ContextTypes.DEFAULT_TYPE):
    date = today_ist()
    with SessionLocal() as session:
        pending = (
            session.query(Entry)
            .filter_by(entry_date=date, status="pending")
            .join(User)
            .filter(User.is_active.is_(True))
            .all()
        )
        for entry in pending:
            entry.reminder_sent_at = dt.datetime.now(dt.timezone.utc)
            entry.status = "reminded"
            session.commit()
            try:
                await context.bot.send_message(
                    chat_id=entry.user.telegram_id,
                    text="Reminder: haven't heard from you today — what did you eat / any exercise or activities?",
                )
            except Exception:
                log.exception("Failed to remind user %s", entry.user.telegram_id)


def schedule_jobs(app: Application):
    with SessionLocal() as session:
        prompt_h = int(get_setting(session, "prompt_hour_ist", "21"))
        prompt_m = int(get_setting(session, "prompt_minute_ist", "0"))
        rem_h = int(get_setting(session, "reminder_hour_ist", "22"))
        rem_m = int(get_setting(session, "reminder_minute_ist", "0"))

    app.job_queue.run_daily(
        send_daily_prompt, time=dt.time(hour=prompt_h, minute=prompt_m, tzinfo=IST), name="daily_prompt"
    )
    app.job_queue.run_daily(
        send_reminders, time=dt.time(hour=rem_h, minute=rem_m, tzinfo=IST), name="daily_reminder"
    )


def main():
    apply_schema()

    app = Application.builder().token(config.TELEGRAM_BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("today", today_cmd))
    app.add_handler(CallbackQueryHandler(history_callback, pattern="^history$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    schedule_jobs(app)

    log.info("Bot starting (polling)...")
    app.run_polling()


if __name__ == "__main__":
    main()
