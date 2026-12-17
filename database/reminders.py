
from datetime import datetime
from zoneinfo import ZoneInfo

from database.connection import get_connection


TIMEZONE = ZoneInfo("Asia/Phnom_Penh")

VALID_REPEAT_TYPES = {"once", "daily", "weekly", "custom"}


def normalize_datetime(value):
    """Convert reminder datetime into Phnom Penh timezone."""

    if isinstance(value, str):
        value = datetime.fromisoformat(value)

    if value.tzinfo is None:
        value = value.replace(tzinfo=TIMEZONE)

    return value.astimezone(TIMEZONE).isoformat(timespec="seconds")


def get_internal_user_id(telegram_id):
    """Find internal SQLite user ID from Telegram ID."""

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute(
            "SELECT id FROM users WHERE telegram_id = ?",
            (telegram_id,)
        )

        user = cursor.fetchone()

        return user["id"] if user else None

    finally:
        connection.close()


# ==========================================
# CREATE REMINDER
# ==========================================

def create_reminder(
    telegram_id,
    title,
    remind_at,
    description=None,
    repeat_type="once"
):
    if repeat_type not in VALID_REPEAT_TYPES:
        raise ValueError("Invalid repeat type.")

    user_id = get_internal_user_id(telegram_id)

    if user_id is None:
        raise ValueError("User is not registered.")

    reminder_time = normalize_datetime(remind_at)

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO reminders (
                user_id,
                title,
                description,
                remind_at,
                repeat_type,
                next_run_at,
                is_completed,
                is_active
            )
            VALUES (?, ?, ?, ?, ?, ?, 0, 1)
        """, (
            user_id,
            title,
            description,
            reminder_time,
            repeat_type,
            reminder_time
        ))

        connection.commit()

        return cursor.lastrowid

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# ==========================================
# GET ALL USER REMINDERS
# ==========================================

def get_user_reminders(telegram_id):
    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                id,
                title,
                description,
                remind_at,
                repeat_type,
                is_completed,
                is_active
            FROM reminders
            WHERE user_id = (
                SELECT id FROM users WHERE telegram_id = ?
            )
            ORDER BY remind_at ASC
        """, (telegram_id,))

        return [dict(row) for row in cursor.fetchall()]

    finally:
        connection.close()


# ==========================================
# GET ONE REMINDER
# ==========================================

def get_reminder(telegram_id, reminder_id):
    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            SELECT *
            FROM reminders
            WHERE id = ?
            AND user_id = (
                SELECT id FROM users WHERE telegram_id = ?
            )
        """, (reminder_id, telegram_id))

        reminder = cursor.fetchone()

        return dict(reminder) if reminder else None

    finally:
        connection.close()


# ==========================================
# UPDATE REMINDER
# ==========================================

def update_reminder(
    telegram_id,
    reminder_id,
    title,
    description,
    remind_at,
    repeat_type
):
    if repeat_type not in VALID_REPEAT_TYPES:
        raise ValueError("Invalid repeat type.")

    reminder_time = normalize_datetime(remind_at)

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            UPDATE reminders
            SET
                title = ?,
                description = ?,
                remind_at = ?,
                repeat_type = ?,
                next_run_at = ?,
                is_completed = 0,
                is_active = 1
            WHERE id = ?
            AND user_id = (
                SELECT id FROM users WHERE telegram_id = ?
            )
        """, (
            title,
            description,
            reminder_time,
            repeat_type,
            reminder_time,
            reminder_id,
            telegram_id
        ))

        connection.commit()

        return cursor.rowcount > 0

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# ==========================================
# DELETE REMINDER
# ==========================================

def delete_reminder(telegram_id, reminder_id):
    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            DELETE FROM reminders
            WHERE id = ?
            AND user_id = (
                SELECT id FROM users WHERE telegram_id = ?
            )
        """, (reminder_id, telegram_id))

        connection.commit()

        return cursor.rowcount > 0

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# ==========================================
# COMPLETE REMINDER
# ==========================================

def complete_reminder(telegram_id, reminder_id):
    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            UPDATE reminders
            SET is_completed = 1,
                is_active = 0
            WHERE id = ?
            AND user_id = (
                SELECT id FROM users WHERE telegram_id = ?
            )
        """, (reminder_id, telegram_id))

        connection.commit()

        return cursor.rowcount > 0

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()
