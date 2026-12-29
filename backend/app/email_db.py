"""SQLite persistence layer for TIGER AI Professional Email Agent."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

from app.database import get_connection

DEFAULT_TEMPLATES = [
    ("formal_business", "Formal Business Update", "Project Update & Next Steps", "Dear {recipient_name},\n\nI hope you are doing well. I am writing to share a formal update regarding {topic}.\n\nPlease let me know if you have any questions."),
    ("client_communication", "Client Status Update", "Weekly Status Update - {project}", "Hi {recipient_name},\n\nHere is a quick update on {project}. Everything is progressing on schedule.\n\nBest regards,"),
    ("freelancing_proposal", "Freelancing Proposal", "Project Proposal: {project}", "Dear {recipient_name},\n\nThank you for discussing {project}. Please find our structured proposal details below.\n\nLooking forward to working together."),
    ("payment_reminder", "Payment Reminder", "Gentle Payment Reminder: Invoice {invoice_number}", "Dear {recipient_name},\n\nThis is a polite reminder regarding Invoice {invoice_number} for {amount}, due on {due_date}.\n\nPlease let me know once the payment is processed."),
    ("project_completion", "Project Completion", "Project Completed: {project}", "Dear {recipient_name},\n\nI am pleased to inform you that {project} has been completed and verified.\n\nPlease review the deliverables and share your feedback."),
    ("meeting_request", "Meeting Request", "Meeting Request: {topic}", "Hi {recipient_name},\n\nWould you be available for a brief call to discuss {topic}? Please share a convenient time slot."),
    ("job_application", "Job Application", "Application for {role} - Arockia Jerin Infant J", "Dear Hiring Team,\n\nI am writing to express my interest in the {role} position. Please find my resume attached for your review."),
    ("leave_request", "Leave Request", "Leave Request: {dates}", "Dear {recipient_name},\n\nI would like to request leave on {dates} due to {reason}. I will ensure all urgent tasks are covered."),
    ("follow_up", "Follow-Up Email", "Following Up: {topic}", "Hi {recipient_name},\n\nI wanted to follow up on my previous message regarding {topic}. Looking forward to hearing from you."),
    ("meta_ads_report", "Meta Ads Performance Report", "Meta Ads Performance Report - {account}", "Hi {recipient_name},\n\nPlease find today's Meta Ads performance summary below:\n\n{report_summary}"),
]


def compute_approval_hash(to_addr: str, subject: str, body: str) -> str:
    payload = f"{to_addr.strip().lower()}|{subject.strip()}|{body.strip()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def init_email_tables(conn: sqlite3.Connection) -> None:
    """Create Email Agent SQLite tables and seed default signature & templates."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS email_signature (
            id INTEGER PRIMARY KEY CHECK(id = 1),
            name TEXT NOT NULL,
            role TEXT NOT NULL,
            phone TEXT NOT NULL DEFAULT '',
            website TEXT NOT NULL DEFAULT '',
            linkedin TEXT NOT NULL DEFAULT '',
            github TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS email_contacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            company TEXT NOT NULL DEFAULT '',
            role TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS email_drafts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            to_addr TEXT NOT NULL DEFAULT '',
            cc_addr TEXT NOT NULL DEFAULT '',
            bcc_addr TEXT NOT NULL DEFAULT '',
            subject TEXT NOT NULL DEFAULT '',
            body TEXT NOT NULL DEFAULT '',
            attachments_json TEXT NOT NULL DEFAULT '[]',
            category TEXT NOT NULL DEFAULT 'formal_business',
            scheduled_at TEXT NOT NULL DEFAULT '',
            thread_id TEXT NOT NULL DEFAULT '',
            in_reply_to TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft', 'pending_approval', 'scheduled', 'sent', 'cancelled')),
            approval_hash TEXT NOT NULL DEFAULT '',
            gmail_message_id TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS email_templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            subject_template TEXT NOT NULL,
            body_template TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS email_activity_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT NOT NULL,
            details TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'info',
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """
    )
    conn.execute(
        """
        INSERT INTO email_signature (id, name, role)
        VALUES (1, 'Arockia Jerin Infant J', 'Freelance Web Developer')
        ON CONFLICT(id) DO NOTHING;
        """
    )
    for cat, name, subj, body in DEFAULT_TEMPLATES:
        conn.execute(
            """
            INSERT INTO email_templates (category, name, subject_template, body_template)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(category) DO NOTHING;
            """,
            (cat, name, subj, body),
        )


def get_signature() -> dict[str, Any]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM email_signature WHERE id = 1;").fetchone()
    return dict(row) if row else {
        "name": "Arockia Jerin Infant J",
        "role": "Freelance Web Developer",
        "phone": "",
        "website": "",
        "linkedin": "",
        "github": "",
    }


def update_signature(
    *,
    name: str,
    role: str,
    phone: str = "",
    website: str = "",
    linkedin: str = "",
    github: str = "",
) -> dict[str, Any]:
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE email_signature
            SET name = ?, role = ?, phone = ?, website = ?, linkedin = ?, github = ?, updated_at = datetime('now')
            WHERE id = 1;
            """,
            (name.strip(), role.strip(), phone.strip(), website.strip(), linkedin.strip(), github.strip()),
        )
    return get_signature()


def format_signature_block() -> str:
    sig = get_signature()
    lines = ["Best regards,", sig["name"], sig["role"]]
    if sig.get("phone"):
        lines.append(f"Phone: {sig['phone']}")
    if sig.get("website"):
        lines.append(f"Website: {sig['website']}")
    if sig.get("linkedin"):
        lines.append(f"LinkedIn: {sig['linkedin']}")
    if sig.get("github"):
        lines.append(f"GitHub: {sig['github']}")
    return "\n".join(lines)


def upsert_contact(
    name: str, email: str, company: str = "", role: str = "", notes: str = ""
) -> dict[str, Any]:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO email_contacts (name, email, company, role, notes)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(email) DO UPDATE SET
                name = excluded.name,
                company = excluded.company,
                role = excluded.role,
                notes = excluded.notes;
            """,
            (name.strip(), email.strip().lower(), company.strip(), role.strip(), notes.strip()),
        )
        row = conn.execute(
            "SELECT * FROM email_contacts WHERE email = ?;", (email.strip().lower(),)
        ).fetchone()
    return dict(row) if row else {}


def list_contacts() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM email_contacts ORDER BY name ASC;").fetchall()
    return [dict(r) for r in rows]


def delete_contact(contact_id: int) -> bool:
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM email_contacts WHERE id = ?;", (contact_id,))
        return cur.rowcount > 0


def list_templates() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM email_templates ORDER BY id ASC;").fetchall()
    return [dict(r) for r in rows]


def _deserialize_draft(row: dict[str, Any]) -> dict[str, Any]:
    row["attachments"] = json.loads(row.pop("attachments_json", "[]") or "[]")
    return row


def save_email_draft(
    *,
    to_addr: str = "",
    cc_addr: str = "",
    bcc_addr: str = "",
    subject: str = "",
    body: str = "",
    attachments: list[str] | None = None,
    category: str = "formal_business",
    scheduled_at: str = "",
    thread_id: str = "",
    in_reply_to: str = "",
    status: str = "pending_approval",
) -> dict[str, Any]:
    att_list = attachments or []
    approval_hash = compute_approval_hash(to_addr, subject, body)
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO email_drafts (
                to_addr, cc_addr, bcc_addr, subject, body, attachments_json,
                category, scheduled_at, thread_id, in_reply_to, status, approval_hash
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                to_addr.strip(),
                cc_addr.strip(),
                bcc_addr.strip(),
                subject.strip(),
                body.strip(),
                json.dumps(att_list),
                category,
                scheduled_at.strip(),
                thread_id.strip(),
                in_reply_to.strip(),
                status,
                approval_hash,
            ),
        )
        row = conn.execute(
            "SELECT * FROM email_drafts WHERE id = ?;", (cur.lastrowid,)
        ).fetchone()
    return _deserialize_draft(dict(row)) if row else {}


def update_email_draft(
    draft_id: int,
    *,
    to_addr: str | None = None,
    cc_addr: str | None = None,
    bcc_addr: str | None = None,
    subject: str | None = None,
    body: str | None = None,
    attachments: list[str] | None = None,
    scheduled_at: str | None = None,
    status: str | None = None,
    gmail_message_id: str | None = None,
) -> dict[str, Any] | None:
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT * FROM email_drafts WHERE id = ?;", (draft_id,)
        ).fetchone()
        if not existing:
            return None

        next_to = to_addr.strip() if to_addr is not None else existing["to_addr"]
        next_cc = cc_addr.strip() if cc_addr is not None else existing["cc_addr"]
        next_bcc = bcc_addr.strip() if bcc_addr is not None else existing["bcc_addr"]
        next_subj = subject.strip() if subject is not None else existing["subject"]
        next_body = body.strip() if body is not None else existing["body"]
        next_att = (
            json.dumps(attachments)
            if attachments is not None
            else existing["attachments_json"]
        )
        next_sched = (
            scheduled_at.strip() if scheduled_at is not None else existing["scheduled_at"]
        )
        next_status = status if status is not None else existing["status"]
        next_msg_id = (
            gmail_message_id
            if gmail_message_id is not None
            else existing["gmail_message_id"]
        )
        new_hash = compute_approval_hash(next_to, next_subj, next_body)

        conn.execute(
            """
            UPDATE email_drafts
            SET to_addr = ?, cc_addr = ?, bcc_addr = ?, subject = ?, body = ?,
                attachments_json = ?, scheduled_at = ?, status = ?,
                approval_hash = ?, gmail_message_id = ?, updated_at = datetime('now')
            WHERE id = ?;
            """,
            (
                next_to,
                next_cc,
                next_bcc,
                next_subj,
                next_body,
                next_att,
                next_sched,
                next_status,
                new_hash,
                next_msg_id,
                draft_id,
            ),
        )
        row = conn.execute(
            "SELECT * FROM email_drafts WHERE id = ?;", (draft_id,)
        ).fetchone()
    return _deserialize_draft(dict(row)) if row else None


def get_email_draft(draft_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM email_drafts WHERE id = ?;", (draft_id,)
        ).fetchone()
    return _deserialize_draft(dict(row)) if row else None


def list_email_drafts(status_filter: str | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM email_drafts"
    params: list[Any] = []
    if status_filter:
        sql += " WHERE status = ?"
        params.append(status_filter)
    sql += " ORDER BY id DESC;"
    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_deserialize_draft(dict(r)) for r in rows]


def add_email_activity(action: str, details: str, status: str = "info") -> None:
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO email_activity_logs (action, details, status) VALUES (?, ?, ?);",
            (action, details, status),
        )


def list_email_activity(limit: int = 40) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM email_activity_logs ORDER BY id DESC LIMIT ?;",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]
