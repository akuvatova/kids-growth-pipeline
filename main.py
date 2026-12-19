import os
import re
import asyncio
import logging

import psycopg2
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

# --- Logging ---------------------------------------------------------------
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)

# --- Configuration (set these as environment variables on Render) ----------
DATABASE_URL = os.environ.get("DATABASE_URL")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
# Comma-separated Telegram user IDs allowed to use the bot, e.g. "123456789"
ALLOWED_USER_IDS = {
    int(x) for x in os.environ.get("ALLOWED_USER_IDS", "").split(",") if x.strip()
}
# Secret string that Telegram sends with every webhook call (letters, digits, _ and - only)
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET")
# Public address of the service. Render sets RENDER_EXTERNAL_URL automatically.
BASE_URL = os.environ.get("WEBHOOK_BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL")
# Render tells the service which port to listen on
PORT = int(os.environ.get("PORT", "10000"))

# Which units make sense for which metric
VALID_UNITS = {
    "height": {"cm", "in"},
    "weight": {"kg", "lbs"},
}

# Matches: "<name> <height|weight> <number> <unit>"
LOG_PATTERN = re.compile(
    r"^(?P<name>.+?)\s+(?P<metric>height|weight)\s+"
    r"(?P<value>\d+(?:[.,]\d+)?)\s*(?P<unit>cm|in|kg|lbs)$",
    re.IGNORECASE,
)

USAGE = (
    "Usage: /log <name> <height|weight> <value> <unit>\n\n"
    "Examples:\n"
    "/log maya weight 18 kg\n"
    "/log maya height 105 cm\n\n"
    "Units: cm or in for height, kg or lbs for weight."
)


# --- Database --------------------------------------------------------------
def save_measurement(name: str, metric: str, value: float, unit: str) -> str:
    """Insert one measurement into Postgres (runs in a worker thread)."""
    conn = None
    try:
        conn = psycopg2.connect(DATABASE_URL)
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO growth_logs (child_name, metric_type, numerical_value, measurement_unit)
                VALUES (%s, %s, %s, %s);
                """,
                (name, metric, value, unit),
            )
        conn.commit()
        return f"✅ Saved {metric}: {value:g} {unit} for {name}."
    except Exception as e:
        logger.error("Database write failed: %s", e)
        if conn:
            conn.rollback()
        return "❌ Error saving the record to the database."
    finally:
        if conn:
            conn.close()


# --- Telegram handlers -----------------------------------------------------
def is_allowed(update: Update) -> bool:
    user = update.effective_user
    return user is not None and user.id in ALLOWED_USER_IDS


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update):
        return
    await update.message.reply_text(f"Bot is active.\n\n{USAGE}")


async def log_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update):
        logger.warning(
            "Blocked message from user id %s",
            update.effective_user.id if update.effective_user else None,
        )
        return

    text = " ".join(context.args).strip()
    match = LOG_PATTERN.match(text)
    if not match:
        await update.message.reply_text(f"I couldn't read that.\n\n{USAGE}")
        return

    name = match.group("name").strip().title()
    metric = match.group("metric").lower()
    unit = match.group("unit").lower()
    value = float(match.group("value").replace(",", "."))

    if unit not in VALID_UNITS[metric]:
        await update.message.reply_text(
            f"Unit '{unit}' doesn't match {metric}. "
            f"Use: {', '.join(sorted(VALID_UNITS[metric]))}."
        )
        return
    if value <= 0:
        await update.message.reply_text("The value must be greater than 0.")
        return

    # Run the blocking DB call in a thread so the bot stays responsive
    result = await asyncio.to_thread(save_measurement, name, metric, value, unit)
    await update.message.reply_text(result)


# --- Entry point -----------------------------------------------------------
def main():
    required = [DATABASE_URL, TELEGRAM_BOT_TOKEN, WEBHOOK_SECRET, BASE_URL]
    if not all(required) or not ALLOWED_USER_IDS:
        logger.critical(
            "Missing environment variables (DATABASE_URL, TELEGRAM_BOT_TOKEN, "
            "ALLOWED_USER_IDS, WEBHOOK_SECRET, and WEBHOOK_BASE_URL or "
            "RENDER_EXTERNAL_URL). Shutting down."
        )
        return

    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("log", log_command))

    base_url = BASE_URL.rstrip("/")
    logger.info("Starting webhook on port %s, public URL %s", PORT, base_url)
    app.run_webhook(
        listen="0.0.0.0",
        port=PORT,
        url_path="telegram",
        webhook_url=f"{base_url}/telegram",
        secret_token=WEBHOOK_SECRET,
    )


if __name__ == "__main__":
    main()
