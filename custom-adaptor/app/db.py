"""
Tiny SQLite-backed store for the "custom notes" adaptor.

Unlike the other adaptors (which just serve static demo data), this one is
genuinely read/write: it's the backing store for employee-authored text
that isn't owned by any real subunit PMS. Kept as plain stdlib sqlite3
rather than SQLAlchemy since the schema is a single table.
"""

import json
import os
import sqlite3
from pathlib import Path
from threading import Lock

DB_PATH = os.environ.get("CUSTOM_DB_PATH", "/data/custom.db")
Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)

_lock = Lock()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _lock, _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS entries (
                local_id TEXT PRIMARY KEY,
                title TEXT,
                description TEXT,
                pi TEXT,
                assignees_json TEXT,
                status TEXT,
                updated_at TEXT
            )
            """
        )


def _row_to_entry(row: sqlite3.Row) -> dict:
    return {
        "local_id": row["local_id"],
        "title": row["title"] or None,
        "description": row["description"] or None,
        "pi": row["pi"] or None,
        "assignees": json.loads(row["assignees_json"]) if row["assignees_json"] else [],
        "status": row["status"] or None,
        "updated_at": row["updated_at"],
    }


def get_entry(local_id: str) -> dict | None:
    with _lock, _connect() as conn:
        row = conn.execute("SELECT * FROM entries WHERE local_id = ?", (local_id,)).fetchone()
    return _row_to_entry(row) if row is not None else None


def count_entries() -> int:
    with _lock, _connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]


def put_entry(local_id: str, fields: dict, now: str) -> dict:
    """Full replace of the entry's fields (not a merge) - the edit form
    always submits every field together, pre-filled with current values."""
    with _lock, _connect() as conn:
        conn.execute(
            """
            INSERT INTO entries (local_id, title, description, pi, assignees_json, status, updated_at)
            VALUES (:local_id, :title, :description, :pi, :assignees_json, :status, :updated_at)
            ON CONFLICT(local_id) DO UPDATE SET
                title=excluded.title,
                description=excluded.description,
                pi=excluded.pi,
                assignees_json=excluded.assignees_json,
                status=excluded.status,
                updated_at=excluded.updated_at
            """,
            {
                "local_id": local_id,
                "title": fields.get("title") or None,
                "description": fields.get("description") or None,
                "pi": fields.get("pi") or None,
                "assignees_json": json.dumps(fields.get("assignees") or []),
                "status": fields.get("status") or None,
                "updated_at": now,
            },
        )
    return get_entry(local_id)
