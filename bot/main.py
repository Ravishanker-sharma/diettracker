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
        msg_first_welcome = get_setting(session, "msg_first_welcome", "Welcome! What should I call you? (max {MAX_NAME_LENGTH} characters)")
        msg_welcome = get_setting(session, "msg_welcome", "Welcome back, {name}! Every evening I'll ask what you ate, any exercise, and other activities — just reply in one message and I'll log + summarize it for you.\n\nUse /today anytime to see today's summary.")

    if awaiting_name:
        await update.message.reply_text(
            msg_first_welcome.format(MAX_NAME_LENGTH=MAX_NAME_LENGTH)
        )
    else:
        await update.message.reply_text(
            msg_welcome.format(name=user.name)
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


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with SessionLocal() as session:
        msg_help = get_setting(session, "msg_help", "Available commands:\n/start - Register with the bot\n/today - Get today's summary\n/date YYYY-MM-DD - Get summary for a specific date\n/help - Show this message")
    await update.message.reply_text(msg_help)


async def date_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Please provide a date. Format: /date YYYY-MM-DD")
        return
        
    date_str = context.args[0]
    try:
        query_date = dt.datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        await update.message.reply_text("Invalid date format. Please use YYYY-MM-DD. Example: /date 2024-05-20")
        return

    with SessionLocal() as session:
        user = session.query(User).filter_by(telegram_id=update.effective_user.id).one_or_none()
        if not user:
            await update.message.reply_text("You're not registered yet — send /start first.")
            return
            
        entry = (
            session.query(Entry)
            .filter_by(user_id=user.id, entry_date=query_date)
            .one_or_none()
        )
        if not entry or not entry.user_message:
            await update.message.reply_text(f"No entry logged for {query_date}.")
        elif entry.ai_response:
            await update.message.reply_text(f"Summary for {query_date}:\n\n{entry.ai_response}")
        else:
            await update.message.reply_text(f"Got your entry for {query_date}, but it hasn't been processed yet.")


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

        if not user.is_active:
            msg = get_setting(session, "msg_inactive", "Your account is pending activation by an admin.")
            await update.message.reply_text(msg)
            return

        if user.awaiting_name:
            name = text.strip()[:MAX_NAME_LENGTH]
            user.name = name
            user.awaiting_name = False
            msg_welcome = get_setting(session, "msg_welcome", "Welcome back, {name}! Every evening I'll ask what you ate, any exercise, and other activities — just reply in one message and I'll log + summarize it for you.\n\nUse /today anytime to see today's summary.")
            session.commit()
            await update.message.reply_text(
                msg_welcome.format(name=name)
            )
            return

        date = today_ist()
        entry = session.query(Entry).filter_by(user_id=user.id, entry_date=date).one_or_none()
        if not entry:
            entry = Entry(user_id=user.id, entry_date=date, status="pending")
            session.add(entry)

        if entry.status in ("processed", "responded"):
            msg = get_setting(session, "msg_already_logged", "You've already submitted your log for today.")
            await update.message.reply_text(msg)
            return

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
            
            msg = get_setting(session, "msg_daily_prompt", "Evening! What did you eat today, any exercise, and other activities? Reply with one message covering all of it.")
            try:
                await context.bot.send_message(
                    chat_id=user.telegram_id,
                    text=msg,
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
            
            msg = get_setting(session, "msg_reminder", "Reminder: haven't heard from you today — what did you eat / any exercise or activities?")
            try:
                await context.bot.send_message(
                    chat_id=entry.user.telegram_id,
                    text=msg,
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
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("date", date_cmd))
    app.add_handler(CallbackQueryHandler(history_callback, pattern="^history$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    schedule_jobs(app)

    log.info("Bot starting (polling)...")
    app.run_polling()


if __name__ == "__main__":
    main()
