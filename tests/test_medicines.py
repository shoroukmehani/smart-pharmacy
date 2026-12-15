import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import config
from routes import medicine_routes


class TestMedicinesAndSuppliers(unittest.TestCase):
    def setUp(self):
        self.tmp_file = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp_file.close()
        self.db_path = self.tmp_file.name

        self._orig_db_path = config.DB_PATH
        config.DB_PATH = self.db_path

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.executescript(
            """
            CREATE TABLE Suppliers (
                supplier_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                phone TEXT,
                email TEXT,
                address TEXT,
                created_at TEXT
            );

            CREATE TABLE Medicines (
                medicine_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                generic_name TEXT,
                category TEXT,
                unit_price REAL DEFAULT 0.0,
                stock_minimum INTEGER DEFAULT 5,
                stock_target INTEGER DEFAULT 10,
                supplier_id INTEGER,
                is_active INTEGER DEFAULT 1,
                created_at TEXT,
                FOREIGN KEY (supplier_id) REFERENCES Suppliers(supplier_id)
            );

            CREATE TABLE Medicine_Batches (
                batch_id INTEGER PRIMARY KEY AUTOINCREMENT,
                medicine_id INTEGER NOT NULL,
                batch_number TEXT,
                quantity INTEGER NOT NULL,
                expiry_date TEXT NOT NULL,
                received_date TEXT,
                purchase_price REAL DEFAULT 0.0,
                order_id INTEGER,
                FOREIGN KEY (medicine_id) REFERENCES Medicines(medicine_id)
            );

            CREATE VIEW v_medicine_stock AS
            SELECT
                m.medicine_id,
                m.name,
                m.stock_minimum,
                m.stock_target,
                COALESCE(SUM(
                    CASE
                        WHEN b.quantity > 0 AND b.expiry_date >= date('now')
                        THEN b.quantity
                        ELSE 0
                    END
                ), 0) AS available_quantity
            FROM Medicines m
            LEFT JOIN Medicine_Batches b ON m.medicine_id = b.medicine_id
            GROUP BY m.medicine_id, m.name, m.stock_minimum, m.stock_target;
            """
        )
        conn.commit()
        conn.close()

    def tearDown(self):
        config.DB_PATH = self._orig_db_path
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def test_add_update_and_search_supplier(self):
        supplier = medicine_routes.create_supplier(
            name="Delta Pharma",
            phone="01000000000",
            email="sales@deltapharma.eg",
            address="Cairo",
        )
        self.assertEqual(supplier["name"], "Delta Pharma")

        updated = medicine_routes.update_supplier(
            supplier["supplier_id"],
            phone="01234567890",
            address="Giza",
        )
        self.assertEqual(updated["phone"], "01234567890")
        self.assertEqual(updated["address"], "Giza")

        results = medicine_routes.search_suppliers("Delta")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["address"], "Giza")

    def test_add_update_and_search_medicine(self):
        supplier = medicine_routes.create_supplier(name="EVA Pharma")
        med = medicine_routes.create_medicine(
            name="Panadol Extra",
            generic_name="Paracetamol + Caffeine",
            category="Analgesic",
            unit_price=35.0,
            stock_minimum=5,
            stock_target=20,
            supplier_id=supplier["supplier_id"],
        )
        self.assertEqual(med["name"], "Panadol Extra")
        self.assertEqual(med["available_quantity"], 0)

        updated = medicine_routes.update_medicine(
            med["medicine_id"],
            unit_price=40.0,
            stock_minimum=8,
        )
        self.assertEqual(updated["unit_price"], 40.0)
        self.assertEqual(updated["stock_minimum"], 8)

        found = medicine_routes.search_medicines("Paracetamol")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["name"], "Panadol Extra")

    def test_receive_supply_increases_available_quantity_immediately(self):
        med = medicine_routes.create_medicine(
            name="Brufen 400",
            generic_name="Ibuprofen",
            category="Anti-inflammatory",
            unit_price=50.0,
            stock_minimum=5,
            stock_target=15,
        )
        self.assertEqual(medicine_routes.get_available_quantity(med["medicine_id"]), 0)

        future_expiry = (datetime.now(timezone.utc) + timedelta(days=180)).strftime("%Y-%m-%d")
        res1 = medicine_routes.receive_supply(
            medicine_id=med["medicine_id"],
            quantity=12,
            expiry_date=future_expiry,
            batch_number="B-101",
            purchase_price=30.0,
        )
        self.assertEqual(res1["available_quantity"], 12)

        res2 = medicine_routes.receive_supply(
            medicine_id=med["medicine_id"],
            quantity=8,
            expiry_date=future_expiry,
            batch_number="B-102",
            purchase_price=32.0,
        )
        self.assertEqual(res2["available_quantity"], 20)

        expired_date = (datetime.now(timezone.utc) - timedelta(days=5)).strftime("%Y-%m-%d")
        medicine_routes.receive_supply(
            medicine_id=med["medicine_id"],
            quantity=10,
            expiry_date=expired_date,
            batch_number="B-EXPIRED",
            purchase_price=25.0,
        )
        self.assertEqual(medicine_routes.get_available_quantity(med["medicine_id"]), 20)


if __name__ == "__main__":
    unittest.main()
