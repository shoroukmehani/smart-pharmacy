"""يبني قاعدة البيانات من الصفر بأمر واحد:  python init_db.py"""
import os
import sqlite3

from config import DB_PATH, SCHEMA_PATH, SEED_PATH


def run_script(conn, path):
    with open(path, encoding="utf-8") as f:
        conn.executescript(f.read())


def main():
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)                  # نبدأ نضيف كل مرة

    conn = sqlite3.connect(DB_PATH)
    run_script(conn, SCHEMA_PATH)
    print("تم إنشاء الجداول")

    if os.path.exists(SEED_PATH):
        run_script(conn, SEED_PATH)
        print("تم تحميل البيانات التجريبية")
    else:
        print("seed_data.sql مش موجود لسه، القاعدة فاضية")

    conn.commit()
    conn.close()
    print("القاعدة جاهزة:", DB_PATH)


if __name__ == "__main__":
    main()
