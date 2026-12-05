import math
from typing import Any

try:
    from ..database import database_client, using_postgres
    from .businessschema import ensure_business_schema
except ImportError:
    from database import database_client, using_postgres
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
        stock_query = """
            SELECT weight_kg FROM Stock
            WHERE stock_id = ? AND user_id = ? AND is_active = 1
        """
        if using_postgres():
            stock_query += " FOR UPDATE"
        previous = cursor.execute(stock_query, (stock_id, user_id)).fetchone()
        if previous is None:
            raise LookupError("Stock item was not found.")
        quantity_before = float(previous[0])
        cursor.execute(
            """
            UPDATE Stock SET name = ?, weight_kg = ?, price_ksh = ?
            WHERE stock_id = ? AND user_id = ? AND is_active = 1
            """,
            (name, value, price, stock_id, user_id),
        )
        quantity_delta = value - quantity_before
        if abs(quantity_delta) > 1e-9:
            movement_type = "adjustment_in" if quantity_delta > 0 else "adjustment_out"
            cursor.execute(
                """
                INSERT INTO StockMovements(
                    user_id, stock_id, movement_type, quantity_delta,
                    quantity_before, quantity_after, reference_type, notes
                ) VALUES (?, ?, ?, ?, ?, ?, 'manual_adjustment', 'Quantity edited in stock management')
                """,
                (user_id, stock_id, movement_type, quantity_delta, quantity_before, value),
            )
        row = cursor.execute(
            """
            SELECT stock_id, name, weight_kg, price_ksh
            FROM Stock WHERE stock_id = ? AND user_id = ? AND is_active = 1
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
        # Archive rather than physically delete so existing sale and purchase
        # foreign keys and the full audit trail remain intact.
        stock_query = """
            SELECT weight_kg FROM Stock
            WHERE stock_id = ? AND user_id = ? AND is_active = 1
        """
        if using_postgres():
            stock_query += " FOR UPDATE"
        current = cursor.execute(stock_query, (stock_id, user_id)).fetchone()
        if current is None:
            raise LookupError("Stock item was not found.")
        quantity = float(current[0])
        cursor.execute(
            """
            UPDATE Stock SET is_active = 0
            WHERE stock_id = ? AND user_id = ? AND is_active = 1
            """,
            (stock_id, user_id),
        )
        cursor.execute(
            """
            INSERT INTO StockMovements(
                user_id, stock_id, movement_type, quantity_delta,
                quantity_before, quantity_after, reference_type, notes
            ) VALUES (?, ?, 'archived', 0, ?, ?, 'stock_archive', 'Stock item archived; transaction history retained')
            """,
            (user_id, stock_id, quantity, quantity),
        )


def get_stock_by_user(user_id: int) -> list[dict[str, Any]]:
    with database_client() as client:
        cursor = client.cursor()
        ensure_business_schema(cursor)
        rows = cursor.execute(
            """
            SELECT stock_id, name, weight_kg, price_ksh
            FROM Stock WHERE user_id = ? AND is_active = 1
            ORDER BY LOWER(name), stock_id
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


def list_stock_movements(
    *,
    user_id: int,
    stock_id: int | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    with database_client() as client:
        cursor = client.cursor()
        ensure_business_schema(cursor)
        query = """
            SELECT movement.movement_id, movement.stock_id, stock.name,
                   movement.movement_type, movement.quantity_delta,
                   movement.quantity_before, movement.quantity_after,
                   movement.reference_type, movement.reference_id,
                   movement.notes, movement.created_at
            FROM StockMovements AS movement
            JOIN Stock AS stock
              ON stock.stock_id = movement.stock_id
             AND stock.user_id = movement.user_id
            WHERE movement.user_id = ?
        """
        parameters: list[Any] = [user_id]
        if stock_id is not None:
            query += " AND movement.stock_id = ?"
            parameters.append(stock_id)
        query += " ORDER BY movement.created_at DESC, movement.movement_id DESC LIMIT ?"
        parameters.append(limit)
        rows = cursor.execute(query, parameters).fetchall()
    return [
        {
            "movement_id": int(row[0]),
            "stock_id": int(row[1]),
            "stock_name": row[2],
            "movement_type": row[3],
            "quantity_delta": float(row[4]),
            "quantity_before": float(row[5]),
            "quantity_after": float(row[6]),
            "reference_type": row[7],
            "reference_id": row[8],
            "notes": row[9],
            "created_at": row[10],
        }
        for row in rows
    ]
