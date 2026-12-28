"""SQLite database initialization and connection helpers."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator

from app.config import settings


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection configured with Row factory."""
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    """Initialize core SQLite tables for TIGER AI."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS app_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            """
        )
        conn.execute(
            """
            INSERT INTO app_metadata (key, value)
            VALUES ('app_name', 'TIGER AI')
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = datetime('now');
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL DEFAULT 'default',
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                model TEXT,
                language TEXT DEFAULT 'auto',
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_chat_messages_session
            ON chat_messages (session_id, id);
            """
        )


def check_db_health() -> dict[str, str]:
    """Verify SQLite connectivity and return basic metadata."""
    with get_connection() as conn:
        conn.execute("SELECT 1;").fetchone()
        row = conn.execute(
            "SELECT value FROM app_metadata WHERE key = 'app_name';"
        ).fetchone()
        app_name = row["value"] if row else settings.app_name
    return {"status": "connected", "app_name": app_name}


def add_chat_message(
    session_id: str,
    role: str,
    content: str,
    model: str | None = None,
    language: str = "auto",
) -> dict[str, Any]:
    """Persist a chat message to SQLite and return the stored record."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO chat_messages (session_id, role, content, model, language)
            VALUES (?, ?, ?, ?, ?);
            """,
            (session_id, role, content, model, language),
        )
        row = conn.execute(
            """
            SELECT id, session_id, role, content, model, language, created_at
            FROM chat_messages
            WHERE id = ?;
            """,
            (cursor.lastrowid,),
        ).fetchone()
    return dict(row) if row else {}


def get_chat_history(
    session_id: str = "default", limit: int = 50
) -> list[dict[str, Any]]:
    """Fetch chronological chat history for a session."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, session_id, role, content, model, language, created_at
            FROM chat_messages
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?;
            """,
            (session_id, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def clear_chat_history(session_id: str = "default") -> int:
    """Delete chat messages for a session and return deleted row count."""
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM chat_messages WHERE session_id = ?;",
            (session_id,),
        )
        return cursor.rowcount
