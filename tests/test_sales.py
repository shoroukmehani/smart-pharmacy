import os
import sqlite3
import tempfile
import unittest

import config
from agents.inventory_agent import get_all_inventory
from agents.sales_agent import (
    get_least_selling,
    get_sales_report,
    get_sellable_medicines,
    get_top_selling,
    record_sale,
)


class SalesTestCase(unittest.TestCase):
    """كل اختبار بيشتغل على قاعدة مؤقتة (من schema.sql) ببيانات معروفة."""

    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self._old_db_path = config.DB_PATH
        config.DB_PATH = self.db_path

        conn = sqlite3.connect(self.db_path)
        with open(config.SCHEMA_PATH, encoding="utf-8") as f:
            conn.executescript(f.read())
        conn.executescript(
            """
            INSERT INTO Medicines
                (medicine_id, name, unit_price, stock_minimum, stock_target) VALUES
                (1, 'Alpha', 10, 5, 50),
                (2, 'Beta',  20, 5, 50),
                (3, 'Gamma', 30, 5, 50),
                (4, 'Delta', 40, 5, 50);

            -- Alpha: تشغيلتين. B1 بتنتهي أقرب (لازم تتخصم الأول)
            INSERT INTO Medicine_Batches
                (batch_id, medicine_id, batch_number, quantity, expiry_date) VALUES
                (1, 1, 'B-LATE',  10, date('now', '+200 day')),
                (2, 1, 'B-EARLY',  3, date('now', '+10 day')),
                (3, 1, 'B-EXPIRED', 50, date('now', '-5 day'));

            -- Beta: عادي
            INSERT INTO Medicine_Batches
                (batch_id, medicine_id, batch_number, quantity, expiry_date) VALUES
                (4, 2, 'B-BETA', 20, date('now', '+100 day'));

            -- Gamma: منتهي بس
            INSERT INTO Medicine_Batches
                (batch_id, medicine_id, batch_number, quantity, expiry_date) VALUES
                (5, 3, 'G-EXPIRED', 15, date('now', '-1 day'));

            -- Delta: عادي
            INSERT INTO Medicine_Batches
                (batch_id, medicine_id, batch_number, quantity, expiry_date) VALUES
                (6, 4, 'D-1', 20, date('now', '+100 day'));
            """
        )
        conn.commit()
        conn.close()

    def tearDown(self):
        config.DB_PATH = self._old_db_path
        os.remove(self.db_path)

    # أدوات مساعدة للتحقق من القاعدة مباشرة
    def query(self, sql, params=()):
        conn = sqlite3.connect(self.db_path)
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def stock(self, medicine_id):
        for m in get_all_inventory():
            if m["medicine_id"] == medicine_id:
                return m["available_quantity"]

    def batch_qty(self, batch_id):
        return self.query(
            "SELECT quantity FROM Medicine_Batches WHERE batch_id = ?", (batch_id,)
        )[0][0]


class TestRecordSale(SalesTestCase):

    def test_sale_of_2_reduces_stock_by_2_and_shows_in_report(self):
        """اختبار القبول: بيع 2 يقلل المخزون 2 ويظهر في التقرير."""
        before = self.stock(2)

        result = record_sale([{"medicine_id": 2, "quantity": 2}])

        self.assertTrue(result["success"])
        self.assertEqual(self.stock(2), before - 2)

        report = get_sales_report("day")
        self.assertEqual(report["sales_count"], 1)
        self.assertEqual(report["units_sold"], 2)
        self.assertEqual(report["total_revenue"], 40)

    def test_result_contains_sale_details(self):
        result = record_sale([{"medicine_id": 2, "quantity": 2}])
        self.assertEqual(result["total_amount"], 40)
        self.assertEqual(result["items"][0]["line_total"], 40)
        self.assertEqual(result["items"][0]["name"], "Beta")

    def test_fefo_takes_earliest_expiry_first(self):
        record_sale([{"medicine_id": 1, "quantity": 2}])
        self.assertEqual(self.batch_qty(2), 1)    # B-EARLY اتخصم منها
        self.assertEqual(self.batch_qty(1), 10)   # B-LATE ما اتمسّتش

    def test_fefo_splits_across_batches(self):
        result = record_sale([{"medicine_id": 1, "quantity": 5}])

        self.assertTrue(result["success"])
        self.assertEqual(self.batch_qty(2), 0)    # B-EARLY خلصت (3)
        self.assertEqual(self.batch_qty(1), 8)    # والباقي 2 من B-LATE

        rows = self.query(
            "SELECT batch_id, quantity FROM Sale_Items ORDER BY batch_id"
        )
        self.assertEqual(rows, [(1, 2), (2, 3)])  # سطر لكل تشغيلة

    def test_expired_batch_is_never_sold(self):
        record_sale([{"medicine_id": 1, "quantity": 13}])  # كل الصالح
        self.assertEqual(self.batch_qty(3), 50)            # المنتهية ما اتمسّتش

        result = record_sale([{"medicine_id": 1, "quantity": 1}])
        self.assertFalse(result["success"])

    def test_only_expired_stock_is_rejected_as_expired(self):
        result = record_sale([{"medicine_id": 3, "quantity": 1}])
        self.assertFalse(result["success"])
        self.assertEqual(result["error"], "expired_stock")
        self.assertEqual(self.batch_qty(5), 15)

    def test_quantity_above_available_is_rejected(self):
        # المتاح من Alpha = 13 (المنتهية مش محسوبة)
        result = record_sale([{"medicine_id": 1, "quantity": 14}])
        self.assertFalse(result["success"])
        self.assertEqual(result["error"], "insufficient_stock")
        self.assertEqual(result["available"], 13)
        self.assertEqual(self.stock(1), 13)
        self.assertEqual(self.query("SELECT COUNT(*) FROM Sales")[0][0], 0)

    def test_failure_rolls_back_whole_sale(self):
        """الصنف الأول سليم والتاني فاشل: ولا حاجة تتسجل."""
        result = record_sale([
            {"medicine_id": 2, "quantity": 5},
            {"medicine_id": 3, "quantity": 1},
        ])
        self.assertFalse(result["success"])
        self.assertEqual(self.stock(2), 20)
        self.assertEqual(self.query("SELECT COUNT(*) FROM Sales")[0][0], 0)
        self.assertEqual(self.query("SELECT COUNT(*) FROM Sale_Items")[0][0], 0)

    def test_multi_item_sale_is_one_invoice(self):
        result = record_sale([
            {"medicine_id": 2, "quantity": 1},
            {"medicine_id": 4, "quantity": 2},
        ])
        self.assertTrue(result["success"])
        self.assertEqual(result["total_amount"], 100)  # 20 + 2*40
        self.assertEqual(self.query("SELECT COUNT(*) FROM Sales")[0][0], 1)
        self.assertEqual(self.query("SELECT COUNT(*) FROM Sale_Items")[0][0], 2)

    def test_duplicate_medicine_lines_are_merged(self):
        # 8 + 8 = 16 من Alpha والمتاح 13: لازم يترفض
        result = record_sale([
            {"medicine_id": 1, "quantity": 8},
            {"medicine_id": 1, "quantity": 8},
        ])
        self.assertFalse(result["success"])
        self.assertEqual(result["error"], "insufficient_stock")

    def test_invalid_quantities_are_rejected(self):
        for bad in (0, -3, 1.5, "abc", None, True):
            result = record_sale([{"medicine_id": 2, "quantity": bad}])
            self.assertFalse(result["success"], f"quantity={bad!r}")
            self.assertEqual(result["error"], "invalid_quantity")
        self.assertEqual(self.stock(2), 20)

    def test_numeric_string_quantity_is_accepted(self):
        result = record_sale([{"medicine_id": "2", "quantity": "2"}])
        self.assertTrue(result["success"])
        self.assertEqual(self.stock(2), 18)

    def test_unknown_medicine_is_rejected(self):
        result = record_sale([{"medicine_id": 999, "quantity": 1}])
        self.assertFalse(result["success"])
        self.assertEqual(result["error"], "medicine_not_found")

    def test_inactive_medicine_is_rejected(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("UPDATE Medicines SET is_active = 0 WHERE medicine_id = 2")
        conn.commit()
        conn.close()
        result = record_sale([{"medicine_id": 2, "quantity": 1}])
        self.assertEqual(result["error"], "medicine_not_found")

    def test_empty_sale_is_rejected(self):
        for bad in ([], None, "x"):
            result = record_sale(bad)
            self.assertFalse(result["success"])
            self.assertEqual(result["error"], "empty_sale")


class TestSellableMedicines(SalesTestCase):

    def test_lists_medicines_with_price_and_available_quantity(self):
        result = get_sellable_medicines()
        self.assertTrue(result["success"])
        by_name = {m["name"]: m for m in result["items"]}

        self.assertEqual(len(by_name), 4)
        self.assertEqual(by_name["Beta"]["unit_price"], 20)
        self.assertEqual(by_name["Beta"]["available_quantity"], 20)
        self.assertEqual(by_name["Alpha"]["available_quantity"], 13)  # من غير المنتهية
        self.assertEqual(by_name["Gamma"]["available_quantity"], 0)   # كله منتهي

    def test_quantity_drops_after_sale(self):
        record_sale([{"medicine_id": 2, "quantity": 4}])
        by_name = {m["name"]: m for m in get_sellable_medicines()["items"]}
        self.assertEqual(by_name["Beta"]["available_quantity"], 16)

    def test_inactive_medicine_is_hidden(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("UPDATE Medicines SET is_active = 0 WHERE medicine_id = 4")
        conn.commit()
        conn.close()
        names = [m["name"] for m in get_sellable_medicines()["items"]]
        self.assertNotIn("Delta", names)


class TestReports(SalesTestCase):

    def add_old_sale(self, medicine_id, quantity, days_ago, unit_price):
        """بيع قديم متسجل بتاريخ سابق (لاختبار الفترات)."""
        conn = sqlite3.connect(self.db_path)
        cur = conn.execute(
            "INSERT INTO Sales (sale_date, total_amount) "
            "VALUES (datetime('now', ?), ?)",
            (f"-{days_ago} day", quantity * unit_price),
        )
        batch = conn.execute(
            "SELECT batch_id FROM Medicine_Batches WHERE medicine_id = ?",
            (medicine_id,),
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO Sale_Items "
            "(sale_id, medicine_id, batch_id, quantity, unit_price) "
            "VALUES (?, ?, ?, ?, ?)",
            (cur.lastrowid, medicine_id, batch, quantity, unit_price),
        )
        conn.commit()
        conn.close()

    def test_report_periods_filter_by_date(self):
        self.add_old_sale(2, 1, days_ago=0, unit_price=20)    # النهارده
        self.add_old_sale(2, 2, days_ago=3, unit_price=20)    # خلال الأسبوع
        self.add_old_sale(2, 4, days_ago=15, unit_price=20)   # خلال الشهر
        self.add_old_sale(2, 8, days_ago=60, unit_price=20)   # برّه الشهر

        day = get_sales_report("day")
        week = get_sales_report("week")
        month = get_sales_report("month")

        self.assertEqual(day["units_sold"], 1)
        self.assertEqual(week["units_sold"], 3)
        self.assertEqual(month["units_sold"], 7)
        self.assertEqual(month["total_revenue"], 140)
        self.assertEqual(month["sales_count"], 3)
        self.assertEqual(len(month["daily"]), 3)

    def test_empty_report_is_zero(self):
        report = get_sales_report("week")
        self.assertTrue(report["success"])
        self.assertEqual(report["sales_count"], 0)
        self.assertEqual(report["units_sold"], 0)
        self.assertEqual(report["total_revenue"], 0)
        self.assertEqual(report["daily"], [])

    def test_invalid_period_is_rejected(self):
        for func in (get_sales_report, get_top_selling, get_least_selling):
            result = func("year")
            self.assertFalse(result["success"])
            self.assertEqual(result["error"], "invalid_period")

    def test_top_selling_order_and_limit(self):
        record_sale([{"medicine_id": 2, "quantity": 5}])
        record_sale([{"medicine_id": 4, "quantity": 9}])
        record_sale([{"medicine_id": 1, "quantity": 1}])

        top = get_top_selling("day", limit=2)
        names = [i["name"] for i in top["items"]]
        self.assertEqual(names, ["Delta", "Beta"])
        self.assertEqual(top["items"][0]["units_sold"], 9)
        self.assertEqual(top["items"][0]["revenue"], 360)

    def test_top_selling_excludes_unsold(self):
        record_sale([{"medicine_id": 2, "quantity": 1}])
        top = get_top_selling("day", limit=10)
        self.assertEqual([i["name"] for i in top["items"]], ["Beta"])

    def test_least_selling_puts_unsold_first(self):
        record_sale([{"medicine_id": 2, "quantity": 5}])
        record_sale([{"medicine_id": 4, "quantity": 9}])

        least = get_least_selling("day", limit=4)
        names = [i["name"] for i in least["items"]]
        # Alpha و Gamma ما اتباعوش (0، بترتيب الاسم) ثم Beta (5) ثم Delta (9)
        self.assertEqual(names, ["Alpha", "Gamma", "Beta", "Delta"])
        self.assertEqual(least["items"][0]["units_sold"], 0)

    def test_invalid_limit_is_rejected(self):
        for bad in (0, -1, "x"):
            result = get_top_selling("day", limit=bad)
            self.assertEqual(result["error"], "invalid_limit")


try:
    import flask  # noqa: F401
    HAS_FLASK = True
except ImportError:
    HAS_FLASK = False


@unittest.skipUnless(HAS_FLASK, "Flask غير منزّل")
class TestSalesRoutes(SalesTestCase):

    def setUp(self):
        super().setUp()
        from flask import Flask
        from routes.sales_routes import sales_bp

        app = Flask(
            __name__,
            template_folder=os.path.join(config.BASE_DIR, "templates"),
        )
        app.register_blueprint(sales_bp)
        self.client = app.test_client()

    def test_post_sale_returns_201_and_updates_stock(self):
        resp = self.client.post(
            "/sales", json={"items": [{"medicine_id": 2, "quantity": 2}]}
        )
        self.assertEqual(resp.status_code, 201)
        self.assertTrue(resp.get_json()["success"])
        self.assertEqual(self.stock(2), 18)

    def test_post_too_much_returns_409(self):
        resp = self.client.post(
            "/sales", json={"items": [{"medicine_id": 2, "quantity": 99}]}
        )
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.get_json()["error"], "insufficient_stock")

    def test_post_unknown_medicine_returns_404(self):
        resp = self.client.post(
            "/sales", json={"items": [{"medicine_id": 999, "quantity": 1}]}
        )
        self.assertEqual(resp.status_code, 404)

    def test_post_without_json_returns_400(self):
        resp = self.client.post("/sales", data="not json")
        self.assertEqual(resp.status_code, 400)

    def test_report_and_rankings_endpoints(self):
        self.client.post(
            "/sales", json={"items": [{"medicine_id": 2, "quantity": 2}]}
        )
        report = self.client.get("/sales/report?period=day").get_json()
        self.assertEqual(report["units_sold"], 2)

        top = self.client.get("/sales/top?period=day&limit=3").get_json()
        self.assertEqual(top["items"][0]["name"], "Beta")

        least = self.client.get("/sales/least?period=day").get_json()
        self.assertTrue(least["success"])

    def test_bad_period_returns_400(self):
        resp = self.client.get("/sales/report?period=year")
        self.assertEqual(resp.status_code, 400)

    def test_medicines_endpoint(self):
        resp = self.client.get("/sales/medicines")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(len(data["items"]), 4)

    def test_sales_page_renders_with_working_urls(self):
        resp = self.client.get("/sales")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("المبيعات", html)
        for url in ("/sales/medicines", "/sales/report", "/sales/top", "/sales/least"):
            self.assertIn(url, html)


if __name__ == "__main__":
    unittest.main()
