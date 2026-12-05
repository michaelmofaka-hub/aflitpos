import os
import unittest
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

        current_stock = self.client.get("/api/stocks", headers=headers)
        self.assertEqual(current_stock.status_code, 200, current_stock.text)
        self.assertAlmostEqual(current_stock.json()[0]["value"], 9.0)

        report = self.client.get("/api/reports", headers=headers)
        self.assertEqual(report.status_code, 200, report.text)
        self.assertEqual(report.json()["summary"]["transactions"], 1)
        dashboard = self.client.get("/api/dashboard", headers=headers)
        self.assertEqual(dashboard.status_code, 200, dashboard.text)
        self.assertEqual(dashboard.json()["sales_count"], 1)

        logout = self.client.post("/users/logout/", headers=headers)
        self.assertEqual(logout.status_code, 200)
        self.assertEqual(self.client.get("/api/stocks", headers=headers).status_code, 401)


if __name__ == "__main__":
    unittest.main()
