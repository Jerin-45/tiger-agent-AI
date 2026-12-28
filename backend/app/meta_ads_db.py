"""SQLite persistence layer for TIGER AI Meta Ads Management."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.database import get_connection


def init_meta_ads_tables(conn: sqlite3.Connection) -> None:
    """Create Meta Ads SQLite tables if they do not exist."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta_ad_accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            account_id TEXT NOT NULL UNIQUE,
            client_name TEXT NOT NULL,
            currency TEXT NOT NULL DEFAULT 'INR',
            status TEXT NOT NULL DEFAULT 'authorized',
            is_demo INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS meta_campaign_drafts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ad_account_id TEXT NOT NULL,
            name TEXT NOT NULL,
            objective TEXT NOT NULL DEFAULT 'OUTCOME_LEADS',
            daily_budget_inr REAL NOT NULL DEFAULT 500.0,
            audience_json TEXT NOT NULL DEFAULT '{}',
            ad_copy_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft', 'pending_approval', 'published', 'paused')),
            meta_campaign_id TEXT NOT NULL DEFAULT '',
            is_demo INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """
    )


def upsert_ad_account(
    account_id: str,
    client_name: str,
    currency: str = "INR",
    status: str = "authorized",
    is_demo: bool = False,
) -> dict[str, Any]:
    normalized_id = account_id.strip()
    if not normalized_id.startswith("act_"):
        normalized_id = f"act_{normalized_id}"

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO meta_ad_accounts (account_id, client_name, currency, status, is_demo)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(account_id) DO UPDATE SET
                client_name = excluded.client_name,
                currency = excluded.currency,
                status = excluded.status,
                is_demo = excluded.is_demo;
            """,
            (normalized_id, client_name.strip(), currency.strip() or "INR", status, 1 if is_demo else 0),
        )
        row = conn.execute(
            "SELECT * FROM meta_ad_accounts WHERE account_id = ?;",
            (normalized_id,),
        ).fetchone()
    return dict(row) if row else {}


def list_ad_accounts() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM meta_ad_accounts ORDER BY is_demo ASC, id DESC;"
        ).fetchall()
    return [dict(r) for r in rows]


def delete_ad_account(account_id: str) -> bool:
    with get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM meta_ad_accounts WHERE account_id = ?;",
            (account_id,),
        )
        return cur.rowcount > 0


def create_campaign_draft(
    ad_account_id: str,
    name: str,
    objective: str,
    daily_budget_inr: float,
    audience: dict[str, Any],
    ad_copy: dict[str, Any],
    is_demo: bool = False,
) -> dict[str, Any]:
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO meta_campaign_drafts (
                ad_account_id, name, objective, daily_budget_inr, audience_json, ad_copy_json, status, is_demo
            )
            VALUES (?, ?, ?, ?, ?, ?, 'draft', ?);
            """,
            (
                ad_account_id,
                name.strip(),
                objective.strip(),
                float(daily_budget_inr),
                json.dumps(audience, ensure_ascii=False),
                json.dumps(ad_copy, ensure_ascii=False),
                1 if is_demo else 0,
            ),
        )
        row = conn.execute(
            "SELECT * FROM meta_campaign_drafts WHERE id = ?;",
            (cur.lastrowid,),
        ).fetchone()
    return _deserialize_campaign(dict(row)) if row else {}


def _deserialize_campaign(row: dict[str, Any]) -> dict[str, Any]:
    row["audience"] = json.loads(row.pop("audience_json", "{}") or "{}")
    row["ad_copy"] = json.loads(row.pop("ad_copy_json", "{}") or "{}")
    row["is_demo"] = bool(row.get("is_demo", 0))
    return row


def list_campaign_drafts(ad_account_id: str | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM meta_campaign_drafts"
    params: list[Any] = []
    if ad_account_id:
        sql += " WHERE ad_account_id = ?"
        params.append(ad_account_id)
    sql += " ORDER BY id DESC;"
    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_deserialize_campaign(dict(r)) for r in rows]


def get_campaign_draft(draft_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM meta_campaign_drafts WHERE id = ?;", (draft_id,)
        ).fetchone()
    return _deserialize_campaign(dict(row)) if row else None


def update_campaign_draft(
    draft_id: int,
    *,
    status: str | None = None,
    daily_budget_inr: float | None = None,
    meta_campaign_id: str | None = None,
) -> dict[str, Any] | None:
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT * FROM meta_campaign_drafts WHERE id = ?;", (draft_id,)
        ).fetchone()
        if not existing:
            return None

        next_status = status or existing["status"]
        next_budget = (
            float(daily_budget_inr)
            if daily_budget_inr is not None
            else float(existing["daily_budget_inr"])
        )
        next_meta_id = (
            meta_campaign_id
            if meta_campaign_id is not None
            else existing["meta_campaign_id"]
        )
        conn.execute(
            """
            UPDATE meta_campaign_drafts
            SET status = ?, daily_budget_inr = ?, meta_campaign_id = ?, updated_at = datetime('now')
            WHERE id = ?;
            """,
            (next_status, next_budget, next_meta_id, draft_id),
        )
        row = conn.execute(
            "SELECT * FROM meta_campaign_drafts WHERE id = ?;", (draft_id,)
        ).fetchone()
    return _deserialize_campaign(dict(row)) if row else None
