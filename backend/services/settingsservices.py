try:
    from ..database import database_client
    from .businessschema import ensure_business_schema
except ImportError:
    from database import database_client
    from services.businessschema import ensure_business_schema


def get_settings(user_id: int) -> dict[str, str]:
    with database_client() as client:
        cursor = client.cursor()
        ensure_business_schema(cursor)
        row = cursor.execute(
            """
            SELECT shop_name, location, phone, email, report_group
            FROM ShopSettings WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()
    if row is None:
        return {
            "shop_name": "",
            "location": "",
            "phone": "",
            "email": "",
            "report_group": "day",
        }
    return {
        "shop_name": row[0],
        "location": row[1],
        "phone": row[2],
        "email": row[3],
        "report_group": row[4],
    }


def save_settings(
    *,
    user_id: int,
    shop_name: str,
    location: str,
    phone: str,
    email: str,
    report_group: str,
) -> dict[str, str]:
    shop_name = shop_name.strip()
    if not shop_name:
        raise ValueError("Business name cannot be empty.")
    if report_group not in {"day", "week", "month"}:
        raise ValueError("Report grouping must be day, week, or month.")
    email = email.strip()
    if email and (email.count("@") != 1 or "." not in email.rsplit("@", 1)[1]):
        raise ValueError("Email address is invalid.")

    with database_client() as client:
        cursor = client.cursor()
        ensure_business_schema(cursor)
        cursor.execute(
            """
            INSERT INTO ShopSettings(user_id, shop_name, location, phone, email, report_group)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                shop_name = excluded.shop_name,
                location = excluded.location,
                phone = excluded.phone,
                email = excluded.email,
                report_group = excluded.report_group
            """,
            (user_id, shop_name, location.strip(), phone.strip(), email, report_group),
        )
    return get_settings(user_id)
