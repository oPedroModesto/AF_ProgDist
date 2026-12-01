import json
import sqlite3
from pathlib import Path
from typing import List

from shared.config import AUDIT_DB_PATH


def get_connection() -> sqlite3.Connection:
    Path(AUDIT_DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(AUDIT_DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                order_id INTEGER NOT NULL,
                user_email TEXT NOT NULL,
                summary TEXT NOT NULL,
                node_id TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def record_event(
    topic: str,
    order_id: int,
    user_email: str,
    summary: str,
    node_id: str,
    payload: dict,
    created_at: str,
) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO audit_events (topic, order_id, user_email, summary, node_id, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (topic, order_id, user_email, summary, node_id, json.dumps(payload, ensure_ascii=False), created_at),
        )
        conn.commit()


def list_recent_events(limit: int = 40) -> List[dict]:
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, topic, order_id, user_email, summary, node_id, created_at
            FROM audit_events
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
