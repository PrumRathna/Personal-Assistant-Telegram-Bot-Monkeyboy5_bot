
import json
import logging
import random
from contextlib import closing
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from telegram.error import TelegramError

from database.connection import get_connection


TIMEZONE = ZoneInfo("Asia/Phnom_Penh")

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler(timezone=TIMEZONE)

telegram_bot = None

MORNING_QUOTES = (
    ('"Great things are done by a series of small things brought together."', "— Vincent van Gogh"),
    ('"Small steps every day lead to big changes."', ""),
    ('"Progress, not perfection."', ""),
)

AFTERNOON_QUOTES = (
    ('"Don\'t stop when you\'re tired. Stop when you\'re done."', ""),
    ('"Keep pushing forward."', ""),
    ('"Your effort today builds your success tomorrow."', ""),
)

EARLY_REMINDER_MESSAGES = (
    "🔔 HEY! JUST A HEADS-UP!\n\n"
    "Your task is coming up in 10 minutes!\n\n"
    "📌 Task: {title}\n"
    "🕒 Time: {time}\n\n"
    "⏳ Get yourself ready!",
    "Hey there! 👋 Just checking in—{title} is coming up in 10 minutes.\n\n"
    "⏰ It's scheduled for {time}.\n\n"
    "You've got this! 💪",
    "Psst... your personal assistant here! 🥺\n\n"
    "It's almost time for {title}.\n"
    "📌 Starts at {time}.\n\n"
    "Take a moment to get ready! ❤️",
)

EXACT_REMINDER_MESSAGES = (
    "🚨 IT'S TIME!\n\n"
    "Hey! Your scheduled task is due now.\n\n"
    "📌 Task: {title}\n"
    "🕒 Time: {time}\n\n"
    "Let's get it done! 💪",
    "Hey there! 👋 Just a little reminder that it's time for:\n\n"
    "📌 {title}\n\n"
    "It's {time}—don't forget it. You've got this! 💪",
    "Psst... I'm here to remind you! 🥺\n\n"
    "It's time for {title}.\n"
    "⏰ Scheduled for {time}.\n\n"
    "Take care of your responsibilities! ❤️",
    "BROOO! WAKE UP! 😂\n\n"
    "Remember that thing you said you wouldn't forget?\n"
    "Yeah... THIS IS IT. 💀\n\n"
    "📌 {title}\n"
    "Go do it, bro! 🔥",
)


# ==========================================
# DATETIME HELPERS
# ==========================================

def parse_datetime(value):
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(value)

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TIMEZONE)

    return dt.astimezone(TIMEZONE)


def get_job_id(reminder_id):
    return f"reminder_{reminder_id}"


def format_reminder_notification(reminder, *, early=False):
    reminder_time = parse_datetime(
        reminder.get("next_run_at") or reminder["remind_at"]
    )
    templates = EARLY_REMINDER_MESSAGES if early else EXACT_REMINDER_MESSAGES
    message = random.choice(templates).format(
        title=reminder["title"],
        time=reminder_time.strftime("%I:%M %p")
    )

    description = reminder.get("description")
    if description:
        message += f"\n\n📝 {description}"

    return message


# ==========================================
# START / STOP SCHEDULER
# ==========================================

def start_scheduler(bot):
    global telegram_bot

    telegram_bot = bot

    if not scheduler.running:
        scheduler.start()
        logger.info("Reminder scheduler started.")

    schedule_daily_motivation_jobs()
    schedule_summary_jobs()


def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)

    logger.info("Reminder scheduler stopped.")


# ==========================================
# DAILY AND WEEKLY SUMMARIES
# ==========================================

def schedule_summary_jobs():
    if not scheduler.running:
        raise RuntimeError(
            "Cannot schedule summaries while the scheduler is stopped."
        )

    scheduler.add_job(
        send_daily_summaries,
        trigger=CronTrigger(
            hour=21,
            minute=0,
            timezone=TIMEZONE
        ),
        id="daily_user_summaries",
        replace_existing=True
    )
    scheduler.add_job(
        send_weekly_summaries,
        trigger=CronTrigger(
            day_of_week="sun",
            hour=18,
            minute=0,
            timezone=TIMEZONE
        ),
        id="weekly_user_summaries",
        replace_existing=True
    )
    logger.info(
        "User summaries scheduled daily at 21:00 and weekly Sunday at 18:00 %s.",
        TIMEZONE.key
    )


def _format_list(items, empty_message, formatter, limit=5):
    if not items:
        return empty_message

    lines = [formatter(item) for item in items[:limit]]
    if len(items) > limit:
        lines.append(f"…and {len(items) - limit} more")
    return "\n".join(lines)


def _short_summary_text(value, limit=160):
    value = str(value)
    if len(value) > limit:
        return value[:limit - 1] + "…"
    return value


def _build_summary_messages(period, now):
    if period == "daily":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        title = f"📊 YOUR DAILY SUMMARY — {start:%A, %d %b}"
        completed_start = start.date().isoformat()
        completed_end = end.date().isoformat()
    elif period == "weekly":
        start = (now - timedelta(days=now.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        end = start + timedelta(days=7)
        title = f"📊 YOUR WEEKLY SUMMARY — {start:%d %b} to {(end - timedelta(days=1)):%d %b}"
        completed_start = start.date().isoformat()
        completed_end = end.date().isoformat()
    else:
        raise ValueError(f"Unknown summary period: {period}")

    upcoming_end = end + timedelta(days=7)
    with closing(get_connection()) as conn:
        users = conn.execute(
            "SELECT id, telegram_id FROM users"
        ).fetchall()
        messages = []

        for user in users:
            tasks = conn.execute(
                """
                SELECT task_name, status, due_date
                FROM tasks
                WHERE user_id = ?
                  AND status IN ('pending', 'in_progress')
                ORDER BY
                    CASE WHEN due_date IS NULL THEN 1 ELSE 0 END,
                    due_date ASC,
                    id ASC
                """,
                (user["id"],)
            ).fetchall()
            completed_tasks = conn.execute(
                """
                SELECT task_name, completed_at
                FROM tasks
                WHERE user_id = ?
                  AND status = 'completed'
                  AND date(completed_at) >= ?
                  AND date(completed_at) < ?
                ORDER BY completed_at DESC
                """,
                (user["id"], completed_start, completed_end)
            ).fetchall()
            reminders = conn.execute(
                """
                SELECT title, remind_at, next_run_at
                FROM reminders
                WHERE user_id = ?
                  AND (
                      (is_active = 1 AND is_completed = 0)
                      OR (
                          is_completed = 1
                          AND date(remind_at) >= ?
                          AND date(remind_at) < ?
                      )
                  )
                ORDER BY COALESCE(next_run_at, remind_at)
                """,
                (user["id"], completed_start, completed_end)
            ).fetchall()

            period_reminders = []
            upcoming_reminders = []
            for reminder in reminders:
                run_at = parse_datetime(
                    reminder["next_run_at"] or reminder["remind_at"]
                )
                if start <= run_at < end:
                    period_reminders.append((reminder["title"], run_at))
                elif end <= run_at < upcoming_end:
                    upcoming_reminders.append((reminder["title"], run_at))

            messages.append((
                user["telegram_id"],
                "\n\n".join((
                    title,
                    "🔔 Reminders in this period:\n" + _format_list(
                        period_reminders,
                        "None scheduled.",
                        lambda item: (
                            f"• {_short_summary_text(item[0])} — "
                            f"{item[1]:%a %I:%M %p}"
                        ),
                    ),
                    f"✅ Tasks completed: {len(completed_tasks)}\n" + _format_list(
                        completed_tasks,
                        "None completed.",
                        lambda task: f"• {_short_summary_text(task['task_name'])}",
                    ),
                    f"📝 Pending tasks: {len(tasks)}\n" + _format_list(
                        tasks,
                        "No pending tasks.",
                        lambda task: (
                            f"• {_short_summary_text(task['task_name'])} "
                            f"({'in progress' if task['status'] == 'in_progress' else 'pending'})"
                        ),
                    ),
                    "⏭️ Upcoming reminders:\n" + _format_list(
                        upcoming_reminders,
                        "None in the next 7 days.",
                        lambda item: (
                            f"• {_short_summary_text(item[0])} — "
                            f"{item[1]:%a %d %b, %I:%M %p}"
                        ),
                    ),
                ))
            ))

    return messages


async def send_user_summaries(period):
    if telegram_bot is None:
        logger.error("Cannot send %s summaries: Telegram bot is not initialized.", period)
        return

    messages = _build_summary_messages(period, datetime.now(TIMEZONE))
    for telegram_id, message in messages:
        try:
            await telegram_bot.send_message(
                chat_id=telegram_id,
                text=message
            )
        except TelegramError:
            logger.exception(
                "Failed to send %s summary to Telegram user %s.",
                period,
                telegram_id
            )

    logger.info("Sent %s summaries to %s users.", period, len(messages))


async def send_daily_summaries():
    await send_user_summaries("daily")


async def send_weekly_summaries():
    await send_user_summaries("weekly")


# ==========================================
# DAILY MOTIVATION NOTIFICATIONS
# ==========================================

def schedule_daily_motivation_jobs():
    if not scheduler.running:
        raise RuntimeError(
            "Cannot schedule daily notifications while the scheduler is stopped."
        )

    daily_jobs = (
        ("daily_good_morning", 6, send_good_morning),
        ("daily_morning_motivation", 9, send_morning_motivation),
        ("daily_afternoon_motivation", 12, send_afternoon_motivation),
    )

    for job_id, hour, callback in daily_jobs:
        scheduler.add_job(
            callback,
            trigger=CronTrigger(
                hour=hour,
                minute=0,
                timezone=TIMEZONE
            ),
            id=job_id,
            replace_existing=True
        )

    logger.info(
        "Daily motivation notifications scheduled for 06:00, 09:00, and 12:00 %s.",
        TIMEZONE.key
    )


async def _send_to_all_users(message, notification_name):
    if telegram_bot is None:
        raise RuntimeError("Telegram bot is not initialized.")

    with get_connection() as conn:
        users = conn.execute(
            "SELECT telegram_id FROM users"
        ).fetchall()

    sent = 0
    failed = 0
    for user in users:
        telegram_id = user["telegram_id"]
        try:
            await telegram_bot.send_message(
                chat_id=telegram_id,
                text=message
            )
            sent += 1
        except TelegramError:
            failed += 1
            logger.exception(
                "Failed to send %s to Telegram user %s.",
                notification_name,
                telegram_id,
            )

    return len(users), sent, failed


async def send_daily_notification(message):
    if telegram_bot is None:
        logger.error("Cannot send daily notification: Telegram bot is not initialized.")
        return

    await _send_to_all_users(message, "daily notification")


async def broadcast_message(message):
    """Send an administrator announcement to all registered users."""
    return await _send_to_all_users(message, "admin broadcast")


async def send_good_morning():
    await send_daily_notification(
        "☀️ GOOD MORNING!\n\n"
        "Wake up! Today is another opportunity to become better than yesterday.\n\n"
        "💪 Stay focused. Work hard. Never give up!\n\n"
        "Have a wonderful day! ❤️"
    )


async def send_morning_motivation():
    quote, author = random.choice(MORNING_QUOTES)
    attribution = f"\n\n{author}" if author else ""
    await send_daily_notification(
        f"💡 DAILY MOTIVATION\n\n{quote}{attribution}"
    )


async def send_afternoon_motivation():
    quote, author = random.choice(AFTERNOON_QUOTES)
    attribution = f"\n\n{author}" if author else ""
    await send_daily_notification(
        f"🔥 AFTERNOON BOOST\n\n{quote}{attribution}\n\nKeep pushing forward!"
    )


# ==========================================
# REMOVE JOB
# ==========================================

def remove_reminder(reminder_id):
    for job_id in (
        f"reminder_{reminder_id}",
        f"reminder_early_{reminder_id}"
    ):
        if scheduler.get_job(job_id):
            scheduler.remove_job(job_id)


# ==========================================
# SCHEDULE REMINDER
# ==========================================


def schedule_reminder(reminder_id):
    if not scheduler.running:
        raise RuntimeError(
            "Cannot schedule reminder while the scheduler is stopped."
        )

    with get_connection() as conn:
        reminder = conn.execute(
            """
            SELECT r.*, u.telegram_id
            FROM reminders r
            JOIN users u ON u.id = r.user_id
            WHERE r.id = ?
            """,
            (reminder_id,)
        ).fetchone()

    if not reminder:
        remove_reminder(reminder_id)
        return

    reminder = dict(reminder)

    if reminder["is_completed"] or not reminder["is_active"]:
        remove_reminder(reminder_id)
        return

    run_at = reminder.get("next_run_at") or reminder.get("remind_at")

    if not run_at:
        return

    run_at = parse_datetime(run_at)

    now = datetime.now(TIMEZONE)

    if run_at <= now:
        run_at = now + timedelta(seconds=2)

    # Remove previous jobs first
    remove_reminder(reminder_id)

    # 10-minute notification
    early_time = run_at - timedelta(minutes=10)

    if early_time > now:
        scheduler.add_job(
            send_early_reminder,
            trigger=DateTrigger(
                run_date=early_time,
                timezone=TIMEZONE
            ),
            id=f"reminder_early_{reminder_id}",
            args=[reminder_id],
            replace_existing=True
        )

    # Exact-time notification
    scheduler.add_job(
        send_reminder,
        trigger=DateTrigger(
            run_date=run_at,
            timezone=TIMEZONE
        ),
        id=f"reminder_{reminder_id}",
        args=[reminder_id],
        replace_existing=True
    )

    logger.info(
        "Reminder %s scheduled: early=%s exact=%s",
        reminder_id,
        early_time,
        run_at
    )


async def send_early_reminder(reminder_id):
    if telegram_bot is None:
        return

    with get_connection() as conn:
        reminder = conn.execute(
            """
            SELECT r.*, u.telegram_id
            FROM reminders r
            JOIN users u ON u.id = r.user_id
            WHERE r.id = ?
            """,
            (reminder_id,)
        ).fetchone()

    if not reminder:
        return

    reminder = dict(reminder)

    if reminder["is_completed"] or not reminder["is_active"]:
        return

    await telegram_bot.send_message(
        chat_id=reminder["telegram_id"],
        text=format_reminder_notification(reminder, early=True)
    )


    reminder = dict(reminder)

    if reminder["is_completed"] or not reminder["is_active"]:
        remove_reminder(reminder_id)
        return

    run_at = reminder["next_run_at"]

    if not run_at:
        run_at = reminder["remind_at"]

    if not run_at:
        return

    run_at = parse_datetime(run_at)

    now = datetime.now(TIMEZONE)

    if run_at <= now:
        run_at = now + timedelta(seconds=2)

    job_id = get_job_id(reminder_id)

    scheduler.add_job(
        send_reminder,
        trigger=DateTrigger(
            run_date=run_at,
            timezone=TIMEZONE
        ),
        id=job_id,
        args=[reminder_id],
        replace_existing=True,
        misfire_grace_time=None
    )

    logger.info(
        "Scheduled reminder %s at %s",
        reminder_id,
        run_at
    )


# ==========================================
# CALCULATE NEXT REPEATING REMINDER
# ==========================================

def calculate_next_run(reminder, current_run):
    repeat_type = reminder["repeat_type"]

    if repeat_type == "daily":
        return current_run + timedelta(days=1)

    if repeat_type == "weekly":
        return current_run + timedelta(weeks=1)

    if repeat_type == "custom":
        rule = reminder.get("recurrence_rule")

        if rule:
            try:
                data = json.loads(rule)

                interval_days = int(
                    data.get("interval_days", 0)
                )

                if interval_days > 0:
                    return current_run + timedelta(
                        days=interval_days
                    )

            except (ValueError, TypeError, json.JSONDecodeError):
                logger.exception("Invalid custom recurrence rule.")

    return None


# ==========================================
# SEND REMINDER
# ==========================================

async def send_reminder(reminder_id):
    if telegram_bot is None:
        logger.error("Telegram bot is not initialized.")
        return

    try:
        with get_connection() as conn:
            reminder = conn.execute(
                """
                SELECT r.*, u.telegram_id
                    FROM reminders r
                    JOIN users u ON u.id = r.user_id
                    WHERE r.id = ?
                """,
                (reminder_id,)
            ).fetchone()

        if not reminder:
            return

        reminder = dict(reminder)

        if reminder["is_completed"] or not reminder["is_active"]:
            return

        user_id = reminder["telegram_id"]

        await telegram_bot.send_message(
            chat_id=user_id,
            text=format_reminder_notification(reminder)
        )

        current_run = datetime.now(TIMEZONE)

        next_run = calculate_next_run(
            reminder,
            current_run
        )

        with get_connection() as conn:

            if next_run:
                conn.execute(
                    """
                    UPDATE reminders
                    SET next_run_at = ?
                    WHERE id = ?
                    """,
                    (
                        next_run.isoformat(),
                        reminder_id
                    )
                )

            else:
                conn.execute(
                    """
                    UPDATE reminders
                    SET is_completed = 1,
                        is_active = 0
                    WHERE id = ?
                    """,
                    (reminder_id,)
                )

        if next_run:
            schedule_reminder(reminder_id)

            logger.info(
                "Recurring reminder %s rescheduled.",
                reminder_id
            )
        else:
            remove_reminder(reminder_id)

            logger.info(
                "Reminder %s completed.",
                reminder_id
            )

    except Exception:
        logger.exception(
            "Failed to send reminder %s",
            reminder_id
        )


# ==========================================
# RESTORE PENDING REMINDERS
# ==========================================

async def restore_pending_reminders():
    if not scheduler.running:
        logger.warning("Cannot restore jobs: scheduler is stopped.")
        return

    with get_connection() as conn:
        reminders = conn.execute(
            """
            SELECT id
            FROM reminders
            WHERE is_completed = 0
              AND is_active = 1
            """
        ).fetchall()

    restored = 0

    for reminder in reminders:
        schedule_reminder(reminder["id"])
        restored += 1

    logger.info(
        "Restored %s pending reminders.",
        restored
    )


# ==========================================
# RESCHEDULE ALL
# ==========================================

def reschedule_all_reminders():
    if not scheduler.running:
        return

    with get_connection() as conn:
        reminders = conn.execute(
            """
            SELECT id
            FROM reminders
            WHERE is_completed = 0
              AND is_active = 1
            """
        ).fetchall()

    for reminder in reminders:
        schedule_reminder(reminder["id"])
