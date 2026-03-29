import sys
import logging
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from src.config import settings
from src.logger import get_logger
from src.agent import get_agent_response
from src.memory import get_all_tracked_tickets, update_ticket_timestamp, clear_history
from src.tools.servicenow import get_incident_update

logging.getLogger("httpx").setLevel(logging.WARNING)

logger = get_logger("bot")

async def poll_ticket_updates(context: ContextTypes.DEFAULT_TYPE):
    tickets = get_all_tracked_tickets()
    for ticket in tickets:
        num = ticket["ticket_number"]
        uid = ticket["user_id"]
        last_updated = ticket["last_updated"]
        
        update_data = get_incident_update(num)
        if update_data:
            sys_updated_on = update_data["sys_updated_on"]
            # If we already had a timestamp and it changed, send notification!
            if last_updated and sys_updated_on != last_updated:
                msg = f"🔔 **ServiceNow Update!**\nYour ticket `{num}` ({update_data['short_description']}) has been updated!\n_New State: {update_data['state']}_"
                try:
                    await context.bot.send_message(chat_id=uid, text=msg, parse_mode='Markdown')
                except Exception as e:
                    logger.warning("poll_send_failed", error=str(e), uid=uid)
            
            # Always update DB with the latest timestamp so we don't spam
            if sys_updated_on and sys_updated_on != last_updated:
                update_ticket_timestamp(num, sys_updated_on)

logger = get_logger("bot")

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    logger.info("start_command_received", user_id=user.id, username=user.username)
    await update.message.reply_html(
        rf"Hi {user.mention_html()}! I am your AI IT Service Management Assistant. I can help you create, manage, and resolve tickets in ServiceNow. How can I help you today?"
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("You can ask me to open a ticket, check the status of open tickets, or resolve a ticket. Send /clear to flush my memory so I forget about past tickets.")

async def clear_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    clear_history(user_id)
    await update.message.reply_text("🧹 Your conversation history has been cleared! I am ready to start fresh.")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    user_message = update.message.text
    
    logger.info("message_received", user_id=user_id, text_length=len(user_message))
    
    # Send a typing indicator while the AI thinks and hits the SNOW API
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action='typing')
    
    user_name = update.effective_user.full_name
    if update.effective_user.username:
        user_name += f" (@{update.effective_user.username})"
        
    reply_text = get_agent_response(user_id, user_message, user_name)
    
    try:
        await update.message.reply_text(reply_text, parse_mode='Markdown')
    except Exception as e:
        logger.warning("Markdown parsing failed, sending plain text", error=str(e))
        await update.message.reply_text(reply_text)

def main():
    if not settings.telegram_bot_token or settings.telegram_bot_token == "your_telegram_bot_token_here":
        logger.error("telegram_bot_token_missing - Please set it in .env")
        sys.exit(1)
        
    if not settings.groq_api_key or settings.groq_api_key == "your_groq_api_key_here":
        logger.error("groq_api_key_missing - Please set it in .env")
        sys.exit(1)

    if not settings.servicenow_instance:
        logger.warning("servicenow_instance_missing - Bot will run but SNOW tools will fail. Please set it in .env")

    logger.info("starting_telegram_bot")
    
    application = Application.builder().token(settings.telegram_bot_token).build()
    
    # Start the background polling task every 60 seconds
    application.job_queue.run_repeating(poll_ticket_updates, interval=60, first=10)

    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("clear", clear_command))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    # Run the bot until the user presses Ctrl-C
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
