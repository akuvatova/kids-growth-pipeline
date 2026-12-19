import os
import json
import logging
from datetime import datetime
from openai import OpenAI
import psycopg2
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters

# Setup enterprise-grade logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', 
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Load variables securely from Render Environment configuration
DATABASE_URL = os.environ.get("DATABASE_URL")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")

def log_child_parameter(child_name: str, metric_type: str, value: float, unit: str) -> str:
    """Inserts processed, structured metric logs directly into the Supabase Postgres DB."""
    try:
        conn = psycopg2.connect(DATABASE_URL)
        cursor = conn.cursor()
        
        query = """
            INSERT INTO growth_logs (child_name, metric_type, numerical_value, measurement_unit)
            VALUES (%s, %s, %s, %s);
        """
        cursor.execute(query, (child_name.strip().capitalize(), metric_type, value, unit))
        conn.commit()
        
        cursor.close()
        conn.close()
        return f"Successfully piped {metric_type} ({value} {unit}) for {child_name} into Supabase Postgres."
    except Exception as e:
        logger.error(f"Database write operation failed: {e}")
        return "Error committing metric record to the data warehouse."

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_text = update.message.text
    client = OpenAI(api_key=OPENAI_API_KEY)
    
    # LLM Intelligent Tool Ingestion Schema
    tools = [{
        "type": "function",
        "function": {
            "name": "log_child_parameter",
            "description": "Parses unstructured pediatric growth parameters into clean schema structures.",
            "parameters": {
                "type": "object",
                "properties": {
                    "child_name": {"type": "string", "description": "The target child name."},
                    "metric_type": {"type": "string", "enum": ["height", "weight"]},
                    "value": {"type": "number", "description": "The exact quantitative measurement."},
                    "unit": {"type": "string", "enum": ["cm", "in", "kg", "lbs"]}
                },
                "required": ["child_name", "metric_type", "value", "unit"]
            }
        }
    }]

    # Compute execution layer processing unstructured data into JSON
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "You are a professional Data Pipeline Parsing Agent. Map entities out of user text into structural parameters. Do not guess units; prompt for clarification if missing."},
            {"role": "user", "content": user_text}
        ],
        tools=tools,
        tool_choice="auto"
    )

    response_message = response.choices[0].message

    if response_message.tool_calls:
        for tool_call in response_message.tool_calls:
            if tool_call.function.name == "log_child_parameter":
                args = json.loads(tool_call.function.arguments)
                result = log_child_parameter(
                    child_name=args.get("child_name"),
                    metric_type=args.get("metric_type"),
                    value=args.get("value"),
                    unit=args.get("unit")
                )
                await update.message.reply_text(f"📊 Pipeline Status: {result}")
    else:
        await update.message.reply_text(f"🤖 {response_message.content}")

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("📶 Ingestion pipeline active. Input metrics natively (e.g., 'Maya is 18kg today').")

def main():
    if not all([DATABASE_URL, TELEGRAM_BOT_TOKEN, OPENAI_API_KEY]):
        logger.critical("Missing critical Environment Variables. Pipeline shutting down.")
        return

    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    logger.info("Polling Telegram gateway server...")
    app.run_polling()

if __name__ == '__main__':
    main()
