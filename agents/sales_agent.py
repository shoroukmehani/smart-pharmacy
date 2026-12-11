"""
Sales Agent - العضو 5

المسؤوليات:
1. تسجيل البيع والخصم من أقرب تشغيلة انتهاءً (FEFO) داخل transaction واحدة.
2. منع بيع دواء منتهي أو كمية أكبر من المتاح.
3. تقارير اليوم والأسبوع والشهر، والأكثر والأقل مبيعًا.

كل الدوال بترجع dictionaries:
    نجاح: {"success": True, ...}
    فشل : {"success": False, "error": "<كود>", "message": "<سبب بالعربي>"}
"""
from config import get_connection

# عدد الأيام للخلف (شامل النهارده) لكل فترة. الفترات متحركة مش تقويمية.
# day = النهارده فقط | week = آخر 7 أيام | month = آخر 30 يوم
PERIOD_DAYS = {"day": 1, "week": 7, "month": 30}


# ---------------------------------------------------------------------
# أدوات داخلية
# ---------------------------------------------------------------------
def _fail(error, message, **extra):
    result = {"success": False, "error": error, "message": message}
    result.update(extra)
    return result


class _SaleError(Exception):
    """بتترفع جوه الـ transaction عشان نعمل rollback ونرجع الرد."""

    def __init__(self, result):
        super().__init__(result["message"])
        self.result = result


def _to_int(value):
    """يقبل int أو نص رقمي ('3'). يرجع None لو القيمة مش عدد صحيح."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def _normalize_items(items):
    """يتحقق من الأصناف ويدمج تكرار نفس الدواء. يرجع {medicine_id: quantity}."""
    if not isinstance(items, (list, tuple)) or not items:
        raise _SaleError(_fail("empty_sale", "لازم تحدد دواء واحد على الأقل"))

    merged = {}
    for item in items:
        if not isinstance(item, dict):
            raise _SaleError(_fail("invalid_item", "صيغة الصنف غير صحيحة"))

        medicine_id = _to_int(item.get("medicine_id"))
        quantity = _to_int(item.get("quantity"))

        if medicine_id is None:
            raise _SaleError(_fail("invalid_item", "medicine_id غير صحيح"))
        if quantity is None or quantity <= 0:
            raise _SaleError(
                _fail("invalid_quantity", "الكمية لازم تكون عدد صحيح أكبر من صفر",
                      medicine_id=medicine_id)
            )
        merged[medicine_id] = merged.get(medicine_id, 0) + quantity
    return merged


def _plan_medicine(conn, medicine_id, quantity):
    """يجهز خطة الخصم FEFO لدواء واحد من غير ما يكتب في القاعدة."""
    med = conn.execute(
        "SELECT medicine_id, name, unit_price, is_active "
        "FROM Medicines WHERE medicine_id = ?",
        (medicine_id,),
    ).fetchone()

    if med is None or not med["is_active"]:
        raise _SaleError(
            _fail("medicine_not_found", "الدواء غير موجود أو غير مفعّل",
                  medicine_id=medicine_id)
        )

    # التشغيلات الصالحة بترتيب FEFO (نفس شرط v_medicine_stock)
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
                      f"كل المتاح من {med['name']} منتهي الصلاحية ومينفعش يتباع",
                      medicine_id=medicine_id, available=0)
            )
        raise _SaleError(
            _fail("insufficient_stock",
                  f"الكمية المطلوبة من {med['name']} أكبر من المتاح ({available})",
                  medicine_id=medicine_id, requested=quantity, available=available)
        )

    # توزيع الكمية على التشغيلات من الأقرب انتهاءً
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


# ---------------------------------------------------------------------
# 0) الأدوية المتاحة للبيع (لفورم البيع)
# ---------------------------------------------------------------------
def get_sellable_medicines():
    """
    كل الأدوية المفعّلة مع السعر والكمية المتاحة (من v_medicine_stock).
    الكمية 0 معناها مينفعش تتباع (نافد أو كله منتهي).

    {"success": True, "items": [{"medicine_id", "name", "unit_price",
                                 "available_quantity"}]}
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


# ---------------------------------------------------------------------
# 1) تسجيل البيع
# ---------------------------------------------------------------------
def record_sale(items):
    """
    يسجل عملية بيع كاملة (فاتورة) في transaction واحدة.

    items: [{"medicine_id": 1, "quantity": 2}, ...]

    لو أي صنف فشل (منتهي / كمية أكبر من المتاح / دواء مش موجود)
    العملية كلها بتتلغى ومفيش أي تغيير بيحصل في القاعدة.

    نجاح:
        {"success": True, "sale_id": 7, "total_amount": 108.0,
         "items": [{"medicine_id", "name", "quantity", "unit_price",
                    "line_total", "batches": [{"batch_id", "quantity"}]}]}
    """
    conn = get_connection()
    conn.isolation_level = None  # إدارة الـ transaction يدويًا

    try:
        conn.execute("BEGIN IMMEDIATE")  # يقفل الكتابة عشان مفيش بيعتين يتعارضوا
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
                                  "المخزون اتغير أثناء البيع، حاول تاني",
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
        except Exception as err:  # أي خطأ غير متوقع: نلغي كل حاجة
            conn.execute("ROLLBACK")
            return _fail("db_error", f"حصل خطأ في قاعدة البيانات: {err}")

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


# ---------------------------------------------------------------------
# 2) التقارير
# ---------------------------------------------------------------------
def _period_offset(period):
    """يرجع '-N day' للاستخدام في date('now', ?) أو None لو الفترة غلط."""
    days = PERIOD_DAYS.get(period)
    return None if days is None else f"-{days - 1} day"


def _bad_period(period):
    return _fail("invalid_period",
                 "الفترة لازم تكون day أو week أو month",
                 period=period)


def get_sales_report(period="day"):
    """
    تقرير المبيعات لفترة (day / week / month).

    {"success": True, "period": "day", "from_date": "...", "to_date": "...",
     "sales_count": 3, "units_sold": 9, "total_revenue": 340.0,
     "daily": [{"date": "2026-12-10", "units": 9, "revenue": 340.0}]}

    "daily" جاهزة لرسم Chart.js.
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
            SELECT COUNT(DISTINCT s.sale_id)                    AS sales_count,
                   COALESCE(SUM(si.quantity), 0)                AS units_sold,
                   COALESCE(SUM(si.quantity * si.unit_price), 0) AS total_revenue
            FROM Sales s
            LEFT JOIN Sale_Items si ON si.sale_id = s.sale_id
            WHERE date(s.sale_date) >= date('now', ?)
            """,
            (offset,),
        ).fetchone()

        daily_rows = conn.execute(
            """
            SELECT date(s.sale_date)                       AS day,
                   COALESCE(SUM(si.quantity), 0)           AS units,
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
        return _fail("invalid_limit", "limit لازم يكون عدد صحيح أكبر من صفر")

    order = "DESC" if descending else "ASC"
    # الأكثر مبيعًا: الأدوية اللي اتباعت بس.
    # الأقل مبيعًا: كل الأدوية المفعّلة، فاللي ما اتباعش (0) بيظهر الأول.
    having = "HAVING units_sold > 0" if descending else ""

    conn = get_connection()
    try:
        rows = conn.execute(
            f"""
            SELECT m.medicine_id,
                   m.name,
                   COALESCE(SUM(sold.quantity), 0)                  AS units_sold,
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
    """الأكثر مبيعًا في الفترة (الأدوية اللي اتباعت بس)، من الأكبر للأصغر."""
    return _ranking(period, limit, descending=True)


def get_least_selling(period="month", limit=5):
    """الأقل مبيعًا في الفترة (يشمل الأدوية اللي ما اتباعتش خالص)."""
    return _ranking(period, limit, descending=False)
