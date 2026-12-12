from config import get_connection

PERIOD_DAYS = {"day": 1, "week": 7, "month": 30}


def _fail(error, message, **extra):
    result = {"success": False, "error": error, "message": message}
    result.update(extra)
    return result


class _SaleError(Exception):

    def __init__(self, result):
        super().__init__(result["message"])
        self.result = result


def _to_int(value):
    """
    Convert an int or a numeric string to int, otherwise return None.
    """

    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def _normalize_items(items):
    """
    Validate sale items and merge repeated medicines into {medicine_id: quantity}.
    """

    if not isinstance(items, (list, tuple)) or not items:
        raise _SaleError(_fail("empty_sale", "At least one item is required"))

    merged = {}
    for item in items:
        if not isinstance(item, dict):
            raise _SaleError(_fail("invalid_item", "Invalid item format"))

        medicine_id = _to_int(item.get("medicine_id"))
        quantity = _to_int(item.get("quantity"))

        if medicine_id is None:
            raise _SaleError(_fail("invalid_item", "Invalid medicine_id"))
        if quantity is None or quantity <= 0:
            raise _SaleError(
                _fail("invalid_quantity",
                      "Quantity must be a whole number greater than zero",
                      medicine_id=medicine_id)
            )
        merged[medicine_id] = merged.get(medicine_id, 0) + quantity
    return merged


def _plan_medicine(conn, medicine_id, quantity):
    """
    Build the FEFO deduction plan for one medicine without writing anything.
    """

    med = conn.execute(
        "SELECT medicine_id, name, unit_price, is_active "
        "FROM Medicines WHERE medicine_id = ?",
        (medicine_id,),
    ).fetchone()

    if med is None or not med["is_active"]:
        raise _SaleError(
            _fail("medicine_not_found", "Medicine not found or inactive",
                  medicine_id=medicine_id)
        )

    batches = conn.execute(
        """
        SELECT batch_id, quantity, expiry_date
        FROM Medicine_Batches
        WHERE medicine_id = ?
          AND quantity > 0
          AND expiry_date >= date('now')
        ORDER BY expiry_date, batch_id
        """,
        (medicine_id,),
    ).fetchall()

    available = sum(b["quantity"] for b in batches)

    if quantity > available:
        expired = conn.execute(
            "SELECT COALESCE(SUM(quantity), 0) FROM Medicine_Batches "
            "WHERE medicine_id = ? AND expiry_date < date('now')",
            (medicine_id,),
        ).fetchone()[0]

        if available == 0 and expired > 0:
            raise _SaleError(
                _fail("expired_stock",
                      f"All available stock of {med['name']} is expired",
                      medicine_id=medicine_id, available=0)
            )
        raise _SaleError(
            _fail("insufficient_stock",
                  f"Requested quantity of {med['name']} exceeds available stock ({available})",
                  medicine_id=medicine_id, requested=quantity, available=available)
        )

    allocations = []
    remaining = quantity
    for batch in batches:
        if remaining == 0:
            break
        take = min(batch["quantity"], remaining)
        allocations.append({"batch_id": batch["batch_id"], "quantity": take})
        remaining -= take

    return {
        "medicine_id": med["medicine_id"],
        "name": med["name"],
        "unit_price": med["unit_price"],
        "quantity": quantity,
        "batches": allocations,
    }


def get_sellable_medicines():
    """
    Get all active medicines with their price and available quantity.
    """

    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT m.medicine_id, m.name, m.unit_price, v.available_quantity
            FROM Medicines m
            JOIN v_medicine_stock v ON v.medicine_id = m.medicine_id
            ORDER BY m.name
            """
        ).fetchall()
        return {
            "success": True,
            "items": [
                {"medicine_id": r["medicine_id"], "name": r["name"],
                 "unit_price": r["unit_price"],
                 "available_quantity": r["available_quantity"]}
                for r in rows
            ],
        }
    finally:
        conn.close()


def record_sale(items):
    """
    Record a sale in one transaction, deducting stock from the earliest
    expiring batches first (FEFO). If any item fails, nothing is saved.

    items: [{"medicine_id": 1, "quantity": 2}, ...]
    """

    conn = get_connection()
    conn.isolation_level = None

    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            merged = _normalize_items(items)
            plans = [_plan_medicine(conn, mid, qty) for mid, qty in merged.items()]

            total = round(sum(p["quantity"] * p["unit_price"] for p in plans), 2)
            cursor = conn.execute(
                "INSERT INTO Sales (total_amount) VALUES (?)", (total,)
            )
            sale_id = cursor.lastrowid

            for plan in plans:
                for alloc in plan["batches"]:
                    updated = conn.execute(
                        "UPDATE Medicine_Batches SET quantity = quantity - ? "
                        "WHERE batch_id = ? AND quantity >= ?",
                        (alloc["quantity"], alloc["batch_id"], alloc["quantity"]),
                    )
                    if updated.rowcount != 1:
                        raise _SaleError(
                            _fail("stock_changed",
                                  "Stock changed during the sale, please try again",
                                  medicine_id=plan["medicine_id"])
                        )
                    conn.execute(
                        "INSERT INTO Sale_Items "
                        "(sale_id, medicine_id, batch_id, quantity, unit_price) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (sale_id, plan["medicine_id"], alloc["batch_id"],
                         alloc["quantity"], plan["unit_price"]),
                    )

            conn.execute("COMMIT")
        except _SaleError as err:
            conn.execute("ROLLBACK")
            return err.result
        except Exception as err:
            conn.execute("ROLLBACK")
            return _fail("db_error", f"Database error: {err}")

        return {
            "success": True,
            "sale_id": sale_id,
            "total_amount": total,
            "items": [
                {
                    "medicine_id": p["medicine_id"],
                    "name": p["name"],
                    "quantity": p["quantity"],
                    "unit_price": p["unit_price"],
                    "line_total": round(p["quantity"] * p["unit_price"], 2),
                    "batches": p["batches"],
                }
                for p in plans
            ],
        }
    finally:
        conn.close()


def _period_offset(period):
    days = PERIOD_DAYS.get(period)
    return None if days is None else f"-{days - 1} day"


def _bad_period(period):
    return _fail("invalid_period",
                 "Period must be day, week or month",
                 period=period)


def get_sales_report(period="day"):
    """
    Get sales totals and a daily breakdown for day, week or month.
    """

    offset = _period_offset(period)
    if offset is None:
        return _bad_period(period)

    conn = get_connection()
    try:
        dates = conn.execute(
            "SELECT date('now', ?) AS from_date, date('now') AS to_date", (offset,)
        ).fetchone()

        totals = conn.execute(
            """
            SELECT COUNT(DISTINCT s.sale_id)                     AS sales_count,
                   COALESCE(SUM(si.quantity), 0)                 AS units_sold,
                   COALESCE(SUM(si.quantity * si.unit_price), 0) AS total_revenue
            FROM Sales s
            LEFT JOIN Sale_Items si ON si.sale_id = s.sale_id
            WHERE date(s.sale_date) >= date('now', ?)
            """,
            (offset,),
        ).fetchone()

        daily_rows = conn.execute(
            """
            SELECT date(s.sale_date)                         AS day,
                   COALESCE(SUM(si.quantity), 0)             AS units,
                   COALESCE(SUM(si.quantity * si.unit_price), 0) AS revenue
            FROM Sales s
            LEFT JOIN Sale_Items si ON si.sale_id = s.sale_id
            WHERE date(s.sale_date) >= date('now', ?)
            GROUP BY date(s.sale_date)
            ORDER BY day
            """,
            (offset,),
        ).fetchall()

        return {
            "success": True,
            "period": period,
            "from_date": dates["from_date"],
            "to_date": dates["to_date"],
            "sales_count": totals["sales_count"],
            "units_sold": totals["units_sold"],
            "total_revenue": round(totals["total_revenue"], 2),
            "daily": [
                {"date": r["day"], "units": r["units"],
                 "revenue": round(r["revenue"], 2)}
                for r in daily_rows
            ],
        }
    finally:
        conn.close()


def _ranking(period, limit, descending):
    offset = _period_offset(period)
    if offset is None:
        return _bad_period(period)

    limit = _to_int(limit)
    if limit is None or limit <= 0:
        return _fail("invalid_limit", "limit must be a whole number greater than zero")

    order = "DESC" if descending else "ASC"
    having = "HAVING units_sold > 0" if descending else ""

    conn = get_connection()
    try:
        rows = conn.execute(
            f"""
            SELECT m.medicine_id,
                   m.name,
                   COALESCE(SUM(sold.quantity), 0)                   AS units_sold,
                   COALESCE(SUM(sold.quantity * sold.unit_price), 0) AS revenue
            FROM Medicines m
            LEFT JOIN (
                SELECT si.medicine_id, si.quantity, si.unit_price
                FROM Sale_Items si
                JOIN Sales s ON s.sale_id = si.sale_id
                WHERE date(s.sale_date) >= date('now', ?)
            ) sold ON sold.medicine_id = m.medicine_id
            WHERE m.is_active = 1
            GROUP BY m.medicine_id
            {having}
            ORDER BY units_sold {order}, m.name
            LIMIT ?
            """,
            (offset, limit),
        ).fetchall()

        return {
            "success": True,
            "period": period,
            "items": [
                {"medicine_id": r["medicine_id"], "name": r["name"],
                 "units_sold": r["units_sold"], "revenue": round(r["revenue"], 2)}
                for r in rows
            ],
        }
    finally:
        conn.close()


def get_top_selling(period="month", limit=5):
    """
    Get the best selling medicines in the period (sold medicines only).
    """

    return _ranking(period, limit, descending=True)


def get_least_selling(period="month", limit=5):
    """
    Get the least selling medicines in the period (includes unsold ones).
    """

    return _ranking(period, limit, descending=False)
