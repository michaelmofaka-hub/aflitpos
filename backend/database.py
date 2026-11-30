import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Generator


DATABASE_PATH = Path(__file__).resolve().parent / "pos.db"


@contextmanager
def database_client() -> Generator[sqlite3.Connection, None, None]:
    client = sqlite3.connect(DATABASE_PATH)
    try:
        client.execute("PRAGMA foreign_keys = ON")
        yield client
        client.commit()
    except Exception:
        client.rollback()
        raise
    finally:
        client.close()