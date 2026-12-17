from contextlib import closing
from datetime import datetime
from zoneinfo import ZoneInfo

from database.connection import get_connection


TIMEZONE = ZoneInfo("Asia/Phnom_Penh")


def create_task(telegram_id, task_name):
    with closing(get_connection()) as connection:
        try:
            user = connection.execute(
                "SELECT id FROM users WHERE telegram_id = ?",
                (telegram_id,)
            ).fetchone()
            if not user:
                raise ValueError("User is not registered.")

            cursor = connection.execute(
                """
                INSERT INTO tasks (user_id, task_name)
                VALUES (?, ?)
                """,
                (user["id"], task_name)
            )
            connection.commit()
            return cursor.lastrowid
        except Exception:
            connection.rollback()
            raise


def get_user_tasks(telegram_id):
    with closing(get_connection()) as connection:
        tasks = connection.execute(
            """
            SELECT id, task_name, status, due_date
            FROM tasks
            WHERE user_id = (
                SELECT id FROM users WHERE telegram_id = ?
            )
            ORDER BY
                CASE WHEN status = 'completed' THEN 1 ELSE 0 END,
                CASE WHEN due_date IS NULL THEN 1 ELSE 0 END,
                due_date ASC,
                id ASC
            """,
            (telegram_id,)
        ).fetchall()
        return [dict(task) for task in tasks]


def complete_task(telegram_id, task_id):
    with closing(get_connection()) as connection:
        try:
            cursor = connection.execute(
                """
                UPDATE tasks
                SET status = 'completed', completed_at = ?
                WHERE id = ?
                  AND user_id = (
                      SELECT id FROM users WHERE telegram_id = ?
                  )
                  AND status != 'completed'
                """,
                (
                    datetime.now(TIMEZONE).isoformat(timespec="seconds"),
                    task_id,
                    telegram_id
                )
            )
            connection.commit()
            return cursor.rowcount > 0
        except Exception:
            connection.rollback()
            raise
