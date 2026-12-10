
import unittest

from agents.inventory_agent import get_stock_status


class TestInventory(unittest.TestCase):

    def test_available_stock(self):
        self.assertEqual(
            get_stock_status(20, 5),
            "Available"
        )

    def test_low_stock(self):
        self.assertEqual(
            get_stock_status(4, 5),
            "Low"
        )

    def test_stock_equal_to_minimum(self):
        self.assertEqual(
            get_stock_status(5, 5),
            "Low"
        )

    def test_out_of_stock(self):
        self.assertEqual(
            get_stock_status(0, 5),
            "Out of Stock"
        )


if __name__ == "__main__":
    unittest.main()
