import datetime as dt
import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, Update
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
MAIN_MENU = ReplyKeyboardMarkup(
    [
        ["✍️ Log Meal", "📊 Today's Summary"],
        ["⚙️ Profile Settings", "❓ Help"],
    ],
    resize_keyboard=True
)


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
            msg_welcome.format(name=user.name),
            reply_markup=MAIN_MENU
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
    keyboard = [
        [InlineKeyboardButton("📖 View Commands", callback_data="help_commands")],
        [InlineKeyboardButton("👤 My Profile", callback_data="help_profile")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("How can I help you today?", reply_markup=reply_markup)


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
async def update_metric_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE, metric_name: str, type_func):
    if not context.args:
        await update.message.reply_text(f"Please provide your {metric_name}. Example: /{metric_name} 25")
        return
    
    val_str = context.args[0]
    try:
        val = type_func(val_str)
    except ValueError:
        await update.message.reply_text(f"Invalid {metric_name}. Please provide a valid number.")
        return
        
    keyboard = [
        [
            InlineKeyboardButton("✅ Yes", callback_data=f"update_{metric_name}_{val}"),
            InlineKeyboardButton("❌ No", callback_data=f"update_{metric_name}_cancel")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(f"Are you sure you want to update your {metric_name} to {val}?", reply_markup=reply_markup)


async def age_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update_metric_cmd(update, context, "age", int)

async def weight_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update_metric_cmd(update, context, "weight", float)

async def height_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update_metric_cmd(update, context, "height", str)


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    
    if data == "history":
        await send_history(update.effective_user.id, query.message.reply_text)
        return
        
    if data.startswith("update_"):
        parts = data.split("_", 2)
        metric_name = parts[1]
        val_str = parts[2]
        if val_str == "cancel":
            await query.edit_message_text("Update cancelled.")
            return
        with SessionLocal() as session:
            user = session.query(User).filter_by(telegram_id=update.effective_user.id).one_or_none()
            if not user: return
            if metric_name == "age": user.age = int(val_str)
            elif metric_name == "weight": user.weight = float(val_str)
            elif metric_name == "height": user.height = val_str
            session.commit()
            await query.edit_message_text(f"Successfully updated your {metric_name} to {val_str}.")
        return

    if data.startswith("profile_set_"):
        metric = data.replace("profile_set_", "")
        with SessionLocal() as session:
            user = session.query(User).filter_by(telegram_id=update.effective_user.id).one_or_none()
            if user:
                user.awaiting_state = metric
                session.commit()
                await query.edit_message_text(f"Please type your new {metric}:")
        return
        
    if data == "daily_skip":
        with SessionLocal() as session:
            user = session.query(User).filter_by(telegram_id=update.effective_user.id).one_or_none()
            if user:
                entry = session.query(Entry).filter_by(user_id=user.id, entry_date=today_ist()).one_or_none()
                if entry:
                    entry.status = "skipped"
                    session.commit()
                    await query.edit_message_text("Okay, skipping your log for today!")
        return

    if data == "daily_fast":
        with SessionLocal() as session:
            user = session.query(User).filter_by(telegram_id=update.effective_user.id).one_or_none()
            if user:
                entry = session.query(Entry).filter_by(user_id=user.id, entry_date=today_ist()).one_or_none()
                if entry:
                    entry.user_message = "I fasted today."
                    entry.ai_response = "Great job sticking to your fast! Make sure to stay hydrated."
                    entry.status = "processed"
                    entry.processed_at = dt.datetime.now(dt.timezone.utc)
                    session.commit()
                    await query.edit_message_text("Great job sticking to your fast! Make sure to stay hydrated.")
        return
        
    if data == "help_commands":
        with SessionLocal() as session:
            msg = get_setting(session, "msg_help", "Available commands:\n/start - Register with the bot\n/today - Get today's summary\n/date YYYY-MM-DD - Get summary for a specific date\n/help - Show this message")
        await query.edit_message_text(msg)
        return
        
    if data == "help_profile":
        with SessionLocal() as session:
            user = session.query(User).filter_by(telegram_id=update.effective_user.id).one_or_none()
            if user:
                keyboard = [
                    [InlineKeyboardButton("Set Age", callback_data="profile_set_age")],
                    [InlineKeyboardButton("Set Weight", callback_data="profile_set_weight")],
                    [InlineKeyboardButton("Set Height", callback_data="profile_set_height")]
                ]
                await query.edit_message_text(
                    f"Current Profile:\nAge: {user.age or 'Not set'}\nWeight: {user.weight or 'Not set'}kg\nHeight: {user.height or 'Not set'}ft",
                    reply_markup=InlineKeyboardMarkup(keyboard)
                )
        return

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
            user.name = text.strip()[:MAX_NAME_LENGTH]
            user.awaiting_name = False
            user.awaiting_state = "onboard_age"
            session.commit()
            await update.message.reply_text(f"Great to meet you, {user.name}! To help the AI give you better advice, what is your age? (or type 'skip')")
            return

        if user.awaiting_state:
            state = user.awaiting_state
            
            if text.strip().lower() == "skip":
                if state == "onboard_age":
                    user.awaiting_state = "onboard_weight"
                    session.commit()
                    await update.message.reply_text("Got it! What is your weight in kg? (or type 'skip')")
                elif state == "onboard_weight":
                    user.awaiting_state = "onboard_height"
                    session.commit()
                    await update.message.reply_text("Finally, what is your height? (e.g., 5'10 or 175cm) (or type 'skip')")
                elif state == "onboard_height":
                    user.awaiting_state = None
                    session.commit()
                    msg_welcome = get_setting(session, "msg_welcome", "Welcome back, {name}! Every evening I'll ask what you ate, any exercise, and other activities — just reply in one message and I'll log + summarize it for you.\n\nUse /today anytime to see today's summary.")
                    await update.message.reply_text(
                        "All set! Here is your menu.\n\n" + msg_welcome.format(name=user.name),
                        reply_markup=MAIN_MENU
                    )
                return

            try:
                if state == "onboard_age" or state == "age": 
                    user.age = int(text.strip())
                    if state == "onboard_age":
                        user.awaiting_state = "onboard_weight"
                        session.commit()
                        await update.message.reply_text("Got it! What is your weight in kg? (or type 'skip')")
                        return
                elif state == "onboard_weight" or state == "weight": 
                    user.weight = float(text.strip())
                    if state == "onboard_weight":
                        user.awaiting_state = "onboard_height"
                        session.commit()
                        await update.message.reply_text("Finally, what is your height? (e.g., 5'10 or 175cm) (or type 'skip')")
                        return
                elif state == "onboard_height" or state == "height": 
                    user.height = text.strip()
                    if state == "onboard_height":
                        user.awaiting_state = None
                        session.commit()
                        msg_welcome = get_setting(session, "msg_welcome", "Welcome back, {name}! Every evening I'll ask what you ate, any exercise, and other activities — just reply in one message and I'll log + summarize it for you.\n\nUse /today anytime to see today's summary.")
                        await update.message.reply_text(
                            "All set! Here is your menu.\n\n" + msg_welcome.format(name=user.name),
                            reply_markup=MAIN_MENU
                        )
                        return
                        
                # For non-onboard states
                user.awaiting_state = None
                session.commit()
                metric_display = state.replace("onboard_", "")
                await update.message.reply_text(f"Successfully updated your {metric_display}.", reply_markup=MAIN_MENU)
            except ValueError:
                metric_display = state.replace("onboard_", "")
                await update.message.reply_text(f"Please enter a valid number for {metric_display}.")
            return

        if text == "✍️ Log Meal":
            await update.message.reply_text("Please type out what you ate today, any exercise, and other activities:", reply_markup=MAIN_MENU)
            return
        elif text == "📊 Today's Summary":
            await today_cmd(update, context)
            return
        elif text == "⚙️ Profile Settings":
            keyboard = [
                [InlineKeyboardButton("Set Age", callback_data="profile_set_age")],
                [InlineKeyboardButton("Set Weight", callback_data="profile_set_weight")],
                [InlineKeyboardButton("Set Height", callback_data="profile_set_height")]
            ]
            await update.message.reply_text(
                f"Current Profile:\nAge: {user.age or 'Not set'}\nWeight: {user.weight or 'Not set'}kg\nHeight: {user.height or 'Not set'}ft",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
            return
        elif text == "❓ Help":
            await help_cmd(update, context)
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

        ai_response = run_ai(session, text, user=user)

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
            keyboard = [
                [
                    InlineKeyboardButton("🧊 I Fasted Today", callback_data="daily_fast"),
                    InlineKeyboardButton("⏭️ Skip Today", callback_data="daily_skip")
                ]
            ]
            try:
                await context.bot.send_message(
                    chat_id=user.telegram_id,
                    text=msg,
                    reply_markup=InlineKeyboardMarkup(keyboard)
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
    app.add_handler(CommandHandler("age", age_cmd))
    app.add_handler(CommandHandler("weight", weight_cmd))
    app.add_handler(CommandHandler("height", height_cmd))
    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    schedule_jobs(app)

    log.info("Bot starting (polling)...")
    app.run_polling()


if __name__ == "__main__":
    main()
