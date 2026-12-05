from collections import defaultdict
from datetime import date, timedelta
from typing import Any

try:
    from ..database import database_client
    from .businessschema import ensure_business_schema
    from .purchaseservices import list_purchases
    from .salesservices import list_sales
except ImportError:
    from database import database_client
    from services.businessschema import ensure_business_schema
    from services.purchaseservices import list_purchases
    from services.salesservices import list_sales


def dashboard_summary(user_id: int) -> dict[str, Any]:
    with database_client() as client:
        cursor = client.cursor()
        ensure_business_schema(cursor)
        sales = cursor.execute(
            "SELECT COUNT(*), COALESCE(SUM(total_ksh), 0) FROM Sales WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        stock = cursor.execute(
            """
            SELECT COUNT(*), COALESCE(SUM(weight_kg), 0)
            FROM Stock WHERE user_id = ? AND is_active = 1
            """,
            (user_id,),
        ).fetchone()

    recent = list_sales(user_id, limit=10)
    return {
        "sales_total": float(sales[1]),
        "sales_count": int(sales[0]),
        "products_count": int(stock[0]),
        "quantity_kg": float(stock[1]),
        "recent_sales": recent,
    }


def list_transactions(
    user_id: int,
    *,
    kind: str = "all",
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    if kind not in {"all", "sales", "purchases"}:
        raise ValueError("Transaction type must be all, sales, or purchases.")

    transactions: list[dict[str, Any]] = []
    if kind in {"all", "sales"}:
        for sale in list_sales(
            user_id,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
        ):
            transactions.append(
                {
                    "id": f"sale-{sale['sale_id']}",
                    "type": "sale",
                    "status": "paid",
                    "amount": sale["total"],
                    "paid": sale["amount_paid"],
                    "method": sale["payment_method"],
                    "created_at": sale["created_at"],
                    "items": sale["items"],
                }
            )

    if kind in {"all", "purchases"}:
        for purchase in list_purchases(user_id, limit=limit):
            purchase_date = str(purchase["created_at"])[:10]
            if start_date and purchase_date < start_date:
                continue
            if end_date and purchase_date > end_date:
                continue
            transactions.append(
                {
                    "id": f"purchase-{purchase['purchase_id']}",
                    "type": "purchase",
                    "status": "recorded",
                    "amount": purchase["total"],
                    "paid": purchase["total"],
                    "method": "Purchase",
                    "created_at": purchase["created_at"],
                    "items": [purchase],
                }
            )

    return sorted(
        transactions,
        key=lambda transaction: (transaction["created_at"], transaction["id"]),
        reverse=True,
    )[:limit]


def business_report(
    user_id: int,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    grouping: str = "day",
) -> dict[str, Any]:
    if grouping not in {"day", "week", "month"}:
        raise ValueError("Grouping must be day, week, or month.")
    if start_date and end_date and start_date > end_date:
        raise ValueError("Start date must be on or before end date.")

    sales = list_sales(
        user_id,
        start_date=start_date,
        end_date=end_date,
        limit=10_000,
    )
    revenue = sum(float(sale["total"]) for sale in sales)
    units = sum(
        float(item["quantity"])
        for sale in sales
        for item in sale["items"]
    )

    period_totals: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"revenue": 0.0, "sales": 0}
    )
    payment_totals: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"transactions": 0, "revenue": 0.0}
    )
    product_totals: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"units": 0.0, "revenue": 0.0}
    )

    for sale in sales:
        sale_date = date.fromisoformat(str(sale["created_at"])[:10])
        if grouping == "month":
            period_key = sale_date.strftime("%Y-%m")
            period_label = period_key
        elif grouping == "week":
            monday = sale_date - timedelta(days=sale_date.weekday())
            period_key = monday.isoformat()
            period_label = f"Week of {period_key}"
        else:
            period_key = sale_date.isoformat()
            period_label = period_key

        period = period_totals[period_key]
        period["label"] = period_label
        period["revenue"] += float(sale["total"])
        period["sales"] += 1

        payment = payment_totals[str(sale["payment_method"])]
        payment["transactions"] += 1
        payment["revenue"] += float(sale["total"])

        for item in sale["items"]:
            product = product_totals[str(item["name"])]
            product["units"] += float(item["quantity"])
            product["revenue"] += float(item["total"])

    return {
        "summary": {
            "revenue": revenue,
            "transactions": len(sales),
            "average_sale": revenue / len(sales) if sales else 0.0,
            "units_sold": units,
        },
        "trend": sorted(
            period_totals.values(),
            key=lambda period: period["label"],
        ),
        "payment_methods": sorted(
            [
                {"method": method, **values}
                for method, values in payment_totals.items()
            ],
            key=lambda method: method["revenue"],
            reverse=True,
        ),
        "products": sorted(
            [
                {"name": name, **values}
                for name, values in product_totals.items()
            ],
            key=lambda product: product["revenue"],
            reverse=True,
        ),
    }
