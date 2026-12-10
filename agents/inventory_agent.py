
from config import get_connection


def get_stock_status(quantity, minimum_stock):
    """
    Determine the medicine stock status.
    """

    if quantity <= 0:
        return "Out of Stock"

    elif quantity <= minimum_stock:
        return "Low"

    else:
        return "Available"


def get_all_inventory():
    """
    Get all active medicines with their available quantity and status.
    """

    conn = get_connection()

    try:
        rows = conn.execute("""
            SELECT
                medicine_id,
                name,
                available_quantity,
                stock_minimum,
                stock_target
            FROM v_medicine_stock
            ORDER BY name
        """).fetchall()

        inventory = []

        for row in rows:
            quantity = row["available_quantity"]
            minimum_stock = row["stock_minimum"]

            medicine = {
                "medicine_id": row["medicine_id"],
                "name": row["name"],
                "available_quantity": quantity,
                "stock_minimum": minimum_stock,
                "stock_target": row["stock_target"],
                "status": get_stock_status(
                    quantity,
                    minimum_stock
                )
            }

            inventory.append(medicine)

        return inventory

    finally:
        conn.close()
