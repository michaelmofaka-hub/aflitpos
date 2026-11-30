import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Generator


# Keep the existing database location to avoid silently switching or losing
# the deployed POS database. Configure a persistent disk before changing it.
DATABASE_PATH = Path(__file__).resolve().parent / "pos.db"


@contextmanager
def database_client() -> Generator[sqlite3.Connection, None, None]:
    client = sqlite3.connect(DATABASE_PATH, timeout=30)
    try:
        client.execute("PRAGMA foreign_keys = ON")
        client.execute("PRAGMA busy_timeout = 30000")
        client.execute("PRAGMA journal_mode = WAL")
        yield client
        client.commit()
    except Exception:
        client.rollback()
        raise
    finally:
        client.close()
