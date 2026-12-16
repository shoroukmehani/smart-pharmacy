"""Persistent, idempotent message queue shared by the pharmacy agents."""
import json
from config import get_connection


def ensure_message_table():
    conn = get_connection()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS Agent_Messages (
                message_id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender TEXT NOT NULL,
                recipient TEXT NOT NULL,
                event_type TEXT NOT NULL,
                payload TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'Pending',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                processed_at TEXT,
                error TEXT
            )
        """)
        conn.execute("""CREATE INDEX IF NOT EXISTS idx_agent_messages_status
                        ON Agent_Messages(status, message_id)""")
        conn.commit()
    finally:
        conn.close()


def publish_message(sender, recipient, event_type, payload=None):
    ensure_message_table()
    serialized = json.dumps(payload or {}, ensure_ascii=False, sort_keys=True, default=str)
    conn = get_connection()
    try:
        # Avoid flooding the activity feed when a periodic scan finds the same condition.
        if event_type != "SALE_COMPLETED":
            existing = conn.execute("""
                SELECT message_id FROM Agent_Messages
                WHERE sender=? AND recipient=? AND event_type=? AND payload=?
                  AND status='Pending'
                ORDER BY message_id DESC LIMIT 1
            """, (sender, recipient, event_type, serialized)).fetchone()
            if existing:
                return existing["message_id"]
        cur = conn.execute(
            """INSERT INTO Agent_Messages(sender, recipient, event_type, payload)
               VALUES (?, ?, ?, ?)""",
            (sender, recipient, event_type, serialized))
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def get_pending_messages(limit=500):
    ensure_message_table()
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT * FROM Agent_Messages
            WHERE status='Pending' ORDER BY message_id LIMIT ?
        """, (limit,)).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                item["payload"] = json.loads(item["payload"])
            except (TypeError, ValueError):
                item["payload"] = {}
            result.append(item)
        return result
    finally:
        conn.close()


def mark_processed(message_id, error=None):
    conn = get_connection()
    try:
        conn.execute("""
            UPDATE Agent_Messages
            SET status=?, processed_at=datetime('now'), error=?
            WHERE message_id=? AND status='Pending'
        """, ("Failed" if error else "Processed", error, message_id))
        conn.commit()
    finally:
        conn.close()


def get_messages(limit=100):
    ensure_message_table()
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT message_id, sender, recipient, event_type, payload, status,
                   created_at, processed_at, error
            FROM Agent_Messages ORDER BY message_id DESC LIMIT ?
        """, (limit,)).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                item["payload"] = json.loads(item["payload"])
            except (TypeError, ValueError):
                pass
            result.append(item)
        return result
    finally:
        conn.close()
