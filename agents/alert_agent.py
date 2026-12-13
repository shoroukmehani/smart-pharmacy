
"""Alert Agent: creates, lists, and closes pharmacy alerts."""

from config import get_connection
from agents.orders_agent import get_order_suggestions

def _build_alerts(inventory=None, expiry=None, orders=None):
    """Convert other agents' results into a common alert format."""
    alerts = []

    # Inventory alerts
    for item in inventory or []:
        status = item.get("status")

        if status not in ("Low", "Out of Stock"):
            continue

        alert_type = (
            "Out_of_Stock" if status == "Out of Stock"
            else "Low_Stock"
        )

        level = (
            "Danger" if status == "Out of Stock"
            else "Warning"
        )

        name = item.get("name", "Unknown medicine")
        quantity = item.get("available_quantity", 0)
        minimum = item.get("stock_minimum", 0)

        message = (
            f"Danger: {name} is out of stock."
            if status == "Out of Stock"
            else f"Warning: {name} stock is low "
                 f"({quantity} available; minimum is {minimum})."
        )

        alerts.append({
            "medicine_id": item["medicine_id"],
            "batch_id": None,
            "alert_type": alert_type,
            "level": level,
            "message": message,
        })

    # Expiry alerts
    for item in expiry or []:
        status = item.get("status")

        if status not in ("Expiry Near", "Expired"):
            continue

        alert_type = (
            "Expired" if status == "Expired"
            else "Expiry_Near"
        )

        level = (
            "Danger" if status == "Expired"
            else "Warning"
        )

        name = item.get("name", "Unknown medicine")
        batch_id = item.get("batch_id")
        days_left = item.get("days_left")

        if status == "Expired":
            message = (
                f"Danger: {name} batch {batch_id} has expired."
            )
        else:
            message = (
                f"Warning: {name} batch {batch_id} "
                f"expires in {days_left} day(s)."
            )

        alerts.append({
            "medicine_id": item["medicine_id"],
            "batch_id": batch_id,
            "alert_type": alert_type,
            "level": level,
            "message": message,
        })

    # Order alerts (for future integration with OrderAgent)
    for item in orders or []:
        if not item.get("suggested_quantity"):
            continue

        name = item.get("name", "Unknown medicine")
        quantity = item["suggested_quantity"]

        alerts.append({
            "medicine_id": item["medicine_id"],
            "batch_id": None,
            "alert_type": "Reorder",
            "level": "Warning",
            "message": (
                f"Warning: purchase order suggested "
                f"for {name} ({quantity} unit(s))."
            ),
        })

    return alerts


def create_alerts(inventory=None, expiry=None, orders=None):
    """
    Save alerts from other agents.
    Returns the number of newly created alerts.
    """

    if inventory is None:
        from agents.inventory_agent import get_all_inventory
        inventory = get_all_inventory()

    if expiry is None:
        from agents.expiry_agent import get_expiry_alerts
        expiry = get_expiry_alerts()

    new_alerts = _build_alerts(inventory, expiry, orders)

    conn = get_connection()

    try:
        before = conn.total_changes

        for alert in new_alerts:
            conn.execute("""
                INSERT OR IGNORE INTO Alerts
                (medicine_id, batch_id, alert_type,
                 level, message, status)
                VALUES (?, ?, ?, ?, ?, 'Open')
            """, (
                alert["medicine_id"],
                alert["batch_id"],
                alert["alert_type"],
                alert["level"],
                alert["message"],
            ))

        conn.commit()

        return conn.total_changes - before

    finally:
        conn.close()


def get_alerts(status="Open"):
    """Return alerts, newest first."""

    conn = get_connection()

    try:
        if status is None:
            rows = conn.execute("""
                SELECT a.*, m.name AS medicine_name
                FROM Alerts a
                JOIN Medicines m
                ON m.medicine_id = a.medicine_id
                ORDER BY a.created_at DESC, a.alert_id DESC
            """).fetchall()

        else:
            rows = conn.execute("""
                SELECT a.*, m.name AS medicine_name
                FROM Alerts a
                JOIN Medicines m
                ON m.medicine_id = a.medicine_id
                WHERE a.status = ?
                ORDER BY a.created_at DESC, a.alert_id DESC
            """, (status,)).fetchall()

        return [dict(row) for row in rows]

    finally:
        conn.close()


def close_alert(alert_id):
    """Close an open alert."""

    conn = get_connection()

    try:
        cursor = conn.execute("""
            UPDATE Alerts
            SET status = 'Closed',
                closed_at = datetime('now')
            WHERE alert_id = ?
            AND status = 'Open'
        """, (alert_id,))

        conn.commit()

        return cursor.rowcount == 1

    finally:
        conn.close()
def create_reorder_alerts():
    """
    Create alerts for medicines that need to be reordered.
    Does not create or approve purchase orders.
    """

    result = get_order_suggestions()

    if not result.get("success"):
        return 0

    suggestions = result.get("suggestions", [])

    if not suggestions:
        return 0

    return create_alerts(
        inventory=[],
        expiry=[],
        orders=suggestions
    )