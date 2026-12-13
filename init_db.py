"""Builds the database from scratch with one command:  python init_db.py"""
import os
import sqlite3

from config import DB_PATH, SCHEMA_PATH, SEED_PATH


def run_script(conn, path):
    with open(path, encoding="utf-8") as f:
        conn.executescript(f.read())


def main():
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)                  # start fresh every time

    conn = sqlite3.connect(DB_PATH)
    run_script(conn, SCHEMA_PATH)
    print("Tables created")

    if os.path.exists(SEED_PATH):
        run_script(conn, SEED_PATH)
        print("Sample data loaded")
    else:
        print("seed_data.sql not found yet, the database is empty")

    conn.commit()
    conn.close()
    print("Database ready:", DB_PATH)


if __name__ == "__main__":
    main()
