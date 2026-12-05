import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient

import backend.database as database
from backend.server import app


@unittest.skipUnless(
    os.environ.get("POS_TEST_DATABASE_URL"),
    "PostgreSQL integration database is not configured",
)
class PostgreSQLApiTests(unittest.TestCase):
    def setUp(self) -> None:
        import psycopg

        self.database_url = os.environ["POS_TEST_DATABASE_URL"]
        self.connection = psycopg.connect(self.database_url)
        with self.connection.cursor() as cursor:
            cursor.execute("""
                DROP TABLE IF EXISTS stockmovements, saleitems, purchases,
                    shopsettings, sales, stock, usersessions, users CASCADE
            """)
        self.connection.commit()
        self.database_patch = patch.object(database, "DATABASE_URL", self.database_url)
        self.database_patch.start()
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.database_patch.stop()
        self.connection.close()

    def test_database_health_reports_postgresql(self) -> None:
        response = self.client.get("/health/database")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"status": "ok", "database": "postgresql"})

    def test_auth_stock_sales_purchases_and_reports_on_postgres(self) -> None:
        created = self.client.post(
            "/users/add/",
            json={
                "name": "Postgres Shop",
                "email": "postgres-shop@example.com",
                "password": "secure-password-123",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)

        bad_login = self.client.post(
            "/users/login/",
            json={"email": "postgres-shop@example.com", "password": "wrong-password"},
        )
        self.assertEqual(bad_login.status_code, 401)

        login = self.client.post(
            "/users/login/",
            json={
                "email": "postgres-shop@example.com",
                "password": "secure-password-123",
            },
        )
        self.assertEqual(login.status_code, 200, login.text)
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        stock = self.client.post(
            "/api/stocks",
            headers=headers,
            json={
                "client_id": "pg-stock-1",
                "name": "Rice",
                "value": 10,
                "price": 80,
            },
        )
        self.assertEqual(stock.status_code, 201, stock.text)
        stock_id = stock.json()["stock_id"]

        sale_payload = {
            "client_id": "pg-sale-1",
            "items": [{"stock_id": stock_id, "quantity": 2.5, "unit_price": 80}],
            "amount_paid": 250,
        }
        sale = self.client.post("/api/sales", headers=headers, json=sale_payload)
        self.assertEqual(sale.status_code, 201, sale.text)
        retry = self.client.post("/api/sales", headers=headers, json=sale_payload)
        self.assertEqual(retry.status_code, 201, retry.text)
        self.assertEqual(retry.json()["sale_id"], sale.json()["sale_id"])

        purchase = self.client.post(
            "/api/purchases",
            headers=headers,
            json={
                "client_id": "pg-purchase-1",
                "stock_id": stock_id,
                "supplier": "Supplier",
                "quantity": 1.5,
                "unit_cost": 50,
            },
        )
        self.assertEqual(purchase.status_code, 201, purchase.text)

        # Concurrent purchases must not overwrite each other's quantity update.
        from backend.services.purchaseservices import create_purchase

        with ThreadPoolExecutor(max_workers=2) as executor:
            purchases = [
                executor.submit(
                    create_purchase,
                    user_id=login.json()["user_id"],
                    client_id=f"pg-concurrent-purchase-{index}",
                    stock_id=stock_id,
                    supplier="Concurrent Supplier",
                    quantity=1,
                    unit_cost=10,
                )
                for index in range(2)
            ]
            concurrent_results = [future.result(timeout=15) for future in purchases]
        self.assertEqual(len(concurrent_results), 2)

        current_stock = self.client.get("/api/stocks", headers=headers)
        self.assertEqual(current_stock.status_code, 200, current_stock.text)
        self.assertAlmostEqual(current_stock.json()[0]["value"], 11.0)

        report = self.client.get("/api/reports", headers=headers)
        self.assertEqual(report.status_code, 200, report.text)
        self.assertEqual(report.json()["summary"]["transactions"], 1)
        dashboard = self.client.get("/api/dashboard", headers=headers)
        self.assertEqual(dashboard.status_code, 200, dashboard.text)
        self.assertEqual(dashboard.json()["sales_count"], 1)

        logout = self.client.post("/users/logout/", headers=headers)
        self.assertEqual(logout.status_code, 200)
        self.assertEqual(self.client.get("/api/stocks", headers=headers).status_code, 401)


    def test_sqlite_migration_preserves_business_records_and_sequences(self) -> None:
        from backend.services.users import hash_password

        with tempfile.TemporaryDirectory() as directory:
            source_path = Path(directory) / "source.db"
            source = sqlite3.connect(source_path)
            source.executescript("""
                CREATE TABLE Users(
                    user_id INTEGER PRIMARY KEY, name TEXT NOT NULL,
                    password TEXT NOT NULL, email TEXT NOT NULL UNIQUE
                );
                CREATE TABLE Stock(
                    stock_id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL,
                    name TEXT NOT NULL, weight_kg REAL NOT NULL,
                    price_ksh REAL NOT NULL, client_id TEXT, is_active INTEGER
                );
                CREATE TABLE Sales(
                    sale_id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL,
                    client_id TEXT NOT NULL, payment_method TEXT NOT NULL,
                    total_ksh REAL NOT NULL, amount_paid_ksh REAL NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE SaleItems(
                    sale_item_id INTEGER PRIMARY KEY, sale_id INTEGER NOT NULL,
                    stock_id INTEGER NOT NULL, name TEXT NOT NULL,
                    quantity_kg REAL NOT NULL, unit_price_ksh REAL NOT NULL,
                    line_total_ksh REAL NOT NULL
                );
                CREATE TABLE Purchases(
                    purchase_id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL,
                    client_id TEXT NOT NULL, stock_id INTEGER NOT NULL,
                    supplier TEXT NOT NULL, quantity_kg REAL NOT NULL,
                    unit_cost_ksh REAL NOT NULL, total_ksh REAL NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE ShopSettings(
                    user_id INTEGER PRIMARY KEY, shop_name TEXT NOT NULL,
                    location TEXT NOT NULL, phone TEXT NOT NULL,
                    email TEXT NOT NULL, report_group TEXT NOT NULL
                );
                CREATE TABLE StockMovements(
                    movement_id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL,
                    stock_id INTEGER NOT NULL, movement_type TEXT NOT NULL,
                    quantity_delta REAL NOT NULL, quantity_before REAL NOT NULL,
                    quantity_after REAL NOT NULL, reference_type TEXT NOT NULL,
                    reference_id TEXT, notes TEXT NOT NULL, created_at TEXT NOT NULL
                );
            """)
            source.execute(
                "INSERT INTO Users VALUES (?, ?, ?, ?)",
                (7, "Migrated Owner", hash_password("migrated-password-123"), "migrated@example.com"),
            )
            source.execute(
                "INSERT INTO Stock VALUES (?, ?, ?, ?, ?, ?, ?)",
                (12, 7, "Maize", 8.5, 45, "legacy-stock-12", 1),
            )
            source.execute(
                "INSERT INTO Sales VALUES (?, ?, ?, ?, ?, ?, ?)",
                (21, 7, "legacy-sale-21", "Cash", 90, 100, "2026-12-05 09:00:00"),
            )
            source.execute(
                "INSERT INTO SaleItems VALUES (?, ?, ?, ?, ?, ?, ?)",
                (31, 21, 12, "Maize", 2, 45, 90),
            )
            source.execute(
                "INSERT INTO Purchases VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (41, 7, "legacy-purchase-41", 12, "Farm", 3, 30, 90, "2026-12-05 08:00:00"),
            )
            source.execute(
                "INSERT INTO ShopSettings VALUES (?, ?, ?, ?, ?, ?)",
                (7, "Legacy Shop", "Nairobi", "", "", "week"),
            )
            source.execute(
                "INSERT INTO StockMovements VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (51, 7, 12, "opening_balance", 8.5, 0, 8.5, "migration", None, "Opening", "2026-12-05 07:00:00"),
            )
            source.commit()
            source.close()

            # Import after DATABASE_URL has been patched to the test PostgreSQL DB.
            from backend.migrate_sqlite_to_postgres import migrate

            copied = migrate(source_path)
            self.assertEqual(copied["Users"], 1)
            self.assertEqual(copied["Stock"], 1)
            self.assertEqual(copied["Sales"], 1)
            self.assertEqual(copied["SaleItems"], 1)
            self.assertEqual(copied["Purchases"], 1)
            self.assertEqual(copied["StockMovements"], 1)

            login = self.client.post(
                "/users/login/",
                json={
                    "email": "migrated@example.com",
                    "password": "migrated-password-123",
                },
            )
            self.assertEqual(login.status_code, 200, login.text)
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

            stocks = self.client.get("/api/stocks", headers=headers)
            self.assertEqual(stocks.status_code, 200, stocks.text)
            self.assertEqual(stocks.json()[0]["stock_id"], 12)
            self.assertAlmostEqual(stocks.json()[0]["value"], 8.5)

            sales = self.client.get("/api/sales", headers=headers)
            self.assertEqual(sales.status_code, 200, sales.text)
            self.assertEqual(sales.json()[0]["sale_id"], 21)
            self.assertEqual(sales.json()[0]["items"][0]["name"], "Maize")

            purchases = self.client.get("/api/purchases", headers=headers)
            self.assertEqual(purchases.status_code, 200, purchases.text)
            self.assertEqual(purchases.json()[0]["purchase_id"], 41)

            settings = self.client.get("/api/settings", headers=headers)
            self.assertEqual(settings.status_code, 200, settings.text)
            self.assertEqual(settings.json()["shop_name"], "Legacy Shop")

            # Explicit IDs were preserved and PostgreSQL sequences continue above them.
            new_stock = self.client.post(
                "/api/stocks",
                headers=headers,
                json={"client_id": "after-migration", "name": "Sugar", "value": 1, "price": 10},
            )
            self.assertEqual(new_stock.status_code, 201, new_stock.text)
            self.assertGreater(new_stock.json()["stock_id"], 12)


if __name__ == "__main__":
    unittest.main()
