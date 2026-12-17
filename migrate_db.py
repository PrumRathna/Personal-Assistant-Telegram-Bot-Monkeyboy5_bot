
import sqlite3
from pathlib import Path
from datetime import datetime

DB_PATH = Path(__file__).resolve().parent / "monkeyboy.db"


def create_backup(connection):

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = DB_PATH.parent / f"monkeyboy_backup_{timestamp}.db"

    backup = sqlite3.connect(backup_path)

    try:
        connection.backup(backup)
    finally:
        backup.close()

    print(f"Backup created: {backup_path}")
    return backup_path


def migrate_database():

    if not DB_PATH.exists():
        raise FileNotFoundError("Database file not found!")

    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row

    try:
        connection.execute("PRAGMA foreign_keys = ON")

        version = connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        if version >= 1:
            print(f"Database already migrated. Version: {version}")
            return

        # Verify existing tables
        required_tables = ["reminders", "events", "tasks"]

        existing_tables = {
            row["name"]
            for row in connection.execute("""
                SELECT name FROM sqlite_master
                WHERE type = 'table'
            """)
        }

        for table in required_tables:
            if table not in existing_tables:
                raise Exception(f"Missing existing table: {table}")

        # Never automatically discard existing records
        for table in required_tables:
            count = connection.execute(
                f'SELECT COUNT(*) FROM "{table}"'
            ).fetchone()[0]

            if count > 0:
                raise Exception(
                    f"{table} contains {count} records. "
                    "Migration stopped to protect your data."
                )

        # Backup before migration
        create_backup(connection)

        print("\nStarting migration...")

        connection.execute("BEGIN IMMEDIATE")

        # Remove old empty tables inside transaction
        for table in required_tables:
            connection.execute(f'DROP TABLE "{table}"')

        # 1. Users
        connection.execute("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER NOT NULL UNIQUE,
                username TEXT,
                first_name TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 2. Reminders
        connection.execute("""
            CREATE TABLE reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT,
                remind_at TEXT NOT NULL,
                repeat_type TEXT NOT NULL DEFAULT 'once'
                    CHECK (repeat_type IN
                    ('once', 'daily', 'weekly', 'custom')),
                recurrence_rule TEXT,
                next_run_at TEXT,
                snooze_until TEXT,
                is_completed INTEGER NOT NULL DEFAULT 0
                    CHECK (is_completed IN (0, 1)),
                is_active INTEGER NOT NULL DEFAULT 1
                    CHECK (is_active IN (0, 1)),
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        # 3. Events
        connection.execute("""
            CREATE TABLE events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT,
                event_date TEXT NOT NULL,
                event_type TEXT NOT NULL DEFAULT 'general',
                recurrence_rule TEXT,
                remind_before_minutes INTEGER DEFAULT 60,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        # 4. Tasks
        connection.execute("""
            CREATE TABLE tasks (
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

        # 5. Habits
        connection.execute("""
            CREATE TABLE habits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                frequency TEXT NOT NULL DEFAULT 'daily',
                schedule_days TEXT,
                target_per_week INTEGER DEFAULT 7,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        # 6. Habit logs
        connection.execute("""
            CREATE TABLE habit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                habit_id INTEGER NOT NULL,
                completion_date TEXT NOT NULL,
                completed_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (habit_id, completion_date),
                FOREIGN KEY (habit_id)
                    REFERENCES habits(id) ON DELETE CASCADE
            )
        """)

        # 7. Notes
        connection.execute("""
            CREATE TABLE notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                category TEXT DEFAULT 'general',
                is_pinned INTEGER NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        # 8. User settings
        connection.execute("""
            CREATE TABLE user_settings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL UNIQUE,
                timezone TEXT NOT NULL DEFAULT 'Asia/Phnom_Penh',
                briefing_time TEXT DEFAULT '07:00',
                briefing_enabled INTEGER DEFAULT 1,
                quiet_start TEXT,
                quiet_end TEXT,
                default_snooze_minutes INTEGER DEFAULT 10,
                notifications_enabled INTEGER DEFAULT 1,
                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        # 9. Notification logs
        connection.execute("""
            CREATE TABLE notification_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                source_type TEXT NOT NULL,
                source_id INTEGER NOT NULL,
                scheduled_at TEXT NOT NULL,
                sent_at TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        # Indexes for faster queries
        indexes = [
            """CREATE INDEX idx_reminders_user
               ON reminders(user_id)""",

            """CREATE INDEX idx_reminders_next_run
               ON reminders(next_run_at)""",

            """CREATE INDEX idx_events_user_date
               ON events(user_id, event_date)""",

            """CREATE INDEX idx_tasks_user_status
               ON tasks(user_id, status)""",

            """CREATE INDEX idx_habits_user
               ON habits(user_id)""",

            """CREATE INDEX idx_habit_logs_date
               ON habit_logs(completion_date)""",

            """CREATE INDEX idx_notes_user
               ON notes(user_id)""",

            """CREATE INDEX idx_notifications_user
               ON notification_logs(user_id)"""
        ]

        for index in indexes:
            connection.execute(index)

        # Migration history
        connection.execute("""
            CREATE TABLE schema_migrations (
                version INTEGER PRIMARY KEY,
                description TEXT NOT NULL,
                applied_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        connection.execute("""
            INSERT INTO schema_migrations
            (version, description)
            VALUES (1, 'Initial multi-user assistant architecture')
        """)

        # Set database version
        connection.execute("PRAGMA user_version = 1")

        connection.commit()

        print("\n================================")
        print("DATABASE MIGRATION SUCCESSFUL!")
        print("================================")
        print("Database version: 1")
        print("Tables created: 9 + migration history")
        print("Foreign keys enabled.")
        print("Indexes created.")
        print("================================")

    except Exception as error:

        connection.rollback()

        print("\nMIGRATION FAILED!")
        print(f"Reason: {error}")
        print("Database transaction rolled back.")

        raise

    finally:
        connection.close()


if __name__ == "__main__":
    migrate_database()
