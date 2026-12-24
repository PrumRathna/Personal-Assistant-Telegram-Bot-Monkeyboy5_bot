
from scheduler.reminder_scheduler import (
    start_scheduler,
    stop_scheduler,
    restore_pending_reminders,
    schedule_reminder,
    broadcast_message,
)
from telegram.ext import Application
import logging
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup

)
from telegram.error import TelegramError

from telegram.ext import (
    CommandHandler,
    CallbackQueryHandler,
    ConversationHandler,
    MessageHandler,
    ContextTypes,
    filters


)

from config import ADMIN_IDS, BOT_TOKEN
from database import init_db, get_database_info
from database.users import register_user

from database.reminders import (
    create_reminder,
    get_user_reminders
)
from database.tasks import (
    complete_task,
    create_task,
    get_user_tasks,
)
from natural_language import parse_reminder_text


# ==========================================
# CONFIGURATION
# ==========================================

TIMEZONE = ZoneInfo("Asia/Phnom_Penh")

WAITING_TITLE = 1
WAITING_DATETIME = 2
WAITING_NATURAL_REMINDER = 3
WAITING_TASK_NAME = 4
MAX_TELEGRAM_MESSAGE_LENGTH = 4096

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

logging.getLogger("httpx").setLevel(logging.WARNING)



async def post_init(application):
    start_scheduler(application.bot)
    await restore_pending_reminders()

    print(" Scheduler is running!")


async def post_shutdown(application):
    stop_scheduler()

    print(" Reminder scheduler stopped!")


# ==========================================
# MAIN MENU
# ==========================================

def get_main_menu():

    keyboard = [
        [
            InlineKeyboardButton(" Reminders", callback_data="reminders"),
            InlineKeyboardButton(" Tasks", callback_data="tasks")
        ],
        [
            InlineKeyboardButton(" Events", callback_data="events"),
            InlineKeyboardButton(" Habits", callback_data="habits")
        ],
        [
            InlineKeyboardButton(" My Notes", callback_data="notes")
        ]
    ]

    return InlineKeyboardMarkup(keyboard)


# ==========================================
# REMINDER MENU
# ==========================================

def get_reminder_menu():

    keyboard = [
        [
            InlineKeyboardButton(
                "✨ Smart Reminder",
                callback_data="reminder_smart"
            )
        ],
        [
            InlineKeyboardButton(
                " Add Reminder",
                callback_data="reminder_add"
            )
        ],
        [
            InlineKeyboardButton(
                " View Reminders",
                callback_data="reminder_list"
            )
        ],
        [
            InlineKeyboardButton(
                " Main Menu",
                callback_data="main_menu"
            )
        ]
    ]

    return InlineKeyboardMarkup(keyboard)


def get_tasks_menu(tasks):
    keyboard = [
        [
            InlineKeyboardButton(
                " Add Task",
                callback_data="task_add"
            ),
            InlineKeyboardButton(
                " Refresh",
                callback_data="tasks_list"
            )
        ]
    ]

    for task in tasks[:10]:
        if task["status"] != "completed":
            keyboard.append([
                InlineKeyboardButton(
                    f" Complete #{task['id']}",
                    callback_data=f"task_complete_{task['id']}"
                )
            ])

    keyboard.append([
        InlineKeyboardButton(" Main Menu", callback_data="main_menu")
    ])
    return InlineKeyboardMarkup(keyboard)


# ==========================================
# START COMMAND
# ==========================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    telegram_user = update.effective_user

    register_user(
        telegram_id=telegram_user.id,
        username=telegram_user.username,
        first_name=telegram_user.first_name
    )

    logging.info("User registered: %s", telegram_user.id)

    await update.message.reply_text(
        f"Welcome back, {telegram_user.full_name}! 👋\n\n"
        " I'm your Smart Personal Assistant.\n\n"
        "What would you like to manage today?",
        reply_markup=get_main_menu()
    )


# ==========================================
# MAIN MENU HANDLER
# ==========================================

async def menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):

    query = update.callback_query
    await query.answer()

    if query.data == "reminders":

        await query.message.reply_text(
            " REMINDER MANAGEMENT\n\n"
            "What would you like to do?",
            reply_markup=get_reminder_menu()
        )

    elif query.data == "reminder_list":

        telegram_id = query.from_user.id

        reminders = get_user_reminders(telegram_id)

        # Show only active, incomplete reminders
        active_reminders = [
            reminder for reminder in reminders
            if reminder["is_active"] and not reminder["is_completed"]
        ]

        if not active_reminders:
            message = (
                " YOUR REMINDERS\n\n"
                "You don't have any active reminders yet.\n\n"
                "Press Add Reminder to create one."
            )

        else:
            message = " YOUR REMINDERS\n\n"

            for reminder in active_reminders[:10]:

                reminder_time = datetime.fromisoformat(
                    reminder["remind_at"]
                ).astimezone(TIMEZONE)

                message += (
                    f" #{reminder['id']}\n"
                    f" {reminder['title']}\n"
                    f" {reminder_time.strftime('%d %b %Y, %I:%M %p')}\n"
                    f" {reminder['repeat_type'].capitalize()}\n\n"
                )

            if len(active_reminders) > 10:
                message += (
                    f"Showing 10 of {len(active_reminders)} reminders.\n"
                )

        await query.message.reply_text(
            message,
            reply_markup=get_reminder_menu()
        )

    elif query.data in {"tasks", "tasks_list"}:
        tasks = get_user_tasks(query.from_user.id)
        pending_tasks = [
            task for task in tasks
            if task["status"] != "completed"
        ]
        if pending_tasks:
            task_list = "\n".join(
                f"• #{task['id']} {task['task_name']}"
                for task in pending_tasks[:10]
            )
        else:
            task_list = "No pending tasks yet."
        await query.message.reply_text(
            " YOUR TASKS\n\n"
            f"{task_list}\n\n"
            "Tap a task button to mark it complete.",
            reply_markup=get_tasks_menu(pending_tasks)
        )

    elif query.data.startswith("task_complete_"):
        try:
            task_id = int(query.data.removeprefix("task_complete_"))
        except ValueError:
            await query.message.reply_text(" Invalid task selection.")
            return

        try:
            completed = complete_task(query.from_user.id, task_id)
        except Exception:
            logging.exception(
                "Failed to complete task %s for user %s",
                task_id,
                query.from_user.id
            )
            await query.message.reply_text(" I couldn't update that task. Please try again.")
            return
        if completed:
            tasks = get_user_tasks(query.from_user.id)
            pending_tasks = [
                task for task in tasks
                if task["status"] != "completed"
            ]
            message = "\n".join(
                f"• #{task['id']} {task['task_name']}"
                for task in pending_tasks[:10]
            ) or "No pending tasks yet."
            await query.message.reply_text(
                f" Nice work! Task completed.\n\n PENDING TASKS\n\n{message}",
                reply_markup=get_tasks_menu(pending_tasks)
            )
        else:
            await query.message.reply_text("That pending task wasn't found.")

    elif query.data == "events":

        await query.message.reply_text(
            " EVENTS\n\nEvent management is coming next!"
        )

    elif query.data == "habits":

        await query.message.reply_text(
            " HABITS\n\nHabit tracking is coming next!"
        )

    elif query.data == "notes":

        await query.message.reply_text(
            " MY NOTES\n\nNotes management is coming next!"
        )


# ==========================================
# RETURN TO MAIN MENU
# ==========================================

async def main_menu_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query
    await query.answer()

    await query.message.reply_text(
        " MAIN MENU\n\n"
        "What would you like to manage today?",
        reply_markup=get_main_menu()
    )


# ==========================================
# ADD REMINDER - START
# ==========================================

async def add_reminder_start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query
    await query.answer()

    context.user_data.pop("reminder_title", None)

    await query.message.reply_text(
        " CREATE NEW REMINDER\n\n"
        "Please enter your reminder title.\n\n"
        "Example: Study Python"
    )

    return WAITING_TITLE


# ==========================================
# ADD REMINDER - RECEIVE TITLE
# ==========================================

async def receive_reminder_title(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    title = update.message.text.strip()

    if not title:
        await update.message.reply_text(
            "Please enter a valid reminder title."
        )
        return WAITING_TITLE

    context.user_data["reminder_title"] = title

    await update.message.reply_text(
        " Now enter the reminder date and time.\n\n"
        "Format:\n"
        "YYYY-MM-DD HH:MM\n\n"
        "Example:\n"
        "2026-11-06 09:30\n\n"
        "Timezone: Asia/Phnom_Penh (UTC+7)"
    )

    return WAITING_DATETIME


# ==========================================
# ADD REMINDER - RECEIVE DATE AND TIME
# ==========================================

async def receive_reminder_datetime(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    datetime_text = update.message.text.strip()

    try:
        reminder_time = datetime.strptime(
            datetime_text,
            "%Y-%m-%d %H:%M"
        ).replace(tzinfo=TIMEZONE)

    except ValueError:

        await update.message.reply_text(
            " Invalid date or time format.\n\n"
            "Please use:\n"
            "YYYY-MM-DD HH:MM\n\n"
            "Example: 2026-11-06 09:30"
        )

        return WAITING_DATETIME

    if reminder_time <= datetime.now(TIMEZONE):

        await update.message.reply_text(
            " Your reminder time must be in the future.\n\n"
            "Please enter another date and time."
        )

        return WAITING_DATETIME

    title = context.user_data.get("reminder_title")

    try:
        reminder_id = create_reminder(
            telegram_id=update.effective_user.id,
            title=title,
            remind_at=reminder_time,
            repeat_type="once"
        )

    except Exception:
        logging.exception("Failed to create reminder")

        await update.message.reply_text(
            "Sorry, I couldn't save your reminder. "
            "Please try again later."
        )

        context.user_data.pop("reminder_title", None)
        return ConversationHandler.END

    try:
        schedule_reminder(reminder_id)

    except Exception:
        logging.exception(
            "Reminder %s was saved but could not be scheduled",
            reminder_id
        )

        context.user_data.pop("reminder_title", None)
        await update.message.reply_text(
            f" Reminder #{reminder_id} was saved, but I couldn't schedule "
            "its notifications right now. It will be retried when the bot "
            "starts again."
        )
        return ConversationHandler.END

    context.user_data.pop("reminder_title", None)

    await update.message.reply_text(
        " REMINDER CREATED SUCCESSFULLY!\n\n"
        f" Reminder ID: {reminder_id}\n"
        f" Title: {title}\n"
        f" Date: {reminder_time.strftime('%d %B %Y')}\n"
        f" Time: {reminder_time.strftime('%I:%M %p')}\n"
        " Timezone: Phnom Penh\n\n"
        "Your reminder has been saved!",
        reply_markup=get_reminder_menu()
    )

    logging.info(
        "Reminder %s created for user %s",
        reminder_id,
        update.effective_user.id
    )

    return ConversationHandler.END


async def natural_language_reminder(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    try:
        title, reminder_time = parse_reminder_text(update.message.text)
    except ValueError as error:
        await update.message.reply_text(
            f" {error}\n\n"
            "Example: Remind me to study Java tomorrow at 8 PM."
        )
        if context.user_data.get("waiting_for_natural_reminder"):
            return WAITING_NATURAL_REMINDER
        return ConversationHandler.END

    try:
        reminder_id = create_reminder(
            telegram_id=update.effective_user.id,
            title=title,
            remind_at=reminder_time,
            repeat_type="once"
        )
        schedule_reminder(reminder_id)
    except Exception:
        logging.exception("Failed to create natural-language reminder")
        await update.message.reply_text(
            " I couldn't save or schedule that reminder. Please try again."
        )
        if context.user_data.get("waiting_for_natural_reminder"):
            return WAITING_NATURAL_REMINDER
        return ConversationHandler.END

    context.user_data.pop("waiting_for_natural_reminder", None)
    await update.message.reply_text(
        " Got it! I'll remind you:\n\n"
        f" {title}\n"
        f" {reminder_time.strftime('%A, %d %B at %I:%M %p')} "
        "(Phnom Penh time)",
        reply_markup=get_reminder_menu()
    )
    return ConversationHandler.END


async def start_natural_reminder(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    query = update.callback_query
    await query.answer()
    context.user_data["waiting_for_natural_reminder"] = True
    await query.message.reply_text(
        " SMART REMINDER\n\n"
        "Tell me what you need to do and when.\n\n"
        "Example:\n"
        "Remind me to study Java tomorrow at 8 PM"
    )
    return WAITING_NATURAL_REMINDER


# ==========================================
# CANCEL REMINDER CREATION
# ==========================================

async def cancel_reminder(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    context.user_data.pop("reminder_title", None)
    context.user_data.pop("waiting_for_natural_reminder", None)

    await update.message.reply_text(
        " Reminder creation cancelled.",
        reply_markup=get_reminder_menu()
    )

    return ConversationHandler.END


# ==========================================
# HELP COMMAND
# ==========================================

async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    help_message = """
 MONKEYBOY5 ASSISTANT

Available commands:

/start - Start the bot
/menu - Open the main menu
/help - Show available commands
/myid - Show your Telegram user ID
/task <name> - Add a task
/tasks - List your tasks
/done <task_id> - Mark a task complete
/dbstatus - Check database status
/cancel - Cancel current action

Natural reminder example:
Remind me to study Java tomorrow at 8 PM.

Daily summaries arrive at 9:00 PM; weekly summaries arrive Sunday at 6:00 PM
(Phnom Penh time).

Main Menu:

 Reminders - Manage reminders
 Tasks - Manage tasks
 Events - Manage events
 Habits - Track habits
 Notes - Save personal notes
"""

    if update.effective_user.id in ADMIN_IDS:
        help_message += (
            "\n/broadcast <message> - Send an announcement to all users"
            "\n/message <telegram_id> <message> - Send a message to one user"
        )

    await update.message.reply_text(help_message)


# ==========================================
# TELEGRAM USER ID
# ==========================================

async def my_id(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    await update.message.reply_text(
        f"Your Telegram user ID is: {update.effective_user.id}"
    )


async def menu_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    await update.message.reply_text(
        "MAIN MENU\n\n"
        "What would you like to manage today?",
        reply_markup=get_main_menu()
    )


async def add_task_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    task_name = " ".join(context.args).strip()
    if not task_name:
        await update.message.reply_text("Usage: /task <task name>")
        return

    try:
        task_id = create_task(update.effective_user.id, task_name)
    except Exception:
        logging.exception("Failed to create task for user %s", update.effective_user.id)
        await update.message.reply_text("I couldn't save that task. Please try again.")
        return

    await update.message.reply_text(f"Task added: #{task_id} {task_name}")


async def add_task_start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    query = update.callback_query
    await query.answer()
    await query.message.reply_text(" What task would you like to add?")
    return WAITING_TASK_NAME


async def receive_task_name(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    task_name = update.message.text.strip()
    if not task_name:
        await update.message.reply_text("Please enter a task name.")
        return WAITING_TASK_NAME

    try:
        task_id = create_task(update.effective_user.id, task_name)
        tasks = get_user_tasks(update.effective_user.id)
    except Exception:
        logging.exception("Failed to create task for user %s", update.effective_user.id)
        await update.message.reply_text(" I couldn't save that task. Please try again.")
        return ConversationHandler.END

    pending_tasks = [
        task for task in tasks
        if task["status"] != "completed"
    ]
    await update.message.reply_text(
        f" Task added: #{task_id} {task_name}",
        reply_markup=get_tasks_menu(pending_tasks)
    )
    return ConversationHandler.END


async def list_tasks_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    tasks = get_user_tasks(update.effective_user.id)
    if not tasks:
        await update.message.reply_text(" You don't have any tasks yet. Add one with /task <name>.")
        return

    task_lines = [
        f"{'✅' if task['status'] == 'completed' else '⏳'} "
        f"#{task['id']} {task['task_name']}"
        for task in tasks[:30]
    ]
    pending_count = sum(task["status"] != "completed" for task in tasks)
    message = "YOUR TASKS\n\n" + "\n".join(task_lines)
    if len(tasks) > 30:
        message += f"\n\nShowing 30 of {len(tasks)} tasks."
    if pending_count:
        message += "\n\nComplete a task with /done <task_id>."
    else:
        message += "\n\nAll tasks are complete."
    await update.message.reply_text(message)


async def complete_task_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    if len(context.args) != 1 or not context.args[0].isdecimal():
        await update.message.reply_text("Usage: /done <task_id>")
        return

    try:
        completed = complete_task(
            update.effective_user.id,
            int(context.args[0])
        )
    except Exception:
        logging.exception("Failed to complete task for user %s", update.effective_user.id)
        await update.message.reply_text(" I couldn't update that task. Please try again.")
        return

    if completed:
        await update.message.reply_text(" Nice work! Task completed.")
    else:
        await update.message.reply_text("I couldn't find that pending task in your list.")


# ==========================================
# ADMIN BROADCAST
# ==========================================

async def broadcast_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    user_id = update.effective_user.id

    if not ADMIN_IDS:
        await update.message.reply_text(
            " Admin broadcasts are not configured. Set ADMIN_IDS in the bot's .env file."
        )
        return

    if user_id not in ADMIN_IDS:
        await update.message.reply_text(" You are not authorized to use this command.")
        return

    message = update.message.text.partition(" ")[2].strip()

    if not message:
        await update.message.reply_text(
            "Usage: /broadcast <message>\n\n"
            "Example: /broadcast The bot will be unavailable for maintenance."
        )
        return

    if len(message) > MAX_TELEGRAM_MESSAGE_LENGTH:
        await update.message.reply_text(
            f" The message is too long. Maximum length is "
            f"{MAX_TELEGRAM_MESSAGE_LENGTH} characters."
        )
        return

    try:
        total, sent, failed = await broadcast_message(message)
    except (RuntimeError, sqlite3.Error):
        logging.exception("Admin broadcast failed before delivery")
        await update.message.reply_text(
            " The broadcast could not be started. Check the bot logs and try again."
        )
        return

    await update.message.reply_text(
        f" Broadcast finished.\n\n"
        f" Sent: {sent}/{total}\n"
        f" Failed: {failed}"
    )


# ==========================================
# ADMIN DIRECT MESSAGE
# ==========================================

async def message_user_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    if not ADMIN_IDS:
        await update.message.reply_text(
            " Admin messaging is not configured. Set ADMIN_IDS in the bot's .env file."
        )
        return

    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text(" You are not authorized to use this command.")
        return

    if len(context.args) < 2:
        await update.message.reply_text(
            "Usage: /message <telegram_id> <message>\n\n"
            "Example: /message 123456789 Hello! Your appointment is confirmed."
        )
        return

    target_text = context.args[0]
    if not target_text.isdecimal() or int(target_text) <= 0:
        await update.message.reply_text(
            " Please provide a valid positive Telegram user ID."
        )
        return

    target_id = int(target_text)
    message = " ".join(context.args[1:]).strip()

    if len(message) > MAX_TELEGRAM_MESSAGE_LENGTH:
        await update.message.reply_text(
            f" The message is too long. Maximum length is "
            f"{MAX_TELEGRAM_MESSAGE_LENGTH} characters."
        )
        return

    try:
        await context.bot.send_message(
            chat_id=target_id,
            text=message
        )
    except TelegramError:
        logging.exception(
            "Admin %s failed to message Telegram user %s",
            update.effective_user.id,
            target_id
        )
        await update.message.reply_text(
            " Telegram couldn't deliver the message. The user may need to "
            "start the bot first, or the ID may be incorrect."
        )
        return

    await update.message.reply_text(
        f" Message sent to Telegram user {target_id}."
    )


# ==========================================
# DATABASE STATUS
# ==========================================

async def dbstatus(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    reminders, events = get_database_info()

    message = f"""
 DATABASE STATUS

 SQLite connected!

 Total reminders: {reminders}
 Total events: {events}

Your database is working properly!
"""

    await update.message.reply_text(message)


# ==========================================
# MAIN FUNCTION
# ==========================================

def main():

    # Initialize database
    init_db()

    # Create Telegram application
    app = (Application.builder()
    .token(BOT_TOKEN)
    .post_init(post_init)
    .post_shutdown(post_shutdown)
    .build()
)

    # Register reminder conversation
    reminder_conversation = ConversationHandler(

        entry_points=[
            CallbackQueryHandler(
                add_reminder_start,
                pattern="^reminder_add$"
            )
        ],

        states={

            WAITING_TITLE: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    receive_reminder_title
                )
            ],

            WAITING_DATETIME: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    receive_reminder_datetime
                )
            ]
        },

        fallbacks=[
            CommandHandler("cancel", cancel_reminder)
        ]
    )

    smart_reminder_conversation = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(
                start_natural_reminder,
                pattern="^reminder_smart$"
            )
        ],
        states={
            WAITING_NATURAL_REMINDER: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    natural_language_reminder
                )
            ]
        },
        fallbacks=[
            CommandHandler("cancel", cancel_reminder)
        ]
    )

    task_conversation = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(
                add_task_start,
                pattern="^task_add$"
            )
        ],
        states={
            WAITING_TASK_NAME: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    receive_task_name
                )
            ]
        },
        fallbacks=[
            CommandHandler("cancel", cancel_reminder)
        ]
    )

    # Register commands
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("menu", menu_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("myid", my_id))
    app.add_handler(CommandHandler("task", add_task_command))
    app.add_handler(CommandHandler("tasks", list_tasks_command))
    app.add_handler(CommandHandler("done", complete_task_command))
    app.add_handler(CommandHandler("dbstatus", dbstatus))
    app.add_handler(CommandHandler("broadcast", broadcast_command))
    app.add_handler(CommandHandler("message", message_user_command))

    # Conversation handler must come before general callback handler
    app.add_handler(reminder_conversation)
    app.add_handler(smart_reminder_conversation)
    app.add_handler(task_conversation)
    app.add_handler(
        MessageHandler(
            filters.Regex(r"(?i)^remind\s+me\s+to\b"),
            natural_language_reminder
        )
    )

    # Main menu navigation
    app.add_handler(
        CallbackQueryHandler(
            main_menu_handler,
            pattern="^main_menu$"
        )
    )

    # Other menu buttons
    app.add_handler(CallbackQueryHandler(menu_handler))

    logging.info("Monkeyboy5_bot is running...")

    app.run_polling()


# ==========================================
# RUN APPLICATION
# ==========================================

if __name__ == "__main__":
    main()