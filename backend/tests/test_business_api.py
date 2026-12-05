import asyncio
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import backend.database as database
from backend.realtime import connect, sio
from backend.server import app


class BusinessApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        database_path = Path(self.temporary_directory.name) / "pos-test.db"
        self.database_patch = patch.object(database, "DATABASE_PATH", database_path)
        self.database_patch.start()
        self.client = TestClient(app)
        self.headers = self.create_account("shop@example.com")

    def tearDown(self) -> None:
        self.database_patch.stop()
        self.temporary_directory.cleanup()

    def create_account(self, email: str) -> dict[str, str]:
        response = self.client.post(
            "/users/add/",
            json={
                "name": "Shop owner",
                "email": email,
                "password": "secure-password-123",
            },
        )
        self.assertEqual(response.status_code, 201)
        login = self.client.post(
            "/users/login/",
            json={"email": email, "password": "secure-password-123"},
        )
        self.assertEqual(login.status_code, 200)
        return {"Authorization": f"Bearer {login.json()['access_token']}"}

    def test_sales_are_idempotent_and_update_reports_and_stock(self) -> None:
        stock = self.client.post(
            "/api/stocks",
            headers=self.headers,
            json={
                "client_id": "stock-client-1",
                "name": "Rice",
                "value": 5,
                "price": 25,
            },
        )
        self.assertEqual(stock.status_code, 201)
        payload = {
            "client_id": "sale-client-1",
            "items": [{
                "stock_id": stock.json()["stock_id"],
                "quantity": 1.25,
                "unit_price": 100,
            }],
            "amount_paid": 150,
        }

        first = self.client.post("/api/sales", headers=self.headers, json=payload)
        retry = self.client.post("/api/sales", headers=self.headers, json=payload)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(retry.status_code, 201)
        self.assertEqual(first.json()["sale_id"], retry.json()["sale_id"])
        self.assertEqual(first.json()["total"], 125)
        self.assertEqual(first.json()["change"], 25)

        stock_after_sale = self.client.get("/api/stocks", headers=self.headers)
        self.assertEqual(stock_after_sale.json()[0]["value"], 3.75)
        movements = self.client.get(
            f"/api/stocks/movements?stock_id={stock.json()['stock_id']}",
            headers=self.headers,
        )
        self.assertEqual(movements.status_code, 200)
        self.assertEqual(
            {movement["movement_type"] for movement in movements.json()},
            {"stock_in", "sale_out"},
        )
        sale_movement = next(
            movement for movement in movements.json()
            if movement["movement_type"] == "sale_out"
        )
        self.assertEqual(sale_movement["quantity_before"], 5)
        self.assertEqual(sale_movement["quantity_after"], 3.75)
        self.assertEqual(sale_movement["quantity_delta"], -1.25)
        report = self.client.get("/api/reports", headers=self.headers)
        self.assertEqual(report.json()["summary"]["transactions"], 1)
        self.assertEqual(report.json()["summary"]["revenue"], 125)
        dashboard = self.client.get("/api/dashboard", headers=self.headers)
        self.assertEqual(dashboard.json()["sales_count"], 1)

    def test_reused_client_ids_reject_different_sale_and_purchase_payloads(self) -> None:
        stock = self.client.post(
            "/api/stocks",
            headers=self.headers,
            json={"client_id": "idempotency-stock", "name": "Sugar", "value": 10, "price": 20},
        ).json()

        sale_payload = {
            "client_id": "same-sale-key",
            "items": [{"stock_id": stock["stock_id"], "quantity": 1, "unit_price": 20}],
            "amount_paid": 20,
        }
        first_sale = self.client.post("/api/sales", headers=self.headers, json=sale_payload)
        self.assertEqual(first_sale.status_code, 201)
        changed_sale = {
            **sale_payload,
            "items": [{"stock_id": stock["stock_id"], "quantity": 2, "unit_price": 20}],
            "amount_paid": 40,
        }
        conflict_sale = self.client.post("/api/sales", headers=self.headers, json=changed_sale)
        self.assertEqual(conflict_sale.status_code, 422)
        self.assertIn("already used", conflict_sale.json()["detail"])

        purchase_payload = {
            "client_id": "same-purchase-key",
            "stock_id": stock["stock_id"],
            "supplier": "Supplier A",
            "quantity": 2,
            "unit_cost": 10,
        }
        first_purchase = self.client.post(
            "/api/purchases", headers=self.headers, json=purchase_payload
        )
        self.assertEqual(first_purchase.status_code, 201)
        changed_purchase = {**purchase_payload, "quantity": 3}
        conflict_purchase = self.client.post(
            "/api/purchases", headers=self.headers, json=changed_purchase
        )
        self.assertEqual(conflict_purchase.status_code, 422)
        self.assertIn("already used", conflict_purchase.json()["detail"])

        # Rejected retries must not apply a second stock movement.
        current_stock = self.client.get("/api/stocks", headers=self.headers).json()[0]
        self.assertEqual(current_stock["value"], 11)

    def test_dashboard_excludes_archived_stock(self) -> None:
        stock = self.client.post(
            "/api/stocks",
            headers=self.headers,
            json={"client_id": "dashboard-stock", "name": "Tea", "value": 4, "price": 15},
        ).json()
        archive = self.client.delete(
            f"/api/stocks/{stock['stock_id']}", headers=self.headers
        )
        self.assertEqual(archive.status_code, 200)

        dashboard = self.client.get("/api/dashboard", headers=self.headers)
        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(dashboard.json()["products_count"], 0)
        self.assertEqual(dashboard.json()["quantity_kg"], 0)

    def test_authentication_rejects_bad_password_and_revokes_logout_session(self) -> None:
        bad_login = self.client.post(
            "/users/login/",
            json={"email": "shop@example.com", "password": "incorrect-password"},
        )
        self.assertEqual(bad_login.status_code, 401)

        logout = self.client.post("/users/logout/", headers=self.headers)
        self.assertEqual(logout.status_code, 200)
        protected = self.client.get("/api/stocks", headers=self.headers)
        self.assertEqual(protected.status_code, 401)

    def test_settings_purchases_and_user_isolation(self) -> None:
        stock = self.client.post(
            "/api/stocks",
            headers=self.headers,
            json={"name": "Beans", "value": 2, "price": 10},
        ).json()
        purchase = self.client.post(
            "/api/purchases",
            headers=self.headers,
            json={
                "client_id": "purchase-client-1",
                "stock_id": stock["stock_id"],
                "supplier": "Local supplier",
                "quantity": 3,
                "unit_cost": 8,
            },
        )
        self.assertEqual(purchase.status_code, 201)
        quantity = self.client.get("/api/stocks", headers=self.headers).json()[0]["value"]
        self.assertEqual(quantity, 5)
        purchase_movements = self.client.get(
            f"/api/stocks/movements?stock_id={stock['stock_id']}",
            headers=self.headers,
        ).json()
        purchase_movement = next(
            movement for movement in purchase_movements
            if movement["reference_type"] == "purchase"
        )
        self.assertEqual(purchase_movement["quantity_before"], 2)
        self.assertEqual(purchase_movement["quantity_after"], 5)
        self.assertEqual(purchase_movement["quantity_delta"], 3)

        settings = self.client.put(
            "/api/settings",
            headers=self.headers,
            json={
                "shop_name": "Corner Shop",
                "location": "Nairobi",
                "phone": "",
                "email": "",
                "report_group": "week",
            },
        )
        self.assertEqual(settings.status_code, 200)
        self.assertEqual(settings.json()["shop_name"], "Corner Shop")
        self.assertEqual(
            self.client.get("/api/settings", headers=self.headers).json()["report_group"],
            "week",
        )

        other_headers = self.create_account("other@example.com")
        other_stock = self.client.get("/api/stocks", headers=other_headers)
        self.assertEqual(other_stock.status_code, 200)
        self.assertEqual(other_stock.json(), [])
        self.assertEqual(
            self.client.get("/api/stocks/movements", headers=other_headers).json(),
            [],
        )

    def test_stock_archive_preserves_sales_and_purchase_history(self) -> None:
        stock_response = self.client.post(
            "/api/stocks",
            headers=self.headers,
            json={
                "client_id": "archive-stock-1",
                "name": "Maize",
                "value": 4,
                "price": 30,
            },
        )
        self.assertEqual(stock_response.status_code, 201)
        stock_id = stock_response.json()["stock_id"]
        sale = self.client.post(
            "/api/sales",
            headers=self.headers,
            json={
                "client_id": "archive-sale-1",
                "items": [{"stock_id": stock_id, "quantity": 1, "unit_price": 30}],
                "amount_paid": 30,
            },
        )
        self.assertEqual(sale.status_code, 201)

        archived = self.client.delete(
            f"/api/stocks/{stock_id}",
            headers=self.headers,
        )
        self.assertEqual(archived.status_code, 200)
        self.assertEqual(self.client.get("/api/stocks", headers=self.headers).json(), [])

        history = self.client.get(
            f"/api/stocks/movements?stock_id={stock_id}",
            headers=self.headers,
        )
        self.assertEqual(history.status_code, 200)
        self.assertEqual(
            {movement["movement_type"] for movement in history.json()},
            {"stock_in", "sale_out", "archived"},
        )
        saved_sales = self.client.get("/api/sales", headers=self.headers)
        self.assertEqual(saved_sales.status_code, 200)
        self.assertEqual(saved_sales.json()[0]["sale_id"], sale.json()["sale_id"])

        rejected_sale = self.client.post(
            "/api/sales",
            headers=self.headers,
            json={
                "client_id": "archive-sale-2",
                "items": [{"stock_id": stock_id, "quantity": 1, "unit_price": 30}],
                "amount_paid": 30,
            },
        )
        self.assertEqual(rejected_sale.status_code, 422)

    def test_socket_connections_require_a_live_bearer_session(self) -> None:
        token = self.headers["Authorization"].split(" ", 1)[1]
        with patch.object(sio, "save_session", new_callable=AsyncMock) as save_session:
            with patch.object(sio, "enter_room", new_callable=AsyncMock) as enter_room:
                self.assertTrue(asyncio.run(connect("socket-test", {}, {"token": token})))
                save_session.assert_awaited_once_with("socket-test", {"user_id": 1})
                enter_room.assert_awaited_once_with("socket-test", "user:1")
        self.assertFalse(asyncio.run(connect("invalid-socket", {}, {"token": "invalid"})))

    def test_legacy_stock_table_migrates_and_can_reach_zero(self) -> None:
        database_path = database.DATABASE_PATH
        connection = sqlite3.connect(database_path)
        try:
            user_id = connection.execute(
                "SELECT user_id FROM Users WHERE email = ?",
                ("shop@example.com",),
            ).fetchone()[0]
            connection.execute(
                """
                CREATE TABLE Stock(
                    stock_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    weight_kg REAL NOT NULL CHECK(weight_kg > 0),
                    price_ksh REAL NOT NULL CHECK(price_ksh >= 0),
                    FOREIGN KEY(user_id) REFERENCES Users(user_id)
                )
                """
            )
            connection.execute(
                "INSERT INTO Stock(user_id, name, weight_kg, price_ksh) VALUES (?, ?, ?, ?)",
                (user_id, "Flour", 1, 15),
            )
            connection.execute(
                """
                CREATE TABLE Sales(
                    sale_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    client_id TEXT NOT NULL,
                    payment_method TEXT NOT NULL,
                    total_ksh REAL NOT NULL,
                    amount_paid_ksh REAL NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(user_id, client_id),
                    FOREIGN KEY(user_id) REFERENCES Users(user_id)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE SaleItems(
                    sale_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sale_id INTEGER NOT NULL,
                    stock_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    quantity_kg REAL NOT NULL,
                    unit_price_ksh REAL NOT NULL,
                    line_total_ksh REAL NOT NULL,
                    FOREIGN KEY(sale_id) REFERENCES Sales(sale_id) ON DELETE CASCADE,
                    FOREIGN KEY(stock_id) REFERENCES Stock(stock_id) ON DELETE RESTRICT
                )
                """
            )
            connection.commit()
        finally:
            connection.close()

        stock = self.client.get("/api/stocks", headers=self.headers).json()[0]
        with database.database_client() as migrated:
            foreign_keys = migrated.execute("PRAGMA foreign_key_list(SaleItems)").fetchall()
            self.assertTrue(any(row[2] == "Stock" for row in foreign_keys))
            self.assertEqual(migrated.execute("PRAGMA foreign_key_check").fetchall(), [])
        updated = self.client.put(
            f"/api/stocks/{stock['stock_id']}",
            headers=self.headers,
            json={"name": "Flour", "value": 0, "price": 15},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["value"], 0)
        movements = self.client.get(
            f"/api/stocks/movements?stock_id={stock['stock_id']}",
            headers=self.headers,
        ).json()
        adjustment = next(
            movement for movement in movements
            if movement["movement_type"] == "adjustment_out"
        )
        self.assertEqual(adjustment["quantity_before"], 1)
        self.assertEqual(adjustment["quantity_after"], 0)
        self.assertEqual(adjustment["quantity_delta"], -1)


if __name__ == "__main__":
    unittest.main()
