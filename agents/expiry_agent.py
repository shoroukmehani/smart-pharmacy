from datetime import date, datetime, timezone

from config import EXPIRY_NEAR_DAYS, get_connection


def get_today():
    return datetime.now(timezone.utc).date()


def get_days_left(expiry_date, today=None):
    today = today or get_today()
    return (date.fromisoformat(expiry_date) - today).days


def get_expiry_status(days_left, near_days=EXPIRY_NEAR_DAYS):
    if days_left < 0:
        return "Expired"
    if days_left <= near_days:
        return "Expiry Near"
    return "Valid"


def get_all_expiry(near_days=EXPIRY_NEAR_DAYS):
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT b.batch_id, b.batch_number, b.medicine_id, m.name,
                   b.quantity, b.expiry_date
            FROM Medicine_Batches b
            JOIN Medicines m ON m.medicine_id = b.medicine_id
            WHERE b.quantity > 0 AND m.is_active = 1
            ORDER BY b.expiry_date
        """).fetchall()
    finally:
        conn.close()

    today = get_today()
    result = []
    for row in rows:
        batch = dict(row)
        batch["days_left"] = get_days_left(batch["expiry_date"], today)
        batch["status"] = get_expiry_status(batch["days_left"], near_days)
        result.append(batch)
    return result


def get_expiry_alerts(near_days=EXPIRY_NEAR_DAYS):
    return [b for b in get_all_expiry(near_days) if b["status"] != "Valid"]
