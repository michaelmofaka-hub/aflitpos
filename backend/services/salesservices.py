import math
import sqlite3
from typing import Any

try:
    from ..database import database_client, using_postgres
    from .businessschema import ensure_business_schema
except ImportError:
    from database import database_client, using_postgres
    from services.businessschema import ensure_business_schema


def _sale_details(cursor: sqlite3.Cursor, sale_id: int) -> dict[str, Any]:
    sale = cursor.execute(
        """
        SELECT sale_id, client_id, payment_method, total_ksh, amount_paid_ksh, created_at
        FROM Sales WHERE sale_id = ?
        """,
        (sale_id,),
    ).fetchone()
    items = cursor.execute(
        """
        SELECT stock_id, name, quantity_kg, unit_price_ksh, line_total_ksh
        FROM SaleItems WHERE sale_id = ? ORDER BY sale_item_id
        """,
        (sale_id,),
    ).fetchall()
    return {
        "sale_id": int(sale[0]),
        "client_id": sale[1],
        "payment_method": sale[2],
        "total": float(sale[3]),
        "amount_paid": float(sale[4]),
        "change": float(sale[4] - sale[3]),
        "created_at": sale[5],
        "items": [
            {
                "stock_id": int(item[0]),
                "name": item[1],
                "quantity": float(item[2]),
                "unit_price": float(item[3]),
                "total": float(item[4]),
            }
            for item in items
        ],
    }


def create_cash_sale(
    *,
    user_id: int,
    client_id: str,
    items: list[dict[str, Any]],
    amount_paid: float,
) -> dict[str, Any]:
    if not client_id.strip():
        raise ValueError("A client_id is required.")
    if not items:
        raise ValueError("At least one sale item is required.")
    if not math.isfinite(amount_paid) or amount_paid < 0:
        raise ValueError("Amount paid must be a finite, non-negative number.")

    with database_client() as client:
        cursor = client.cursor()
        ensure_business_schema(cursor)
        client.commit()  # Commit schema upgrades before opening the write transaction.
        cursor.execute("BEGIN IMMEDIATE")

        existing = cursor.execute(
            "SELECT sale_id FROM Sales WHERE user_id = ? AND client_id = ?",
            (user_id, client_id),
        ).fetchone()
        if existing:
            saved = _sale_details(cursor, int(existing[0]))
            requested_items = [
                (int(item["stock_id"]), round(float(item["quantity"]), 8),
                 round(float(item["unit_price"]), 8))
                for item in items
            ]
            saved_items = [
                (int(item["stock_id"]), round(float(item["quantity"]), 8),
                 round(float(item["unit_price"]), 8))
                for item in saved["items"]
            ]
            if requested_items != saved_items or not math.isclose(
                float(saved["amount_paid"]), amount_paid, rel_tol=0, abs_tol=0.005
            ):
                raise ValueError(
                    "This client_id was already used for a different sale. "
                    "Use a new client_id for a new transaction."
                )
            return saved

        sale_lines: list[tuple[int, str, float, float, float]] = []
        total = 0.0
        for item in items:
            stock_id = int(item["stock_id"])
            quantity = float(item["quantity"])
            unit_price = float(item["unit_price"])
            if not math.isfinite(quantity) or quantity <= 0:
                raise ValueError("Sale quantities must be finite and greater than zero.")
            if not math.isfinite(unit_price) or unit_price < 0:
                raise ValueError("Sale prices must be finite and non-negative.")

            stock_query = """
                SELECT name, weight_kg FROM Stock
                WHERE stock_id = ? AND user_id = ? AND is_active = 1
            """
            if using_postgres():
                stock_query += " FOR UPDATE"
            stock = cursor.execute(stock_query, (stock_id, user_id)).fetchone()
            if stock is None:
                raise ValueError(f"Stock item {stock_id} was not found.")
            if quantity > float(stock[1]):
                raise ValueError(f"Not enough stock for {stock[0]}.")

            line_total = round(quantity * unit_price, 2)
            total += line_total
            sale_lines.append((stock_id, str(stock[0]), quantity, unit_price, line_total))

        total = round(total, 2)
        if amount_paid < total:
            raise ValueError("Amount paid is less than the sale total.")

        cursor.execute(
            """
            INSERT INTO Sales(user_id, client_id, payment_method, total_ksh, amount_paid_ksh)
            VALUES (?, ?, 'Cash', ?, ?)
            """,
            (user_id, client_id, total, amount_paid),
        )
        sale_id = int(cursor.lastrowid)

        for stock_id, name, quantity, unit_price, line_total in sale_lines:
            before_row = cursor.execute(
                """
                SELECT weight_kg FROM Stock
                WHERE stock_id = ? AND user_id = ? AND is_active = 1
                """,
                (stock_id, user_id),
            ).fetchone()
            if before_row is None or float(before_row[0]) < quantity:
                raise ValueError(f"Not enough stock for {name}.")
            quantity_before = float(before_row[0])
            quantity_after = quantity_before - quantity
            cursor.execute(
                """
                UPDATE Stock SET weight_kg = ?
                WHERE stock_id = ? AND user_id = ? AND is_active = 1 AND weight_kg >= ?
                """,
                (quantity_after, stock_id, user_id, quantity),
            )
            if cursor.rowcount != 1:
                raise ValueError(f"Not enough stock for {name}.")
            cursor.execute(
                """
                INSERT INTO SaleItems(
                    sale_id, stock_id, name, quantity_kg, unit_price_ksh, line_total_ksh
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (sale_id, stock_id, name, quantity, unit_price, line_total),
            )
            cursor.execute(
                """
                INSERT INTO StockMovements(
                    user_id, stock_id, movement_type, quantity_delta,
                    quantity_before, quantity_after, reference_type, reference_id, notes
                ) VALUES (?, ?, 'sale_out', ?, ?, ?, 'sale', ?, 'Stock deducted by completed cash sale')
                """,
                (user_id, stock_id, -quantity, quantity_before, quantity_after, str(sale_id)),
            )

        return _sale_details(cursor, sale_id)


def list_sales(
    user_id: int,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    with database_client() as client:
        cursor = client.cursor()
        ensure_business_schema(cursor)
        query = "SELECT sale_id FROM Sales WHERE user_id = ?"
        parameters: list[Any] = [user_id]
        if start_date:
            query += " AND created_at::date >= ?::date" if using_postgres() else " AND substr(created_at, 1, 10) >= ?"
            parameters.append(start_date)
        if end_date:
            query += " AND created_at::date <= ?::date" if using_postgres() else " AND substr(created_at, 1, 10) <= ?"
            parameters.append(end_date)
        query += " ORDER BY created_at DESC, sale_id DESC LIMIT ?"
        parameters.append(limit)
        sale_ids = [
            int(row[0]) for row in cursor.execute(query, parameters).fetchall()
        ]
        return [_sale_details(cursor, sale_id) for sale_id in sale_ids]
