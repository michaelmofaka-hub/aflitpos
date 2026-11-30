import math
import sqlite3

try:
    from ..database import database_client
    from .businessschema import ensure_business_schema
except ImportError:
    from database import database_client
    from services.businessschema import ensure_business_schema


def _ensure_stock_table(cursor: sqlite3.Cursor) -> None:
    ensure_business_schema(cursor)


def create_stock(
    name: str,
    value: float,
    price: float,
    user_id: int,
    client_id: str | None = None,
) -> dict[str, int | str | float]:
    name = name.strip()
    if not name:
        raise ValueError("Stock name cannot be empty")
    if not math.isfinite(value):
        raise ValueError("Stock quantity must be a finite number")
    if value <= 0:
        raise ValueError("Stock quantity must be greater than zero")
    if not math.isfinite(price):
        raise ValueError("Price must be a finite number")
    if price < 0:
        raise ValueError("Price cannot be negative")

    with database_client() as client:
        cursor = client.cursor()
        _ensure_stock_table(cursor)
        if client_id:
            existing = cursor.execute(
                """
                SELECT stock_id, name, weight_kg, price_ksh
                FROM Stock WHERE user_id = ? AND client_id = ?
                """,
                (user_id, client_id),
            ).fetchone()
            if existing:
                return {
                    "stock_id": int(existing[0]),
                    "user_id": user_id,
                    "name": existing[1],
                    "value": float(existing[2]),
                    "price": float(existing[3]),
                }
        cursor.execute(
            """
            INSERT INTO Stock(user_id, name, weight_kg, price_ksh, client_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, name, value, price, client_id),
        )
        stock_id = int(cursor.lastrowid)
        cursor.execute(
            """
            INSERT INTO StockMovements(
                user_id, stock_id, movement_type, quantity_delta,
                quantity_before, quantity_after, reference_type, notes
            ) VALUES (?, ?, 'stock_in', ?, 0, ?, 'stock_creation', 'Initial stock added')
            """,
            (user_id, stock_id, value, value),
        )

    return {
        "stock_id": stock_id,
        "user_id": user_id,
        "name": name,
        "value": value,
        "price": price,
    }


def list_stock(user_id: int) -> list[dict[str, int | str | float]]:
    with database_client() as client:
        cursor = client.cursor()
        _ensure_stock_table(cursor)
        rows = cursor.execute(
            """
            SELECT stock_id, user_id, name, weight_kg, price_ksh
            FROM Stock
            WHERE user_id = ? AND is_active = 1
            ORDER BY stock_id DESC
            """,
            (user_id,),
        ).fetchall()

    return [
        {
            "stock_id": int(row[0]),
            "user_id": int(row[1]),
            "name": row[2],
            "value": float(row[3]),
            "price": float(row[4]),
        }
        for row in rows
    ]
