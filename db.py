# ============================================================
# db.py — MemoryMate V3  Database Setup
# ============================================================

import sqlite3


def init_db():
    conn = sqlite3.connect("memorymate.db")
    cur  = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            username      TEXT UNIQUE NOT NULL,
            email         TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at    TEXT DEFAULT (datetime('now'))
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS conversations (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    TEXT NOT NULL,
            user_msg   TEXT NOT NULL,
            ai_msg     TEXT NOT NULL,
            category   TEXT DEFAULT 'General',
            session_id TEXT,
            timestamp  TEXT DEFAULT (datetime('now'))
        )
    """)

    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_conv_user_time
        ON conversations (user_id, timestamp DESC)
    """)

    conn.commit()
    conn.close()
    print("[DB] MemoryMate database ready.")


if __name__ == "__main__":
    init_db()
