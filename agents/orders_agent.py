"""
Orders Agent - purchase order management (owner: Member 4, Reham Alaa)

How it works:
1) The system suggests low-stock medicines. Suggested quantity =
   target quantity - available quantity - quantity already on open orders.
2) A suggestion only becomes an order when create_orders_from_suggestions()
   (or create_order()) is called, and the order is created as a Draft.
3) An order is never Approved without the pharmacist's decision, via approve_order().

Every function returns a dictionary with "success". On failure it also
includes a "message" explaining the problem.
Table and column names are never changed; only the ones in schema.sql are used.
"""
from config import get_connection

# Statuses of orders still waiting for delivery; their quantities count as incoming
OPEN_STATUSES = ("Draft", "Approved")


def _fail(message):
    return {"success": False, "message": message}


# ----------------------------------------------------------------
# 1) Suggestions
# ----------------------------------------------------------------
def calculate_suggested_quantity(target, available, pending=0):
    """Suggested quantity = target - available - already pending (never below zero)."""
    return max(target - available - pending, 0)


def get_order_suggestions():
    """
    Suggest medicines that need to be ordered.
    A medicine is suggested when available quantity <= minimum stock, after
    subtracting quantities on open orders (Draft/Approved) so the same
    medicine is not ordered twice.
    """
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT
                s.medicine_id,
                s.name,
                s.available_quantity,
                s.stock_minimum,
                s.stock_target,
                m.supplier_id,
                COALESCE(p.pending_quantity, 0) AS pending_quantity
            FROM v_medicine_stock s
            JOIN Medicines m ON m.medicine_id = s.medicine_id
            LEFT JOIN (
                SELECT i.medicine_id, SUM(i.quantity) AS pending_quantity
                FROM Purchase_Order_Items i
                JOIN Purchase_Orders o ON o.order_id = i.order_id
                WHERE o.status IN ('Draft', 'Approved')
                GROUP BY i.medicine_id
            ) p ON p.medicine_id = s.medicine_id
            WHERE s.available_quantity <= s.stock_minimum
            ORDER BY s.name
        """).fetchall()

        suggestions = []
        for r in rows:
            qty = calculate_suggested_quantity(
                r["stock_target"], r["available_quantity"], r["pending_quantity"]
            )
            if qty <= 0:
                continue
            suggestions.append({
                "medicine_id": r["medicine_id"],
                "name": r["name"],
                "supplier_id": r["supplier_id"],
                "available_quantity": r["available_quantity"],
                "pending_quantity": r["pending_quantity"],
                "stock_minimum": r["stock_minimum"],
                "stock_target": r["stock_target"],
                "suggested_quantity": qty,
            })

        return {"success": True, "suggestions": suggestions, "count": len(suggestions)}
    finally:
        conn.close()


# ----------------------------------------------------------------
# 2) Creating orders (Draft)
# ----------------------------------------------------------------
def create_order(supplier_id, items, notes=None):
    """
    Create an order with status Draft.
    items = [{"medicine_id": 1, "quantity": 20}, ...]
    supplier_id may be None if the medicine has no supplier.
    """
    if not items:
        return _fail("The order must contain at least one medicine")

    cleaned = {}
    for item in items:
        try:
            medicine_id = int(item["medicine_id"])
            quantity = int(item["quantity"])
        except (KeyError, TypeError, ValueError):
            return _fail("Invalid item data")
        if quantity <= 0:
            return _fail("Quantity must be greater than zero")
        cleaned[medicine_id] = cleaned.get(medicine_id, 0) + quantity

    conn = get_connection()
    try:
        if supplier_id is not None:
            exists = conn.execute(
                "SELECT 1 FROM Suppliers WHERE supplier_id = ?", (supplier_id,)
            ).fetchone()
            if not exists:
                return _fail("Supplier not found")

        for medicine_id in cleaned:
            exists = conn.execute(
                "SELECT 1 FROM Medicines WHERE medicine_id = ? AND is_active = 1",
                (medicine_id,),
            ).fetchone()
            if not exists:
                return _fail(f"Medicine {medicine_id} not found or inactive")

        cur = conn.execute(
            "INSERT INTO Purchase_Orders (supplier_id, status, notes) VALUES (?, 'Draft', ?)",
            (supplier_id, notes),
        )
        order_id = cur.lastrowid
        conn.executemany(
            "INSERT INTO Purchase_Order_Items (order_id, medicine_id, quantity) VALUES (?, ?, ?)",
            [(order_id, mid, qty) for mid, qty in cleaned.items()],
        )
        conn.commit()
        return {
            "success": True,
            "order_id": order_id,
            "message": "Order created as a draft, waiting for pharmacist approval",
        }
    except Exception as exc:
        conn.rollback()
        return _fail(f"Failed to create the order: {exc}")
    finally:
        conn.close()


def create_orders_from_suggestions():
    """Turn the current suggestions into Draft orders, one order per supplier."""
    result = get_order_suggestions()
    suggestions = result["suggestions"]
    if not suggestions:
        return {"success": True, "order_ids": [], "message": "No medicines need ordering right now"}

    by_supplier = {}
    for s in suggestions:
        by_supplier.setdefault(s["supplier_id"], []).append(
            {"medicine_id": s["medicine_id"], "quantity": s["suggested_quantity"]}
        )

    order_ids = []
    for supplier_id, items in by_supplier.items():
        created = create_order(supplier_id, items, notes="Order suggested automatically by the system")
        if not created["success"]:
            return created
        order_ids.append(created["order_id"])

    return {
        "success": True,
        "order_ids": order_ids,
        "message": f"Created {len(order_ids)} draft order(s), waiting for pharmacist approval",
    }


# ----------------------------------------------------------------
# 3) Edit / approve / cancel
# ----------------------------------------------------------------
def _get_status(conn, order_id):
    row = conn.execute(
        "SELECT status FROM Purchase_Orders WHERE order_id = ?", (order_id,)
    ).fetchone()
    return row["status"] if row else None


def update_item_quantity(order_id, medicine_id, quantity):
    """The pharmacist edits a quantity before approval (Draft orders only)."""
    try:
        quantity = int(quantity)
    except (TypeError, ValueError):
        return _fail("Invalid quantity")
    if quantity <= 0:
        return _fail("Quantity must be greater than zero")

    conn = get_connection()
    try:
        status = _get_status(conn, order_id)
        if status is None:
            return _fail("Order not found")
        if status != "Draft":
            return _fail("Only draft orders can be edited")

        cur = conn.execute(
            "UPDATE Purchase_Order_Items SET quantity = ? WHERE order_id = ? AND medicine_id = ?",
            (quantity, order_id, medicine_id),
        )
        if cur.rowcount == 0:
            return _fail("This medicine is not in the order")
        conn.commit()
        return {"success": True, "message": "Quantity updated"}
    finally:
        conn.close()


def approve_order(order_id, pharmacist_confirmed=False):
    """
    Approve an order. Only runs if the pharmacist explicitly confirmed
    (pharmacist_confirmed=True) and the order is a Draft.
    """
    if pharmacist_confirmed is not True:
        return _fail("An order cannot be approved without the pharmacist's approval")

    conn = get_connection()
    try:
        status = _get_status(conn, order_id)
        if status is None:
            return _fail("Order not found")
        if status != "Draft":
            return _fail("Only draft orders can be approved")

        has_items = conn.execute(
            "SELECT 1 FROM Purchase_Order_Items WHERE order_id = ?", (order_id,)
        ).fetchone()
        if not has_items:
            return _fail("The order is empty")

        conn.execute(
            "UPDATE Purchase_Orders SET status = 'Approved', approved_at = datetime('now') "
            "WHERE order_id = ?",
            (order_id,),
        )
        conn.commit()
        return {"success": True, "message": "Order approved"}
    finally:
        conn.close()


def cancel_order(order_id):
    """Cancel an order (Draft or Approved, not one already received)."""
    conn = get_connection()
    try:
        status = _get_status(conn, order_id)
        if status is None:
            return _fail("Order not found")
        if status not in OPEN_STATUSES:
            return _fail("A received or already cancelled order cannot be cancelled")

        conn.execute(
            "UPDATE Purchase_Orders SET status = 'Cancelled' WHERE order_id = ?", (order_id,)
        )
        conn.commit()
        return {"success": True, "message": "Order cancelled"}
    finally:
        conn.close()


# ----------------------------------------------------------------
# 4) Viewing orders
# ----------------------------------------------------------------
def get_orders(status=None):
    """All orders (or only one status) with supplier name and item count."""
    valid = ("Draft", "Approved", "Received", "Cancelled")
    if status is not None and status not in valid:
        return _fail("Invalid order status")

    conn = get_connection()
    try:
        query = """
            SELECT o.order_id, o.supplier_id, s.name AS supplier_name, o.status,
                   o.notes, o.created_at, o.approved_at, o.received_at,
                   COUNT(i.item_id) AS items_count
            FROM Purchase_Orders o
            LEFT JOIN Suppliers s ON s.supplier_id = o.supplier_id
            LEFT JOIN Purchase_Order_Items i ON i.order_id = o.order_id
        """
        params = ()
        if status:
            query += " WHERE o.status = ?"
            params = (status,)
        query += " GROUP BY o.order_id ORDER BY o.created_at DESC, o.order_id DESC"

        orders = [dict(r) for r in conn.execute(query, params).fetchall()]
        return {"success": True, "orders": orders, "count": len(orders)}
    finally:
        conn.close()


def get_order_details(order_id):
    """Details of a single order with its items."""
    conn = get_connection()
    try:
        order = conn.execute("""
            SELECT o.*, s.name AS supplier_name
            FROM Purchase_Orders o
            LEFT JOIN Suppliers s ON s.supplier_id = o.supplier_id
            WHERE o.order_id = ?
        """, (order_id,)).fetchone()
        if not order:
            return _fail("Order not found")

        items = conn.execute("""
            SELECT i.item_id, i.medicine_id, m.name, i.quantity
            FROM Purchase_Order_Items i
            JOIN Medicines m ON m.medicine_id = i.medicine_id
            WHERE i.order_id = ?
            ORDER BY m.name
        """, (order_id,)).fetchall()

        return {"success": True, "order": dict(order), "items": [dict(r) for r in items]}
    finally:
        conn.close()
