
from contextlib import closing

from database.connection import get_connection


def init_db():
    with closing(get_connection()) as connection:
        with connection:
            # Create reminders table with complete schema
            connection.execute("""
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT,
                    remind_at TEXT NOT NULL,
                    repeat_type TEXT DEFAULT 'once',
                    next_run_at TEXT,
                    is_completed INTEGER DEFAULT 0,
                    is_active INTEGER DEFAULT 1,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Check existing columns
            columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(reminders)"
                ).fetchall()
            }

            # Safely migrate older databases
            if "description" not in columns:
                connection.execute("""
                    ALTER TABLE reminders
                    ADD COLUMN description TEXT
                """)

            if "next_run_at" not in columns:
                connection.execute("""
                    ALTER TABLE reminders
                    ADD COLUMN next_run_at TEXT
                """)

            if "is_active" not in columns:
                connection.execute("""
                    ALTER TABLE reminders
                    ADD COLUMN is_active INTEGER DEFAULT 1
                """)

            # Initialize next_run_at for existing reminders
            connection.execute("""
                UPDATE reminders
                SET next_run_at = remind_at
                WHERE next_run_at IS NULL
            """)

            # Create events table
            connection.execute("""
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    event_date TEXT NOT NULL,
                    description TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            connection.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    task_name TEXT NOT NULL,
                    description TEXT,
                    priority TEXT NOT NULL DEFAULT 'medium'
                        CHECK (priority IN ('low', 'medium', 'high')),
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN
                        ('pending', 'in_progress', 'completed')),
                    due_date TEXT,
                    completed_at TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id)
                        REFERENCES users(id) ON DELETE CASCADE
                )
            """)

            # Improve scheduler lookup performance
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_reminders_scheduler
                ON reminders (
                    is_active,
                    is_completed,
                    next_run_at
                )
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_tasks_user_status
                ON tasks (user_id, status, due_date)
            """)

    print("SQLite database connected successfully!")


def get_database_info():
    with closing(get_connection()) as connection:
        reminders = connection.execute(
            "SELECT COUNT(*) FROM reminders"
        ).fetchone()[0]

        events = connection.execute(
            "SELECT COUNT(*) FROM events"
        ).fetchone()[0]

    return reminders, events
