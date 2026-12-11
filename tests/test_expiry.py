import unittest
from datetime import date, timedelta

from agents.expiry_agent import get_days_left, get_expiry_status


class TestExpiry(unittest.TestCase):

    def status_after(self, days):
        today = date(2026, 1, 1)
        expiry = (today + timedelta(days=days)).isoformat()
        return get_expiry_status(get_days_left(expiry, today), 30)

    def test_expires_in_20_days(self):
        self.assertEqual(self.status_after(20), "Expiry Near")

    def test_exactly_30_days(self):
        self.assertEqual(self.status_after(30), "Expiry Near")

    def test_31_days(self):
        self.assertEqual(self.status_after(31), "Valid")

    def test_expires_today(self):
        self.assertEqual(self.status_after(0), "Expiry Near")

    def test_expired_yesterday(self):
        self.assertEqual(self.status_after(-1), "Expired")

    def test_custom_near_days(self):
        self.assertEqual(get_expiry_status(45, near_days=60), "Expiry Near")


if __name__ == "__main__":
    unittest.main()
