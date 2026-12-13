
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import config

from agents.alert_agent import (
    create_alerts,
    create_reorder_alerts,
    get_alerts,
    close_alert,
    _build_alerts
)


class TestAlerts(unittest.TestCase):

    def setUp(self):
        # Create a temporary database for each test.
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(
            self.temp_dir.name,
            "test_pharmacy.db"
        )

        # Load the real project database schema.
        with open(config.SCHEMA_PATH, encoding="utf-8") as file:
            schema = file.read()

        conn = sqlite3.connect(self.db_path)
        conn.executescript(schema)

        # Add a test medicine.
        conn.execute("""
            INSERT INTO Medicines
                (name, unit_price, stock_minimum, stock_target)
            VALUES
                ('Panadol', 10, 5, 20)
        """)

        conn.commit()
        conn.close()

        # Make all agents use the temporary database.
        self.db_patch = patch.object(
            config,
            "DB_PATH",
            self.db_path
        )
        self.db_patch.start()

    def tearDown(self):
        self.db_patch.stop()
        self.temp_dir.cleanup()

    # 1. Low stock alert
    def test_low_stock_creates_warning(self):

        count = create_alerts(
            inventory=[{
                "medicine_id": 1,
                "name": "Panadol",
                "available_quantity": 4,
                "stock_minimum": 5,
                "status": "Low"
            }],
            expiry=[]
        )

        alerts = get_alerts()

        self.assertEqual(count, 1)
        self.assertEqual(alerts[0]["alert_type"], "Low_Stock")
        self.assertEqual(alerts[0]["level"], "Warning")

    # 2. Prevent duplicate alerts
    def test_running_twice_does_not_duplicate_open_alert(self):

        inventory = [{
            "medicine_id": 1,
            "name": "Panadol",
            "available_quantity": 4,
            "stock_minimum": 5,
            "status": "Low"
        }]

        create_alerts(inventory=inventory, expiry=[])

        count = create_alerts(
            inventory=inventory,
            expiry=[]
        )

        self.assertEqual(count, 0)
        self.assertEqual(len(get_alerts()), 1)

    # 3. Out of stock alert
    def test_out_of_stock_is_danger(self):

        create_alerts(
            inventory=[{
                "medicine_id": 1,
                "name": "Panadol",
                "available_quantity": 0,
                "stock_minimum": 5,
                "status": "Out of Stock"
            }],
            expiry=[]
        )

        alerts = get_alerts()

        self.assertEqual(alerts[0]["level"], "Danger")

    # 4. Expiry alert with batch ID
    def test_expiry_alert_uses_batch_id(self):

        conn = config.get_connection()

        conn.execute("""
            INSERT INTO Medicine_Batches
                (medicine_id, quantity, expiry_date)
            VALUES
                (1, 3, '2026-12-01')
        """)

        conn.commit()
        conn.close()

        create_alerts(
            inventory=[],
            expiry=[{
                "medicine_id": 1,
                "batch_id": 1,
                "name": "Panadol",
                "days_left": -1,
                "status": "Expired"
            }]
        )

        alert = get_alerts()[0]

        self.assertEqual(alert["alert_type"], "Expired")
        self.assertEqual(alert["level"], "Danger")
        self.assertEqual(alert["batch_id"], 1)

    # 5. Close alert
    def test_close_alert(self):

        create_alerts(
            inventory=[{
                "medicine_id": 1,
                "name": "Panadol",
                "available_quantity": 4,
                "stock_minimum": 5,
                "status": "Low"
            }],
            expiry=[]
        )

        alert_id = get_alerts()[0]["alert_id"]

        self.assertTrue(close_alert(alert_id))
        self.assertEqual(get_alerts(), [])

        self.assertEqual(
            get_alerts(status="Closed")[0]["status"],
            "Closed"
        )

        self.assertFalse(close_alert(alert_id))

    # 6. Integration with Member 4 Orders Agent
    def test_create_reorder_alerts_integration(self):

        # Get suggestions from the real Orders Agent.
        count = create_reorder_alerts()

        self.assertEqual(count, 1)

        alerts = get_alerts()

        self.assertEqual(len(alerts), 1)

        alert = alerts[0]

        self.assertEqual(alert["alert_type"], "Reorder")
        self.assertEqual(alert["medicine_id"], 1)
        self.assertIn("Panadol", alert["message"])

        # Running again must not create duplicate alerts.
        self.assertEqual(create_reorder_alerts(), 0)

        # The Alert Agent must not create purchase orders.
        conn = config.get_connection()

        order_count = conn.execute(
            "SELECT COUNT(*) FROM Purchase_Orders"
        ).fetchone()[0]

        conn.close()

        self.assertEqual(order_count, 0)


class TestOrderSuggestionAlerts(unittest.TestCase):

    # 7. Convert an order suggestion into a reorder alert
    def test_order_suggestion_creates_reorder_alert(self):

        suggestions = [{
            "medicine_id": 1,
            "name": "Panadol",
            "suggested_quantity": 20
        }]

        alerts = _build_alerts(
            inventory=[],
            expiry=[],
            orders=suggestions
        )

        self.assertEqual(len(alerts), 1)

        self.assertEqual(
            alerts[0]["alert_type"],
            "Reorder"
        )

        self.assertEqual(
            alerts[0]["level"],
            "Warning"
        )


if __name__ == "__main__":
    unittest.main()
