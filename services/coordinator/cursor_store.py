"""Durable poll cursor for the coordinator.

The coordinator advances a global cursor over chat's `created_at` so each message
activates agents exactly once. If that cursor only lived in memory, a coordinator
restart would reset it to the beginning and **re-activate every past mention** — a
wake-up storm. So it is persisted here, in the same SQLite DB as the activation
log (`BITRIX_COORD_DB`), and reloaded on startup.

Same plain-SQLite style as `activation_store`; a tiny key/value table so several
independent cursors (e.g. per source) can coexist.
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

_DEFAULT_DB = Path(__file__).parent / "data" / "activations.db"


def _db_path() -> Path:
    return Path(os.environ.get("BITRIX_COORD_DB", str(_DEFAULT_DB)))


def _connection() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    _init(conn)
    return conn


def _init(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS coordinator_cursor (
            name  TEXT PRIMARY KEY,
            value TEXT
        )
        """
    )
    conn.commit()


def get_cursor(name: str = "chat") -> str | None:
    """The last persisted cursor value for `name`, or None if never set."""
    with _connection() as conn:
        row = conn.execute(
            "SELECT value FROM coordinator_cursor WHERE name = ?", (name,)
        ).fetchone()
    return row["value"] if row else None


def set_cursor(value: str, name: str = "chat") -> None:
    """Persist the cursor for `name` (upsert)."""
    with _connection() as conn:
        conn.execute(
            "INSERT INTO coordinator_cursor (name, value) VALUES (?, ?) "
            "ON CONFLICT(name) DO UPDATE SET value = excluded.value",
            (name, value),
        )
        conn.commit()
