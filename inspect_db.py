
import sqlite3
from pathlib import Path

# Use the same database location as database.py
DB_PATH = Path(__file__).resolve().parent / "monkeyboy.db"


def inspect_database():

    if not DB_PATH.exists():
        print("ERROR: Database file not found!")
        print(f"Expected location: {DB_PATH}")
        return

    # Open database in read-only mode
    connection = sqlite3.connect(
        DB_PATH.as_uri() + "?mode=ro",
        uri=True
    )

    connection.row_factory = sqlite3.Row

    try:
        print("\n========== DATABASE INSPECTION ==========")
        print(f"Database: {DB_PATH}")

        # Database version
        version = connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        print(f"\nDatabase version: {version}")

        # List tables
        tables = connection.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            AND name NOT LIKE 'sqlite_%'
            ORDER BY name
        """).fetchall()

        print("\n========== EXISTING TABLES ==========")

        for table in tables:

            table_name = table["name"]

            print(f"\nTABLE: {table_name}")

            # Inspect columns
            columns = connection.execute(
                f'PRAGMA table_info("{table_name}")'
            ).fetchall()

            for column in columns:
                print(
                    f"  - {column['name']} "
                    f"| {column['type']} "
                    f"| NOT NULL: {column['notnull']} "
                    f"| PRIMARY KEY: {column['pk']}"
                )

            # Count records
            count = connection.execute(
                f'SELECT COUNT(*) FROM "{table_name}"'
            ).fetchone()[0]

            print(f"  Total records: {count}")

            # Inspect foreign keys
            foreign_keys = connection.execute(
                f'PRAGMA foreign_key_list("{table_name}")'
            ).fetchall()

            if foreign_keys:
                print("  Foreign keys:")

                for fk in foreign_keys:
                    print(
                        f"    {fk['from']} -> "
                        f"{fk['table']}.{fk['to']}"
                    )
            else:
                print("  Foreign keys: None")

        print("\n========== INSPECTION COMPLETE ==========")

    finally:
        connection.close()


if __name__ == "__main__":
    inspect_database()
