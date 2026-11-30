import sqlite3


def ensure_business_schema(cursor: sqlite3.Cursor) -> None:
    stock_schema = cursor.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'Stock'"
    ).fetchone()
    if stock_schema is None:
        _create_stock_table(cursor)
    elif "weight_kg>0" in str(stock_schema[0]).replace(" ", "").lower():
        _migrate_stock_quantity_check(cursor)

    stock_columns = {
        row[1] for row in cursor.execute("PRAGMA table_info(Stock)").fetchall()
    }
    if "client_id" not in stock_columns:
        cursor.execute("ALTER TABLE Stock ADD COLUMN client_id TEXT")
    cursor.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_stock_user_client
        ON Stock(user_id, client_id)
        WHERE client_id IS NOT NULL
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS Sales(
            sale_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            client_id TEXT NOT NULL,
            payment_method TEXT NOT NULL CHECK(payment_method = 'Cash'),
            total_ksh REAL NOT NULL CHECK(total_ksh >= 0),
            amount_paid_ksh REAL NOT NULL CHECK(amount_paid_ksh >= total_ksh),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, client_id),
            FOREIGN KEY(user_id) REFERENCES Users(user_id)
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS SaleItems(
            sale_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id INTEGER NOT NULL,
            stock_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            quantity_kg REAL NOT NULL CHECK(quantity_kg > 0),
            unit_price_ksh REAL NOT NULL CHECK(unit_price_ksh >= 0),
            line_total_ksh REAL NOT NULL CHECK(line_total_ksh >= 0),
            FOREIGN KEY(sale_id) REFERENCES Sales(sale_id) ON DELETE CASCADE,
            FOREIGN KEY(stock_id) REFERENCES Stock(stock_id) ON DELETE RESTRICT
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS Purchases(
            purchase_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            client_id TEXT NOT NULL,
            stock_id INTEGER NOT NULL,
            supplier TEXT NOT NULL DEFAULT '',
            quantity_kg REAL NOT NULL CHECK(quantity_kg > 0),
            unit_cost_ksh REAL NOT NULL CHECK(unit_cost_ksh >= 0),
            total_ksh REAL NOT NULL CHECK(total_ksh >= 0),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, client_id),
            FOREIGN KEY(user_id) REFERENCES Users(user_id),
            FOREIGN KEY(stock_id) REFERENCES Stock(stock_id) ON DELETE RESTRICT
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS ShopSettings(
            user_id INTEGER PRIMARY KEY,
            shop_name TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL DEFAULT '',
            report_group TEXT NOT NULL DEFAULT 'day'
                CHECK(report_group IN ('day', 'week', 'month')),
            FOREIGN KEY(user_id) REFERENCES Users(user_id)
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_sales_user_created ON Sales(user_id, created_at)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_purchases_user_created ON Purchases(user_id, created_at)"
    )


def _create_stock_table(cursor: sqlite3.Cursor) -> None:
    cursor.execute(
        """
        CREATE TABLE Stock(
            stock_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            weight_kg REAL NOT NULL CHECK(weight_kg >= 0),
            price_ksh REAL NOT NULL CHECK(price_ksh >= 0),
            client_id TEXT,
            FOREIGN KEY(user_id) REFERENCES Users(user_id)
        )
        """
    )


def _migrate_stock_quantity_check(cursor: sqlite3.Cursor) -> None:
    columns = {
        row[1] for row in cursor.execute("PRAGMA table_info(Stock)").fetchall()
    }
    client_id_sql = "client_id" if "client_id" in columns else "NULL"

    cursor.execute("PRAGMA foreign_keys = OFF")
    cursor.execute("ALTER TABLE Stock RENAME TO Stock_positive_quantity_legacy")
    _create_stock_table(cursor)
    cursor.execute(
        f"""
        INSERT INTO Stock(stock_id, user_id, name, weight_kg, price_ksh, client_id)
        SELECT stock_id, user_id, name, weight_kg, price_ksh, {client_id_sql}
        FROM Stock_positive_quantity_legacy
        """
    )
    cursor.execute("DROP TABLE Stock_positive_quantity_legacy")
    cursor.execute("PRAGMA foreign_keys = ON")
