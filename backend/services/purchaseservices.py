import math
from typing import Any

try:
    from ..database import database_client, using_postgres
    from .businessschema import ensure_business_schema
except ImportError:
    from database import database_client, using_postgres
    from services.businessschema import ensure_business_schema


def create_purchase(
    *,
    user_id: int,
    client_id: str,
    stock_id: int,
    supplier: str,
    quantity: float,
    unit_cost: float,
) -> dict[str, Any]:
    if not client_id.strip():
        raise ValueError("A client_id is required.")
    if not math.isfinite(quantity) or quantity <= 0:
        raise ValueError("Purchase quantity must be finite and greater than zero.")
    if not math.isfinite(unit_cost) or unit_cost < 0:
        raise ValueError("Unit cost must be finite and non-negative.")

    with database_client() as client:
        cursor = client.cursor()
        ensure_business_schema(cursor)
        client.commit()  # Commit schema upgrades before opening the write transaction.
        cursor.execute("BEGIN IMMEDIATE")
        existing = cursor.execute(
            """
            SELECT purchase_id, stock_id, supplier, quantity_kg, unit_cost_ksh,
                   total_ksh, created_at
            FROM Purchases WHERE user_id = ? AND client_id = ?
            """,
            (user_id, client_id),
        ).fetchone()
        if existing:
            saved = _purchase_record(existing)
            same_request = (
                int(saved["stock_id"]) == int(stock_id)
                and saved["supplier"] == supplier.strip()
                and math.isclose(float(saved["quantity"]), quantity, rel_tol=0, abs_tol=1e-8)
                and math.isclose(float(saved["unit_cost"]), unit_cost, rel_tol=0, abs_tol=1e-8)
            )
            if not same_request:
                raise ValueError(
                    "This client_id was already used for a different purchase. "
                    "Use a new client_id for a new transaction."
                )
            return saved

        stock_query = """
            SELECT weight_kg FROM Stock
            WHERE stock_id = ? AND user_id = ? AND is_active = 1
        """
        if using_postgres():
            stock_query += " FOR UPDATE"
        before_row = cursor.execute(
            stock_query,
            (stock_id, user_id),
        ).fetchone()
        if before_row is None:
            raise LookupError("Stock item was not found.")
        quantity_before = float(before_row[0])
        quantity_after = quantity_before + quantity
        cursor.execute(
            """
            UPDATE Stock SET weight_kg = ?
            WHERE stock_id = ? AND user_id = ? AND is_active = 1
            """,
            (quantity_after, stock_id, user_id),
        )
        if cursor.rowcount != 1:
            raise LookupError("Stock item was not found.")

        total = round(quantity * unit_cost, 2)
        cursor.execute(
            """
            INSERT INTO Purchases(
                user_id, client_id, stock_id, supplier, quantity_kg,
                unit_cost_ksh, total_ksh
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                client_id,
                stock_id,
                supplier.strip(),
                quantity,
                unit_cost,
                total,
            ),
        )
        purchase_id = int(cursor.lastrowid)
        cursor.execute(
            """
            INSERT INTO StockMovements(
                user_id, stock_id, movement_type, quantity_delta,
                quantity_before, quantity_after, reference_type, reference_id, notes
            ) VALUES (?, ?, 'stock_in', ?, ?, ?, 'purchase', ?, 'Stock added by recorded purchase')
            """,
            (user_id, stock_id, quantity, quantity_before, quantity_after, str(purchase_id)),
        )
        record = cursor.execute(
            """
            SELECT purchase_id, stock_id, supplier, quantity_kg, unit_cost_ksh,
                   total_ksh, created_at
            FROM Purchases WHERE purchase_id = ?
            """,
            (purchase_id,),
        ).fetchone()
        return _purchase_record(record)


def _purchase_record(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "purchase_id": int(row[0]),
        "stock_id": int(row[1]),
        "supplier": row[2],
        "quantity": float(row[3]),
        "unit_cost": float(row[4]),
        "total": float(row[5]),
        "created_at": row[6],
        "type": "purchase",
    }


def list_purchases(user_id: int, limit: int = 500) -> list[dict[str, Any]]:
    with database_client() as client:
        cursor = client.cursor()
        ensure_business_schema(cursor)
        rows = cursor.execute(
            """
            SELECT purchase_id, stock_id, supplier, quantity_kg, unit_cost_ksh,
                   total_ksh, created_at
            FROM Purchases WHERE user_id = ?
            ORDER BY created_at DESC, purchase_id DESC LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()
    return [_purchase_record(row) for row in rows]
