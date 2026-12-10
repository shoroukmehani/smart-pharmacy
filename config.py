"""إعدادات Smart Pharmacy - كل الفريق بيستورد من هنا."""
import os
import sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DB_PATH = os.path.join(BASE_DIR, "pharmacy.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "database", "schema.sql")
SEED_PATH = os.path.join(BASE_DIR, "database", "seed_data.sql")

# عدد الأيام اللي قبلها الدواء يعتبر "قريب الانتهاء" (قابل للتعديل)
EXPIRY_NEAR_DAYS = 30


def get_connection():
    """افتح اتصال بالقاعدة. كل الأعضاء يستخدموا الدالة دي بس."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row          # الصف يتقري بالاسم: row["name"]
    conn.execute("PRAGMA foreign_keys = ON")
    return conn
