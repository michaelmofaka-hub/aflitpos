import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator


DEFAULT_DATABASE_PATH = Path(__file__).resolve().parent / "pos.db"
DATABASE_PATH = Path(
    os.environ.get("POS_DATABASE_PATH", str(DEFAULT_DATABASE_PATH))
).expanduser()
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()


def using_postgres() -> bool:
    return bool(DATABASE_URL)


class PostgresCursor:
    """Small DB-API compatibility layer for the existing qmark-based services."""

    def __init__(self, cursor: Any) -> None:
        self._cursor = cursor

    @staticmethod
    def _sql(statement: str) -> str:
        statement = statement.replace("BEGIN IMMEDIATE", "BEGIN")
        return statement.replace("?", "%s")

    def execute(self, statement: str, parameters: Any = None) -> "PostgresCursor":
        if parameters is None:
            self._cursor.execute(self._sql(statement))
        else:
            self._cursor.execute(self._sql(statement), parameters)
        return self

    def fetchone(self) -> Any:
        return self._cursor.fetchone()

    def fetchall(self) -> list[Any]:
        return self._cursor.fetchall()

    @property
    def rowcount(self) -> int:
        return self._cursor.rowcount

    @property
    def lastrowid(self) -> int | None:
        # PostgreSQL sequences provide the same generated identifier needed by
        # the existing service layer, without relying on SQLite's lastrowid.
        self._cursor.execute("SELECT LASTVAL()")
        row = self._cursor.fetchone()
        return int(row[0]) if row else None


class PostgresConnection:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def cursor(self) -> PostgresCursor:
        return PostgresCursor(self._connection.cursor())

    def commit(self) -> None:
        self._connection.commit()

    def rollback(self) -> None:
        self._connection.rollback()

    def close(self) -> None:
        self._connection.close()


@contextmanager
def database_client() -> Generator[Any, None, None]:
    if using_postgres():
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL is configured but psycopg is not installed. "
                "Install backend/requirements.txt."
            ) from exc

        raw_connection = psycopg.connect(DATABASE_URL, connect_timeout=10)
        client = PostgresConnection(raw_connection)
    else:
        DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
        client = sqlite3.connect(DATABASE_PATH, timeout=30)
        client.execute("PRAGMA foreign_keys = ON")
        client.execute("PRAGMA busy_timeout = 30000")
        client.execute("PRAGMA journal_mode = WAL")

    try:
        yield client
        client.commit()
    except Exception:
        client.rollback()
        raise
    finally:
        client.close()
