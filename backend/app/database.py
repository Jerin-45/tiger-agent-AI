"""SQLite database initialization and connection helpers."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator

from app.config import settings

MEMORY_CATEGORIES = (
    "preference",
    "client",
    "project",
    "task",
    "execution_result",
)

CREDENTIAL_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("google_api_key", re.compile(r"AIza[0-9A-Za-z\-_]{20,}")),
    ("api_secret_key", re.compile(r"sk-[0-9A-Za-z\-_]{16,}")),
    ("github_token", re.compile(r"gh[pousr]_[0-9A-Za-z]{20,}")),
    ("bearer_token", re.compile(r"(?i)Bearer\s+[0-9A-Za-z\-_.=]{12,}")),
    (
        "credential_assignment",
        re.compile(r"(?i)(password|passwd|secret|api_key|token)\s*[:=]\s*\S+"),
    ),
]


def sanitize_memory_text(text: str) -> tuple[str, list[str]]:
    """Strip passwords, API keys, and tokens before storing in SQLite memory."""
    cleaned = text
    redacted: list[str] = []
    for label, pattern in CREDENTIAL_PATTERNS:
        if pattern.search(cleaned):
            redacted.append(label)
            cleaned = pattern.sub(f"[REDACTED:{label}]", cleaned)
    return cleaned, redacted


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
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS control_permissions (
                permission_key TEXT PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            """
        )
        default_permissions = {
            "allow_apps": 1,
            "allow_folders": 1,
            "allow_input": 0,
            "allow_screenshots": 0,
            "allow_files": 1,
            "allow_terminal": 0,
            "allow_cloud_vision": 0,
            "allow_browser": 1,
            "allow_camera_capture": 0,
        }
        for key, default_val in default_permissions.items():
            conn.execute(
                """
                INSERT INTO control_permissions (permission_key, enabled)
                VALUES (?, ?)
                ON CONFLICT(permission_key) DO NOTHING;
                """,
                (key, default_val),
            )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS control_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                arguments_json TEXT NOT NULL,
                risk_level TEXT NOT NULL,
                status TEXT NOT NULL,
                result_summary TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS memory_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL CHECK(category IN ('preference', 'client', 'project', 'task', 'execution_result')),
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                tags TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_memory_items_category
            ON memory_items (category, updated_at);
            """
        )
        from app.email_db import init_email_tables
        from app.freelance_db import init_freelance_tables
        from app.meta_ads_db import init_meta_ads_tables

        init_freelance_tables(conn)
        init_meta_ads_tables(conn)
        init_email_tables(conn)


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
    """Persist a sanitized chat message to SQLite and return the stored record."""
    safe_content, _ = sanitize_memory_text(content)
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO chat_messages (session_id, role, content, model, language)
            VALUES (?, ?, ?, ?, ?);
            """,
            (session_id, role, safe_content, model, language),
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


def get_control_permissions() -> dict[str, bool]:
    """Return all computer control permission flags from SQLite."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT permission_key, enabled FROM control_permissions ORDER BY permission_key;"
        ).fetchall()
    return {row["permission_key"]: bool(row["enabled"]) for row in rows}


def set_control_permission(permission_key: str, enabled: bool) -> dict[str, bool]:
    """Update a computer control permission flag in SQLite."""
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO control_permissions (permission_key, enabled, updated_at)
            VALUES (?, ?, datetime('now'))
            ON CONFLICT(permission_key) DO UPDATE SET
                enabled = excluded.enabled,
                updated_at = datetime('now');
            """,
            (permission_key, 1 if enabled else 0),
        )
    return get_control_permissions()


def add_control_log(
    action_id: str,
    tool_name: str,
    arguments: dict[str, Any],
    risk_level: str,
    status: str,
    result_summary: str,
) -> dict[str, Any]:
    """Persist a computer control audit log entry in SQLite."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO control_logs (
                action_id, tool_name, arguments_json, risk_level, status, result_summary
            )
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (
                action_id,
                tool_name,
                json.dumps(arguments, ensure_ascii=False),
                risk_level,
                status,
                result_summary,
            ),
        )
        row = conn.execute(
            """
            SELECT id, action_id, tool_name, arguments_json, risk_level, status, result_summary, created_at
            FROM control_logs
            WHERE id = ?;
            """,
            (cursor.lastrowid,),
        ).fetchone()
    return dict(row) if row else {}


def get_control_logs(limit: int = 50) -> list[dict[str, Any]]:
    """Return recent computer control audit logs (newest first)."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, action_id, tool_name, arguments_json, risk_level, status, result_summary, created_at
            FROM control_logs
            ORDER BY id DESC
            LIMIT ?;
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def clear_control_logs() -> int:
    """Clear computer control audit logs and return deleted row count."""
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM control_logs;")
        return cursor.rowcount


def create_memory_item(
    category: str,
    title: str,
    content: str,
    tags: str = "",
    status: str = "active",
) -> dict[str, Any]:
    """Store a sanitized personal memory item in SQLite."""
    if category not in MEMORY_CATEGORIES:
        raise ValueError(f"Unsupported memory category: {category}")

    safe_title, redacted_title = sanitize_memory_text(title.strip())
    safe_content, redacted_content = sanitize_memory_text(content.strip())
    safe_tags, _ = sanitize_memory_text(tags.strip())
    redacted = sorted(set(redacted_title + redacted_content))

    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO memory_items (category, title, content, tags, status)
            VALUES (?, ?, ?, ?, ?);
            """,
            (category, safe_title, safe_content, safe_tags, status.strip() or "active"),
        )
        row = conn.execute(
            """
            SELECT id, category, title, content, tags, status, created_at, updated_at
            FROM memory_items
            WHERE id = ?;
            """,
            (cursor.lastrowid,),
        ).fetchone()
    item = dict(row) if row else {}
    item["redacted_fields"] = redacted
    return item


def list_memory_items(
    category: str | None = None,
    query: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """List or search stored memory items."""
    sql = """
        SELECT id, category, title, content, tags, status, created_at, updated_at
        FROM memory_items
        WHERE 1=1
    """
    params: list[Any] = []
    if category and category in MEMORY_CATEGORIES:
        sql += " AND category = ?"
        params.append(category)
    if query and query.strip():
        like = f"%{query.strip()}%"
        sql += " AND (title LIKE ? OR content LIKE ? OR tags LIKE ?)"
        params.extend([like, like, like])
    sql += " ORDER BY updated_at DESC, id DESC LIMIT ?;"
    params.append(limit)

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


def update_memory_item(
    item_id: int,
    *,
    category: str | None = None,
    title: str | None = None,
    content: str | None = None,
    tags: str | None = None,
    status: str | None = None,
) -> dict[str, Any] | None:
    """Update an existing memory item in SQLite."""
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT * FROM memory_items WHERE id = ?;", (item_id,)
        ).fetchone()
        if not existing:
            return None

        next_category = category if category in MEMORY_CATEGORIES else existing["category"]
        raw_title = title.strip() if title is not None else existing["title"]
        raw_content = content.strip() if content is not None else existing["content"]
        raw_tags = tags.strip() if tags is not None else existing["tags"]
        next_status = status.strip() if status is not None else existing["status"]

        safe_title, r1 = sanitize_memory_text(raw_title)
        safe_content, r2 = sanitize_memory_text(raw_content)
        safe_tags, _ = sanitize_memory_text(raw_tags)

        conn.execute(
            """
            UPDATE memory_items
            SET category = ?, title = ?, content = ?, tags = ?, status = ?, updated_at = datetime('now')
            WHERE id = ?;
            """,
            (next_category, safe_title, safe_content, safe_tags, next_status, item_id),
        )
        updated = conn.execute(
            """
            SELECT id, category, title, content, tags, status, created_at, updated_at
            FROM memory_items
            WHERE id = ?;
            """,
            (item_id,),
        ).fetchone()
    item = dict(updated) if updated else {}
    item["redacted_fields"] = sorted(set(r1 + r2))
    return item


def delete_memory_item(item_id: int) -> bool:
    """Delete a memory item by ID."""
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM memory_items WHERE id = ?;", (item_id,))
        return cursor.rowcount > 0


def retrieve_relevant_memories(query: str, limit: int = 8) -> list[dict[str, Any]]:
    """Retrieve relevant personal memories for conversation context injection."""
    stopwords = {
        "the", "and", "for", "with", "what", "this", "that", "you", "are",
        "need", "have", "from", "your", "about", "into",
    }
    tokens = [
        tok.lower()
        for tok in re.findall(r"[A-Za-z0-9_\u0B80-\u0BFF]{3,}", query)
        if tok.lower() not in stopwords
    ]
    all_items = list_memory_items(limit=200)
    scored: list[tuple[int, dict[str, Any]]] = []

    for item in all_items:
        haystack = f"{item['category']} {item['title']} {item['content']} {item['tags']}".lower()
        score = 0
        for tok in tokens:
            if tok in haystack:
                score += 4
        if item["category"] in {"preference", "client", "project"}:
            score += 2
        if item["category"] == "task" and item["status"] == "pending":
            score += 2
        if item["category"] == "execution_result" and score == 0:
            continue
        if score > 0 or not tokens:
            scored.append((score, item))

    scored.sort(key=lambda pair: (pair[0], pair[1]["id"]), reverse=True)
    return [pair[1] for pair in scored[:limit]]


def search_conversation_history(
    query: str | None = None, limit: int = 50
) -> list[dict[str, Any]]:
    """Search persisted conversation history across sessions."""
    sql = """
        SELECT id, session_id, role, content, model, language, created_at
        FROM chat_messages
        WHERE 1=1
    """
    params: list[Any] = []
    if query and query.strip():
        sql += " AND content LIKE ?"
        params.append(f"%{query.strip()}%")
    sql += " ORDER BY id DESC LIMIT ?;"
    params.append(limit)
    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(row) for row in rows]
