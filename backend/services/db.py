"""SQLite persistence for analyses and their chat transcripts.

Single file DB (backend/data.db), stdlib sqlite3 only — no ORM needed
for this small a schema.
"""
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data.db"


@contextmanager
def _db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with _db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS analyses (
                id TEXT PRIMARY KEY,
                diagram_type TEXT NOT NULL,
                data TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                analysis_id TEXT NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)


def save_analysis(diagram_type: str, data: dict) -> str:
    analysis_id = uuid.uuid4().hex[:12]
    with _db() as conn:
        conn.execute(
            "INSERT INTO analyses (id, diagram_type, data, created_at) VALUES (?, ?, ?, ?)",
            (analysis_id, diagram_type, json.dumps(data), datetime.now(timezone.utc).isoformat()),
        )
    return analysis_id


def list_analyses(limit: int = 50) -> list[dict]:
    with _db() as conn:
        rows = conn.execute(
            "SELECT id, diagram_type, created_at FROM analyses ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_analysis(analysis_id: str) -> dict | None:
    with _db() as conn:
        row = conn.execute(
            "SELECT id, diagram_type, data, created_at FROM analyses WHERE id = ?",
            (analysis_id,),
        ).fetchone()
        if row is None:
            return None
        messages = conn.execute(
            "SELECT role, content, created_at FROM chat_messages WHERE analysis_id = ? ORDER BY id ASC",
            (analysis_id,),
        ).fetchall()

    result = dict(row)
    result["data"] = json.loads(result["data"])
    result["chat_messages"] = [dict(m) for m in messages]
    return result


def delete_analysis(analysis_id: str) -> bool:
    with _db() as conn:
        cur = conn.execute("DELETE FROM analyses WHERE id = ?", (analysis_id,))
    return cur.rowcount > 0


def save_chat_message(analysis_id: str, role: str, content: str) -> None:
    with _db() as conn:
        conn.execute(
            "INSERT INTO chat_messages (analysis_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (analysis_id, role, content, datetime.now(timezone.utc).isoformat()),
        )
