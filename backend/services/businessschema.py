import sqlite3

try:
    from ..database import using_postgres
except ImportError:
    from database import using_postgres


def _ensure_postgres_business_schema(cursor) -> None:
    """Create the business tables using PostgreSQL-native identity columns."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS Stock(
            stock_id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES Users(user_id),
            name TEXT NOT NULL,
            weight_kg DOUBLE PRECISION NOT NULL CHECK(weight_kg >= 0),
            price_ksh DOUBLE PRECISION NOT NULL CHECK(price_ksh >= 0),
            client_id TEXT,
            is_active SMALLINT NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1))
        )
    """)
    cursor.execute("ALTER TABLE Stock ADD COLUMN IF NOT EXISTS client_id TEXT")
    cursor.execute(
        "ALTER TABLE Stock ADD COLUMN IF NOT EXISTS "
        "is_active SMALLINT NOT NULL DEFAULT 1"
    )
    cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_stock_user_client
        ON Stock(user_id, client_id) WHERE client_id IS NOT NULL
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS Sales(
            sale_id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES Users(user_id),
            client_id TEXT NOT NULL,
            payment_method TEXT NOT NULL CHECK(payment_method = 'Cash'),
            total_ksh DOUBLE PRECISION NOT NULL CHECK(total_ksh >= 0),
            amount_paid_ksh DOUBLE PRECISION NOT NULL
                CHECK(amount_paid_ksh >= total_ksh),
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, client_id)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS SaleItems(
            sale_item_id BIGSERIAL PRIMARY KEY,
            sale_id BIGINT NOT NULL REFERENCES Sales(sale_id) ON DELETE CASCADE,
            stock_id BIGINT NOT NULL REFERENCES Stock(stock_id) ON DELETE RESTRICT,
            name TEXT NOT NULL,
            quantity_kg DOUBLE PRECISION NOT NULL CHECK(quantity_kg > 0),
            unit_price_ksh DOUBLE PRECISION NOT NULL CHECK(unit_price_ksh >= 0),
            line_total_ksh DOUBLE PRECISION NOT NULL CHECK(line_total_ksh >= 0)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS Purchases(
            purchase_id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES Users(user_id),
            client_id TEXT NOT NULL,
            stock_id BIGINT NOT NULL REFERENCES Stock(stock_id) ON DELETE RESTRICT,
            supplier TEXT NOT NULL DEFAULT '',
            quantity_kg DOUBLE PRECISION NOT NULL CHECK(quantity_kg > 0),
            unit_cost_ksh DOUBLE PRECISION NOT NULL CHECK(unit_cost_ksh >= 0),
            total_ksh DOUBLE PRECISION NOT NULL CHECK(total_ksh >= 0),
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, client_id)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ShopSettings(
            user_id BIGINT PRIMARY KEY REFERENCES Users(user_id),
            shop_name TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL DEFAULT '',
            report_group TEXT NOT NULL DEFAULT 'day'
                CHECK(report_group IN ('day', 'week', 'month'))
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS StockMovements(
            movement_id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES Users(user_id),
            stock_id BIGINT NOT NULL REFERENCES Stock(stock_id) ON DELETE RESTRICT,
            movement_type TEXT NOT NULL CHECK(movement_type IN (
                'opening_balance', 'stock_in', 'sale_out',
                'adjustment_in', 'adjustment_out', 'archived'
            )),
            quantity_delta DOUBLE PRECISION NOT NULL,
            quantity_before DOUBLE PRECISION NOT NULL CHECK(quantity_before >= 0),
            quantity_after DOUBLE PRECISION NOT NULL CHECK(quantity_after >= 0),
            reference_type TEXT NOT NULL,
            reference_id TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_sales_user_created "
        "ON Sales(user_id, created_at)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_purchases_user_created "
        "ON Purchases(user_id, created_at)"
    )
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_stock_movements_user_stock_date
        ON StockMovements(user_id, stock_id, created_at, movement_id)
    """)
    cursor.execute("""
        INSERT INTO StockMovements(
            user_id, stock_id, movement_type, quantity_delta,
            quantity_before, quantity_after, reference_type, notes
        )
        SELECT stock.user_id, stock.stock_id, 'opening_balance',
               stock.weight_kg, 0, stock.weight_kg, 'migration',
               'Opening balance captured when stock movement tracking was enabled'
        FROM Stock AS stock
        WHERE NOT EXISTS (
            SELECT 1 FROM StockMovements AS movement
            WHERE movement.stock_id = stock.stock_id
        )
    """)


def ensure_business_schema(cursor: sqlite3.Cursor) -> None:
    if using_postgres():
        _ensure_postgres_business_schema(cursor)
        return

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
    if "is_active" not in stock_columns:
        cursor.execute(
            "ALTER TABLE Stock ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1"
        )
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
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS StockMovements(
            movement_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            stock_id INTEGER NOT NULL,
            movement_type TEXT NOT NULL CHECK(
                movement_type IN (
                    'opening_balance', 'stock_in', 'sale_out',
                    'adjustment_in', 'adjustment_out', 'archived'
                )
            ),
            quantity_delta REAL NOT NULL,
            quantity_before REAL NOT NULL CHECK(quantity_before >= 0),
            quantity_after REAL NOT NULL CHECK(quantity_after >= 0),
            reference_type TEXT NOT NULL,
            reference_id TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES Users(user_id),
            FOREIGN KEY(stock_id) REFERENCES Stock(stock_id) ON DELETE RESTRICT
        )
        """
    )
    cursor.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_stock_movements_user_stock_date
        ON StockMovements(user_id, stock_id, created_at, movement_id)
        """
    )
    cursor.execute(
        """
        INSERT INTO StockMovements(
            user_id, stock_id, movement_type, quantity_delta,
            quantity_before, quantity_after, reference_type, notes
        )
        SELECT
            stock.user_id, stock.stock_id, 'opening_balance',
            stock.weight_kg, 0, stock.weight_kg, 'migration',
            'Opening balance captured when stock movement tracking was enabled'
        FROM Stock AS stock
        WHERE NOT EXISTS (
            SELECT 1 FROM StockMovements AS movement
            WHERE movement.stock_id = stock.stock_id
        )
        """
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
            is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
            FOREIGN KEY(user_id) REFERENCES Users(user_id)
        )
        """
    )


def _migrate_stock_quantity_check(cursor: sqlite3.Cursor) -> None:
    columns = {
        row[1] for row in cursor.execute("PRAGMA table_info(Stock)").fetchall()
    }
    client_id_sql = "client_id" if "client_id" in columns else "NULL"
    is_active_sql = "is_active" if "is_active" in columns else "1"

    cursor.execute("PRAGMA foreign_keys = OFF")
    cursor.execute("PRAGMA legacy_alter_table = ON")
    cursor.execute("ALTER TABLE Stock RENAME TO Stock_positive_quantity_legacy")
    _create_stock_table(cursor)
    cursor.execute(
        f"""
        INSERT INTO Stock(
            stock_id, user_id, name, weight_kg, price_ksh, client_id, is_active
        )
        SELECT
            stock_id, user_id, name, weight_kg, price_ksh,
            {client_id_sql}, {is_active_sql}
        FROM Stock_positive_quantity_legacy
        """
    )
    cursor.execute("DROP TABLE Stock_positive_quantity_legacy")
    cursor.execute("PRAGMA legacy_alter_table = OFF")
    cursor.execute("PRAGMA foreign_keys = ON")
