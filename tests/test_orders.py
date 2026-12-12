import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import config
from agents import orders_agent as oa


class TestOrders(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        conn = sqlite3.connect(self.path)
        for p in (config.SCHEMA_PATH, config.SEED_PATH):
            with open(p, encoding="utf-8") as f:
                conn.executescript(f.read())
        conn.commit()
        conn.close()
        self.patcher = patch("config.DB_PATH", self.path)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        os.remove(self.path)

    def _status(self, order_id):
        return oa.get_order_details(order_id)["order"]["status"]

    # --- calculation ---
    def test_suggested_quantity(self):
        self.assertEqual(oa.calculate_suggested_quantity(100, 8), 92)
        self.assertEqual(oa.calculate_suggested_quantity(100, 8, 30), 62)
        self.assertEqual(oa.calculate_suggested_quantity(20, 25), 0)

    # --- suggestions ---
    def test_suggestions_only_low_or_out(self):
        res = oa.get_order_suggestions()
        self.assertTrue(res["success"])
        for s in res["suggestions"]:
            self.assertLessEqual(s["available_quantity"], s["stock_minimum"])
            self.assertEqual(
                s["suggested_quantity"],
                s["stock_target"] - s["available_quantity"] - s["pending_quantity"],
            )
            self.assertGreater(s["suggested_quantity"], 0)

    def test_open_orders_not_suggested_twice(self):
        # medicines on order 4 (Draft) and order 3 (Approved) are not suggested in full again
        res = oa.get_order_suggestions()
        for s in res["suggestions"]:
            if s["medicine_id"] in (2, 3, 4):
                self.assertGreater(s["pending_quantity"], 0)

    # --- creation ---
    def test_create_order_is_draft(self):
        res = oa.create_order(1, [{"medicine_id": 1, "quantity": 20}])
        self.assertTrue(res["success"])
        self.assertEqual(self._status(res["order_id"]), "Draft")

    def test_create_order_validation(self):
        self.assertFalse(oa.create_order(1, [])["success"])
        self.assertFalse(oa.create_order(1, [{"medicine_id": 1, "quantity": 0}])["success"])
        self.assertFalse(oa.create_order(999, [{"medicine_id": 1, "quantity": 5}])["success"])
        self.assertFalse(oa.create_order(1, [{"medicine_id": 999, "quantity": 5}])["success"])

    def test_create_from_suggestions_makes_drafts_only(self):
        res = oa.create_orders_from_suggestions()
        self.assertTrue(res["success"])
        for oid in res["order_ids"]:
            self.assertEqual(self._status(oid), "Draft")

    # --- approval ---
    def test_approval_requires_pharmacist(self):
        oid = oa.create_order(1, [{"medicine_id": 1, "quantity": 20}])["order_id"]
        self.assertFalse(oa.approve_order(oid)["success"])
        self.assertFalse(oa.approve_order(oid, pharmacist_confirmed="yes")["success"])
        self.assertEqual(self._status(oid), "Draft")

    def test_approve_draft(self):
        oid = oa.create_order(1, [{"medicine_id": 1, "quantity": 20}])["order_id"]
        self.assertTrue(oa.approve_order(oid, pharmacist_confirmed=True)["success"])
        details = oa.get_order_details(oid)["order"]
        self.assertEqual(details["status"], "Approved")
        self.assertIsNotNone(details["approved_at"])

    def test_cannot_approve_twice_or_non_draft(self):
        oid = oa.create_order(1, [{"medicine_id": 1, "quantity": 20}])["order_id"]
        oa.approve_order(oid, pharmacist_confirmed=True)
        self.assertFalse(oa.approve_order(oid, pharmacist_confirmed=True)["success"])
        self.assertFalse(oa.approve_order(1, pharmacist_confirmed=True)["success"])  # Received

    # --- edit and cancel ---
    def test_update_quantity_only_for_draft(self):
        oid = oa.create_order(1, [{"medicine_id": 1, "quantity": 20}])["order_id"]
        self.assertTrue(oa.update_item_quantity(oid, 1, 50)["success"])
        oa.approve_order(oid, pharmacist_confirmed=True)
        self.assertFalse(oa.update_item_quantity(oid, 1, 60)["success"])

    def test_cancel(self):
        oid = oa.create_order(1, [{"medicine_id": 1, "quantity": 20}])["order_id"]
        self.assertTrue(oa.cancel_order(oid)["success"])
        self.assertFalse(oa.cancel_order(oid)["success"])
        self.assertFalse(oa.cancel_order(1)["success"])  # Received

    # --- viewing ---
    def test_get_orders_and_details(self):
        self.assertEqual(oa.get_orders("Draft")["count"], 1)
        self.assertFalse(oa.get_orders("Nope")["success"])
        self.assertEqual(len(oa.get_order_details(4)["items"]), 2)
        self.assertFalse(oa.get_order_details(999)["success"])


if __name__ == "__main__":
    unittest.main()
