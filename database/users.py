
from database.connection import get_connection


def register_user(telegram_id, username=None, first_name=None):
    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO users (telegram_id, username, first_name)
            VALUES (?, ?, ?)
            ON CONFLICT(telegram_id) DO UPDATE SET
                username = COALESCE(excluded.username, users.username),
                first_name = COALESCE(excluded.first_name, users.first_name)
        """, (telegram_id, username, first_name))

        connection.commit()

        cursor.execute(
            "SELECT * FROM users WHERE telegram_id = ?",
            (telegram_id,)
        )

        user = cursor.fetchone()
        return dict(user) if user else None

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def get_user_by_telegram_id(telegram_id):
    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute(
            "SELECT * FROM users WHERE telegram_id = ?",
            (telegram_id,)
        )

        user = cursor.fetchone()
        return dict(user) if user else None

    finally:
        connection.close()
