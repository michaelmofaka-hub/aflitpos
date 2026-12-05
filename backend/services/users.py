import hashlib
import hmac
import secrets
import sqlite3
import time
from typing import Any

from fastapi import Header, HTTPException, status

try:
    from ..database import database_client, using_postgres
except ImportError:
    from database import database_client, using_postgres


PBKDF2_ITERATIONS = 600_000
SESSION_TTL_SECONDS = 8 * 60 * 60
INVALID_CREDENTIALS = "Invalid email or password"


def _ensure_users_table(cursor) -> None:
    if using_postgres():
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS Users(
                user_id BIGSERIAL PRIMARY KEY,
                name TEXT NOT NULL,
                password TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE
            )
        """)
    else:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS Users(
                user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                password TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE
            )
        """)


def _ensure_sessions_table(cursor) -> None:
    _ensure_users_table(cursor)
    if using_postgres():
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS UserSessions(
                session_id BIGSERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES Users(user_id) ON DELETE CASCADE,
                token_hash TEXT NOT NULL UNIQUE,
                expires_at BIGINT NOT NULL
            )
        """)
    else:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS UserSessions(
                session_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                expires_at INTEGER NOT NULL,
                FOREIGN KEY(user_id) REFERENCES Users(user_id)
            )
        """)


def _create_session(user_id: int) -> tuple[str, int]:
    token = secrets.token_urlsafe(32)
    expires_at = int(time.time()) + SESSION_TTL_SECONDS
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()

    with database_client() as client:
        cursor = client.cursor()
        _ensure_sessions_table(cursor)
        cursor.execute(
            "DELETE FROM UserSessions WHERE expires_at <= ?",
            (int(time.time()),),
        )
        cursor.execute(
            """
            INSERT INTO UserSessions(user_id, token_hash, expires_at)
            VALUES (?, ?, ?)
            """,
            (user_id, token_hash, expires_at),
        )

    return token, expires_at


def _get_bearer_token(authorization: str | None) -> str:
    if authorization is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    scheme, separator, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not separator or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token.strip()


def get_id(authorization: str | None = Header(default=None)) -> int:
    token = _get_bearer_token(authorization)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = int(time.time())

    with database_client() as client:
        cursor = client.cursor()
        _ensure_sessions_table(cursor)
        row = cursor.execute(
            """
            SELECT user_id
            FROM UserSessions
            WHERE token_hash = ? AND expires_at > ?
            """,
            (token_hash, now),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return int(row[0])


def revoke_session(authorization: str | None) -> None:
    token = _get_bearer_token(authorization)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with database_client() as client:
        cursor = client.cursor()
        _ensure_sessions_table(cursor)
        cursor.execute(
            "DELETE FROM UserSessions WHERE token_hash = ?",
            (token_hash,),
        )
        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired authentication token",
                headers={"WWW-Authenticate": "Bearer"},
            )


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("ascii"),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${password_hash}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iterations_text, salt, expected_hash = stored_hash.split("$")
        iterations = int(iterations_text)
        if (
            algorithm != "pbkdf2_sha256"
            or iterations != PBKDF2_ITERATIONS
            or len(salt) != 32
            or len(expected_hash) != 64
        ):
            return False
        bytes.fromhex(salt)
        bytes.fromhex(expected_hash)

        actual_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("ascii"),
            iterations,
        ).hex()
    except (AttributeError, UnicodeEncodeError, ValueError):
        return False

    return hmac.compare_digest(actual_hash, expected_hash)


def create_user(name: str, password: str, email: str) -> dict[str, Any]:
    name = name.strip()
    email = email.strip().lower()

    if not name:
        raise ValueError("Name cannot be empty")
    if not 8 <= len(password) <= 128:
        raise ValueError("Password must contain between 8 and 128 characters")
    if email.count("@") != 1 or "." not in email.rsplit("@", 1)[1]:
        raise ValueError("Invalid email address")

    with database_client() as client:
        cursor = client.cursor()
        _ensure_users_table(cursor)

        existing = cursor.execute(
            "SELECT user_id FROM Users WHERE email = ?",
            (email,),
        ).fetchone()
        if existing:
            raise ValueError("A user with this email already exists")

        try:
            cursor.execute(
                "INSERT INTO Users(name, password, email) VALUES(?, ?, ?)",
                (name, hash_password(password), email),
            )
        except Exception as exc:
            if isinstance(exc, sqlite3.IntegrityError) or exc.__class__.__name__ == "UniqueViolation":
                raise ValueError("A user with this email already exists") from exc
            raise
        user_id = cursor.lastrowid
        client.commit()

    return {
        "user_id": user_id,
        "name": name,
        "email": email,
    }


_DUMMY_PASSWORD_HASH = hash_password("not-a-real-user-password")


def login_user(email: str, password: str) -> dict[str, Any]:
    email = email.strip().lower()
    with database_client() as client:
        cursor = client.cursor()
        _ensure_users_table(cursor)
        row = cursor.execute(
            "SELECT user_id, name, password, email FROM Users WHERE email = ?",
            (email,),
        ).fetchone()

    if row is None:
        verify_password(password, _DUMMY_PASSWORD_HASH)
        raise ValueError(INVALID_CREDENTIALS)

    if not verify_password(password, row[2]):
        raise ValueError(INVALID_CREDENTIALS)

    access_token, expires_at = _create_session(int(row[0]))
    return {
        "user_id": int(row[0]),
        "name": row[1],
        "email": row[3],
        "access_token": access_token,
        "token_type": "bearer",
        "expires_at": expires_at,
    }