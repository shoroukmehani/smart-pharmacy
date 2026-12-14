"""Smart Pharmacy settings - the whole team imports from here."""
import os
import sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DB_PATH = os.path.join(BASE_DIR, "pharmacy.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "database", "schema.sql")
SEED_PATH = os.path.join(BASE_DIR, "database", "seed_data.sql")

# Number of days before expiry at which a medicine counts as "near expiry" (adjustable)
EXPIRY_NEAR_DAYS = 30


def get_connection():
    """Open a connection to the database. All members should use only this function."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row          # rows can be read by name: row["name"]
    conn.execute("PRAGMA foreign_keys = ON")
    return conn
