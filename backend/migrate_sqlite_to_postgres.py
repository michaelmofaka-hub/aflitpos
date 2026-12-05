"""One-time, verified copy of an existing SQLite POS database into PostgreSQL.

Run with:
    DATABASE_URL='postgresql://...' python -m backend.migrate_sqlite_to_postgres /path/to/pos.db

Stop the live backend before taking the SQLite backup used as the source.
The destination must be empty; this script never overwrites existing records.
"""
import argparse
import sqlite3
from pathlib import Path

import psycopg

from backend.database import DATABASE_URL
from backend.services.businessschema import ensure_business_schema
from backend.services.users import _ensure_sessions_table, _ensure_users_table


TABLES = (
    ("Users", "users", "user_id"),
    ("UserSessions", "usersessions", "session_id"),
    ("Stock", "stock", "stock_id"),
    ("Sales", "sales", "sale_id"),
    ("SaleItems", "saleitems", "sale_item_id"),
    ("Purchases", "purchases", "purchase_id"),
    ("ShopSettings", "shopsettings", None),
    ("StockMovements", "stockmovements", "movement_id"),
)


def _source_table_exists(source: sqlite3.Connection, table: str) -> bool:
    return source.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND lower(name) = lower(?)",
        (table,),
    ).fetchone() is not None


def migrate(source_path: Path) -> dict[str, int]:
    if not DATABASE_URL:
        raise RuntimeError("Set DATABASE_URL to the destination PostgreSQL connection string.")
    if not source_path.is_file():
        raise FileNotFoundError(f"SQLite source database does not exist: {source_path}")

    source = sqlite3.connect(f"file:{source_path.resolve()}?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    copied: dict[str, int] = {}

    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=10) as destination:
            with destination.cursor() as cursor:
                # Refuse to merge into a database that already contains business data.
                for _, target_table, _ in TABLES:
                    cursor.execute("SELECT to_regclass(%s)", (target_table,))
                    if cursor.fetchone()[0] is not None:
                        cursor.execute(f"SELECT COUNT(*) FROM {target_table}")
                        if int(cursor.fetchone()[0]) > 0:
                            raise RuntimeError(
                                f"Destination table {target_table} is not empty; "
                                "migration stopped without changing existing records."
                            )

                _ensure_users_table(cursor)
                _ensure_sessions_table(cursor)
                ensure_business_schema(cursor)

                for source_table, target_table, _ in TABLES:
                    if not _source_table_exists(source, source_table):
                        copied[source_table] = 0
                        continue

                    source_rows = source.execute(
                        f'SELECT * FROM "{source_table}"'
                    ).fetchall()
                    source_columns = [column[1] for column in source.execute(
                        f'PRAGMA table_info("{source_table}")'
                    ).fetchall()]

                    cursor.execute(f"SELECT * FROM {target_table} LIMIT 0")
                    target_columns = [column.name for column in cursor.description]
                    columns = [name for name in source_columns if name.lower() in target_columns]
                    if source_rows and not columns:
                        raise RuntimeError(
                            f"No compatible columns found while copying {source_table}."
                        )

                    if source_rows:
                        column_sql = ", ".join(columns)
                        placeholders = ", ".join(["%s"] * len(columns))
                        insert_sql = (
                            f"INSERT INTO {target_table} ({column_sql}) "
                            f"VALUES ({placeholders})"
                        )
                        values = [
                            tuple(row[name] for name in columns)
                            for row in source_rows
                        ]
                        cursor.executemany(insert_sql, values)

                    cursor.execute(f"SELECT COUNT(*) FROM {target_table}")
                    destination_count = int(cursor.fetchone()[0])
                    if destination_count != len(source_rows):
                        raise RuntimeError(
                            f"Row-count verification failed for {source_table}: "
                            f"source={len(source_rows)}, destination={destination_count}."
                        )
                    copied[source_table] = len(source_rows)

                # Restore generated-ID sequences so new records continue above
                # the IDs copied from SQLite.
                for _, target_table, id_column in TABLES:
                    if id_column is None:
                        continue
                    cursor.execute(f"SELECT MAX({id_column}) FROM {target_table}")
                    maximum = cursor.fetchone()[0]
                    if maximum is not None:
                        cursor.execute(
                            "SELECT setval(pg_get_serial_sequence(%s, %s), %s, true)",
                            (target_table, id_column, int(maximum)),
                        )

                # Add opening-balance movements only for legacy stock rows that
                # did not have a movement history in the source database.
                ensure_business_schema(cursor)

        return copied
    finally:
        source.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Copy AflitPOS SQLite data to PostgreSQL.")
    parser.add_argument("source", type=Path, help="Path to a consistent SQLite backup file.")
    args = parser.parse_args()
    counts = migrate(args.source)
    print("Migration completed and row counts verified:")
    for table, count in counts.items():
        print(f"  {table}: {count}")


if __name__ == "__main__":
    main()
