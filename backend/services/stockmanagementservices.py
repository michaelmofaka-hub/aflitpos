import math
from typing import Any

try:
    from ..database import database_client
    from .businessschema import ensure_business_schema
except ImportError:
    from database import database_client
    from services.businessschema import ensure_business_schema


def update_stock(
    *,
    user_id: int,
    stock_id: int,
    name: str,
    value: float,
    price: float,
) -> dict[str, int | str | float]:
    name = name.strip()
    if not name or not math.isfinite(value) or value < 0:
        raise ValueError("Provide a name and a finite, non-negative quantity.")
    if not math.isfinite(price) or price < 0:
        raise ValueError("Price must be finite and non-negative.")

    with database_client() as client:
        cursor = client.cursor()
        ensure_business_schema(cursor)
        cursor.execute(
            """
            UPDATE Stock SET name = ?, weight_kg = ?, price_ksh = ?
            WHERE stock_id = ? AND user_id = ?
            """,
            (name, value, price, stock_id, user_id),
        )
        if cursor.rowcount == 0:
            raise LookupError("Stock item was not found.")
        row = cursor.execute(
            """
            SELECT stock_id, name, weight_kg, price_ksh
            FROM Stock WHERE stock_id = ? AND user_id = ?
            """,
            (stock_id, user_id),
        ).fetchone()

    return {
        "stock_id": int(row[0]),
        "name": row[1],
        "value": float(row[2]),
        "price": float(row[3]),
    }


def delete_stock(*, user_id: int, stock_id: int) -> None:
    with database_client() as client:
        cursor = client.cursor()
        ensure_business_schema(cursor)
        referenced = cursor.execute(
            """
            SELECT 1 FROM Purchases
            WHERE user_id = ? AND stock_id = ?
            UNION ALL
            SELECT 1 FROM SaleItems AS items
            JOIN Sales AS sales ON sales.sale_id = items.sale_id
            WHERE sales.user_id = ? AND items.stock_id = ?
            LIMIT 1
            """,
            (user_id, stock_id, user_id, stock_id),
        ).fetchone()
        if referenced:
            raise ValueError("Stock with transaction history cannot be deleted.")
        cursor.execute(
            "DELETE FROM Stock WHERE stock_id = ? AND user_id = ?",
            (stock_id, user_id),
        )
        if cursor.rowcount == 0:
            raise LookupError("Stock item was not found.")


def get_stock_by_user(user_id: int) -> list[dict[str, Any]]:
    with database_client() as client:
        cursor = client.cursor()
        ensure_business_schema(cursor)
        rows = cursor.execute(
            """
            SELECT stock_id, name, weight_kg, price_ksh
            FROM Stock WHERE user_id = ?
            ORDER BY name COLLATE NOCASE, stock_id
            """,
            (user_id,),
        ).fetchall()
    return [
        {
            "stock_id": int(row[0]),
            "name": row[1],
            "value": float(row[2]),
            "price": float(row[3]),
        }
        for row in rows
    ]
