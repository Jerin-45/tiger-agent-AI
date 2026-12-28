"""SQLite persistence layer for TIGER AI Freelancing Management."""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime
from typing import Any

from app.database import get_connection


def init_freelance_tables(conn: sqlite3.Connection) -> None:
    """Create all freelancing SQLite tables if they do not exist."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS freelance_clients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            company TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS freelance_leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_name TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT 'openstreetmap',
            website TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'new' CHECK(status IN ('new', 'contacted', 'converted')),
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS freelance_projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            budget_inr REAL NOT NULL DEFAULT 0,
            deadline_iso TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'pending', 'completed')),
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (client_id) REFERENCES freelance_clients(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS freelance_proposals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id INTEGER NOT NULL,
            project_title TEXT NOT NULL,
            scope TEXT NOT NULL DEFAULT '',
            proposed_inr REAL NOT NULL DEFAULT 0,
            content TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (client_id) REFERENCES freelance_clients(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS freelance_quotations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id INTEGER NOT NULL,
            quote_number TEXT NOT NULL UNIQUE,
            items_json TEXT NOT NULL,
            subtotal_inr REAL NOT NULL,
            gst_percent REAL NOT NULL DEFAULT 18.0,
            gst_inr REAL NOT NULL,
            total_inr REAL NOT NULL,
            valid_until_iso TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (client_id) REFERENCES freelance_clients(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS freelance_invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id INTEGER NOT NULL,
            project_id INTEGER,
            invoice_number TEXT NOT NULL UNIQUE,
            issue_date_iso TEXT NOT NULL,
            due_date_iso TEXT NOT NULL,
            items_json TEXT NOT NULL,
            subtotal_inr REAL NOT NULL,
            gst_percent REAL NOT NULL DEFAULT 18.0,
            gst_inr REAL NOT NULL,
            total_inr REAL NOT NULL,
            paid_inr REAL NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'unpaid' CHECK(status IN ('unpaid', 'partial', 'paid')),
            pdf_path TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (client_id) REFERENCES freelance_clients(id) ON DELETE CASCADE,
            FOREIGN KEY (project_id) REFERENCES freelance_projects(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS freelance_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER NOT NULL,
            amount_inr REAL NOT NULL,
            payment_date_iso TEXT NOT NULL,
            method TEXT NOT NULL DEFAULT 'UPI',
            reference TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (invoice_id) REFERENCES freelance_invoices(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS freelance_followups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id INTEGER NOT NULL,
            subject TEXT NOT NULL,
            message_body TEXT NOT NULL,
            channel TEXT NOT NULL DEFAULT 'email',
            status TEXT NOT NULL DEFAULT 'pending_approval' CHECK(status IN ('pending_approval', 'approved', 'sent')),
            approved_at TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (client_id) REFERENCES freelance_clients(id) ON DELETE CASCADE
        );
        """
    )


def parse_indian_date(raw: str) -> str:
    """Parse DD/MM/YYYY, DD-MM-YYYY, or YYYY-MM-DD into ISO YYYY-MM-DD."""
    cleaned = raw.strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise ValueError(
        f"Invalid date '{raw}'. Use Indian format DD/MM/YYYY (or YYYY-MM-DD)."
    )


def format_indian_date(iso_date: str) -> str:
    """Convert YYYY-MM-DD to DD/MM/YYYY."""
    try:
        return datetime.strptime(iso_date.strip()[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return iso_date


def format_inr(amount: float) -> str:
    """Format a number in Indian Rupee grouping (e.g. ₹1,25,000.00)."""
    sign = "-" if amount < 0 else ""
    value = abs(float(amount))
    whole, dec = f"{value:.2f}".split(".")
    if len(whole) <= 3:
        grouped = whole
    else:
        last_three = whole[-3:]
        rest = whole[:-3]
        parts: list[str] = []
        while len(rest) > 2:
            parts.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.append(rest)
        grouped = ",".join(reversed(parts)) + "," + last_three
    return f"{sign}₹{grouped}.{dec}"


def create_client(
    name: str,
    company: str = "",
    email: str = "",
    phone: str = "",
    location: str = "",
    notes: str = "",
) -> dict[str, Any]:
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO freelance_clients (name, company, email, phone, location, notes)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (name.strip(), company.strip(), email.strip(), phone.strip(), location.strip(), notes.strip()),
        )
        row = conn.execute(
            "SELECT * FROM freelance_clients WHERE id = ?;", (cur.lastrowid,)
        ).fetchone()
    return dict(row) if row else {}


def list_clients() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM freelance_clients ORDER BY id DESC;"
        ).fetchall()
    return [dict(r) for r in rows]


def delete_client(client_id: int) -> bool:
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM freelance_clients WHERE id = ?;", (client_id,))
        return cur.rowcount > 0


def save_lead(
    business_name: str,
    category: str = "",
    location: str = "",
    source: str = "openstreetmap",
    website: str = "",
    notes: str = "",
) -> dict[str, Any]:
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO freelance_leads (business_name, category, location, source, website, notes)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (business_name, category, location, source, website, notes),
        )
        row = conn.execute(
            "SELECT * FROM freelance_leads WHERE id = ?;", (cur.lastrowid,)
        ).fetchone()
    return dict(row) if row else {}


def list_leads() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM freelance_leads ORDER BY id DESC;").fetchall()
    return [dict(r) for r in rows]


def create_project(
    client_id: int,
    title: str,
    deadline: str,
    budget_inr: float = 0.0,
    description: str = "",
    status: str = "active",
) -> dict[str, Any]:
    deadline_iso = parse_indian_date(deadline)
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO freelance_projects (client_id, title, description, budget_inr, deadline_iso, status)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (client_id, title.strip(), description.strip(), float(budget_inr), deadline_iso, status),
        )
        row = conn.execute(
            """
            SELECT p.*, c.name AS client_name
            FROM freelance_projects p
            JOIN freelance_clients c ON c.id = p.client_id
            WHERE p.id = ?;
            """,
            (cur.lastrowid,),
        ).fetchone()
    item = dict(row) if row else {}
    if item:
        item["deadline_in"] = format_indian_date(item["deadline_iso"])
        item["budget_formatted"] = format_inr(item["budget_inr"])
    return item


def list_projects() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT p.*, c.name AS client_name
            FROM freelance_projects p
            JOIN freelance_clients c ON c.id = p.client_id
            ORDER BY p.deadline_iso ASC, p.id DESC;
            """
        ).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        item["deadline_in"] = format_indian_date(item["deadline_iso"])
        item["budget_formatted"] = format_inr(item["budget_inr"])
        result.append(item)
    return result


def update_project_status(project_id: int, status: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        cur = conn.execute(
            "UPDATE freelance_projects SET status = ? WHERE id = ?;",
            (status, project_id),
        )
        if cur.rowcount == 0:
            return None
        row = conn.execute(
            """
            SELECT p.*, c.name AS client_name
            FROM freelance_projects p
            JOIN freelance_clients c ON c.id = p.client_id
            WHERE p.id = ?;
            """,
            (project_id,),
        ).fetchone()
    item = dict(row) if row else None
    if item:
        item["deadline_in"] = format_indian_date(item["deadline_iso"])
        item["budget_formatted"] = format_inr(item["budget_inr"])
    return item


def get_deadline_reminders(within_days: int = 7) -> list[dict[str, Any]]:
    today = date.today()
    reminders: list[dict[str, Any]] = []
    for proj in list_projects():
        if proj["status"] == "completed":
            continue
        due = datetime.strptime(proj["deadline_iso"], "%Y-%m-%d").date()
        delta_days = (due - today).days
        if delta_days <= within_days:
            reminders.append(
                {
                    "project_id": proj["id"],
                    "title": proj["title"],
                    "client_name": proj["client_name"],
                    "deadline_in": proj["deadline_in"],
                    "days_remaining": delta_days,
                    "overdue": delta_days < 0,
                    "status": proj["status"],
                }
            )
    return reminders


def save_proposal(
    client_id: int,
    project_title: str,
    scope: str,
    proposed_inr: float,
    content: str,
) -> dict[str, Any]:
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO freelance_proposals (client_id, project_title, scope, proposed_inr, content)
            VALUES (?, ?, ?, ?, ?);
            """,
            (client_id, project_title, scope, float(proposed_inr), content),
        )
        row = conn.execute(
            """
            SELECT pr.*, c.name AS client_name
            FROM freelance_proposals pr
            JOIN freelance_clients c ON c.id = pr.client_id
            WHERE pr.id = ?;
            """,
            (cur.lastrowid,),
        ).fetchone()
    item = dict(row) if row else {}
    if item:
        item["proposed_formatted"] = format_inr(item["proposed_inr"])
    return item


def list_proposals() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT pr.*, c.name AS client_name
            FROM freelance_proposals pr
            JOIN freelance_clients c ON c.id = pr.client_id
            ORDER BY pr.id DESC;
            """
        ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["proposed_formatted"] = format_inr(item["proposed_inr"])
        out.append(item)
    return out


def save_quotation(
    client_id: int,
    items: list[dict[str, Any]],
    gst_percent: float = 18.0,
    valid_until: str = "",
) -> dict[str, Any]:
    subtotal = sum(float(i["quantity"]) * float(i["unit_price_inr"]) for i in items)
    gst_inr = round(subtotal * (gst_percent / 100.0), 2)
    total_inr = round(subtotal + gst_inr, 2)
    valid_iso = (
        parse_indian_date(valid_until)
        if valid_until.strip()
        else date.today().strftime("%Y-%m-%d")
    )
    quote_num = f"QT-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO freelance_quotations (
                client_id, quote_number, items_json, subtotal_inr, gst_percent, gst_inr, total_inr, valid_until_iso
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                client_id,
                quote_num,
                json.dumps(items),
                round(subtotal, 2),
                gst_percent,
                gst_inr,
                total_inr,
                valid_iso,
            ),
        )
        row = conn.execute(
            """
            SELECT q.*, c.name AS client_name
            FROM freelance_quotations q
            JOIN freelance_clients c ON c.id = q.client_id
            WHERE q.id = ?;
            """,
            (cur.lastrowid,),
        ).fetchone()
    item = dict(row) if row else {}
    if item:
        item["valid_until_in"] = format_indian_date(item["valid_until_iso"])
        item["total_formatted"] = format_inr(item["total_inr"])
    return item


def list_quotations() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT q.*, c.name AS client_name
            FROM freelance_quotations q
            JOIN freelance_clients c ON c.id = q.client_id
            ORDER BY q.id DESC;
            """
        ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["valid_until_in"] = format_indian_date(item["valid_until_iso"])
        item["total_formatted"] = format_inr(item["total_inr"])
        out.append(item)
    return out


def create_invoice_record(
    client_id: int,
    items: list[dict[str, Any]],
    due_date: str,
    gst_percent: float = 18.0,
    project_id: int | None = None,
    invoice_number: str | None = None,
    pdf_path: str = "",
) -> dict[str, Any]:
    issue_iso = date.today().strftime("%Y-%m-%d")
    due_iso = parse_indian_date(due_date)
    subtotal = round(
        sum(float(i["quantity"]) * float(i["unit_price_inr"]) for i in items), 2
    )
    gst_inr = round(subtotal * (gst_percent / 100.0), 2)
    total_inr = round(subtotal + gst_inr, 2)
    inv_num = invoice_number or f"INV-{datetime.now().strftime('%Y%m%d-%H%M%S')}"

    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO freelance_invoices (
                client_id, project_id, invoice_number, issue_date_iso, due_date_iso,
                items_json, subtotal_inr, gst_percent, gst_inr, total_inr, pdf_path
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                client_id,
                project_id,
                inv_num,
                issue_iso,
                due_iso,
                json.dumps(items),
                subtotal,
                gst_percent,
                gst_inr,
                total_inr,
                pdf_path,
            ),
        )
        row = conn.execute(
            """
            SELECT inv.*, c.name AS client_name, c.company AS client_company, c.email AS client_email
            FROM freelance_invoices inv
            JOIN freelance_clients c ON c.id = inv.client_id
            WHERE inv.id = ?;
            """,
            (cur.lastrowid,),
        ).fetchone()
    return _format_invoice_row(dict(row)) if row else {}


def _format_invoice_row(item: dict[str, Any]) -> dict[str, Any]:
    item["issue_date_in"] = format_indian_date(item["issue_date_iso"])
    item["due_date_in"] = format_indian_date(item["due_date_iso"])
    item["total_formatted"] = format_inr(item["total_inr"])
    item["paid_formatted"] = format_inr(item["paid_inr"])
    item["balance_inr"] = round(max(0.0, item["total_inr"] - item["paid_inr"]), 2)
    item["balance_formatted"] = format_inr(item["balance_inr"])
    return item


def update_invoice_pdf_path(invoice_id: int, pdf_path: str) -> None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE freelance_invoices SET pdf_path = ? WHERE id = ?;",
            (pdf_path, invoice_id),
        )


def list_invoices() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT inv.*, c.name AS client_name, c.company AS client_company, c.email AS client_email
            FROM freelance_invoices inv
            JOIN freelance_clients c ON c.id = inv.client_id
            ORDER BY inv.id DESC;
            """
        ).fetchall()
    return [_format_invoice_row(dict(r)) for r in rows]


def record_payment(
    invoice_id: int,
    amount_inr: float,
    payment_date: str = "",
    method: str = "UPI",
    reference: str = "",
) -> dict[str, Any]:
    pay_iso = (
        parse_indian_date(payment_date)
        if payment_date.strip()
        else date.today().strftime("%Y-%m-%d")
    )
    with get_connection() as conn:
        inv = conn.execute(
            "SELECT * FROM freelance_invoices WHERE id = ?;", (invoice_id,)
        ).fetchone()
        if not inv:
            raise ValueError("Invoice not found.")

        conn.execute(
            """
            INSERT INTO freelance_payments (invoice_id, amount_inr, payment_date_iso, method, reference)
            VALUES (?, ?, ?, ?, ?);
            """,
            (invoice_id, float(amount_inr), pay_iso, method.strip(), reference.strip()),
        )

        new_paid = round(float(inv["paid_inr"]) + float(amount_inr), 2)
        total = float(inv["total_inr"])
        new_status = "paid" if new_paid >= total else ("partial" if new_paid > 0 else "unpaid")
        conn.execute(
            "UPDATE freelance_invoices SET paid_inr = ?, status = ? WHERE id = ?;",
            (new_paid, new_status, invoice_id),
        )
        updated_inv = conn.execute(
            """
            SELECT inv.*, c.name AS client_name, c.company AS client_company, c.email AS client_email
            FROM freelance_invoices inv
            JOIN freelance_clients c ON c.id = inv.client_id
            WHERE inv.id = ?;
            """,
            (invoice_id,),
        ).fetchone()
    return _format_invoice_row(dict(updated_inv)) if updated_inv else {}


def create_followup_draft(
    client_id: int,
    subject: str,
    message_body: str,
    channel: str = "email",
) -> dict[str, Any]:
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO freelance_followups (client_id, subject, message_body, channel, status)
            VALUES (?, ?, ?, ?, 'pending_approval');
            """,
            (client_id, subject.strip(), message_body.strip(), channel),
        )
        row = conn.execute(
            """
            SELECT f.*, c.name AS client_name, c.email AS client_email
            FROM freelance_followups f
            JOIN freelance_clients c ON c.id = f.client_id
            WHERE f.id = ?;
            """,
            (cur.lastrowid,),
        ).fetchone()
    return dict(row) if row else {}


def approve_followup_message(followup_id: int, confirmed: bool = False) -> dict[str, Any]:
    if not confirmed:
        raise ValueError("Explicit user approval is required before sending external messages.")
    with get_connection() as conn:
        cur = conn.execute(
            """
            UPDATE freelance_followups
            SET status = 'approved', approved_at = datetime('now')
            WHERE id = ?;
            """,
            (followup_id,),
        )
        if cur.rowcount == 0:
            raise ValueError("Follow-up draft not found.")
        row = conn.execute(
            """
            SELECT f.*, c.name AS client_name, c.email AS client_email
            FROM freelance_followups f
            JOIN freelance_clients c ON c.id = f.client_id
            WHERE f.id = ?;
            """,
            (followup_id,),
        ).fetchone()
    return dict(row) if row else {}


def list_followups() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT f.*, c.name AS client_name, c.email AS client_email
            FROM freelance_followups f
            JOIN freelance_clients c ON c.id = f.client_id
            ORDER BY f.id DESC;
            """
        ).fetchall()
    return [dict(r) for r in rows]


def get_revenue_dashboard() -> dict[str, Any]:
    """Compute real business statistics directly from SQLite records."""
    with get_connection() as conn:
        clients_count = conn.execute("SELECT COUNT(*) FROM freelance_clients;").fetchone()[0]
        leads_count = conn.execute("SELECT COUNT(*) FROM freelance_leads;").fetchone()[0]
        active_projects = conn.execute(
            "SELECT COUNT(*) FROM freelance_projects WHERE status = 'active';"
        ).fetchone()[0]
        inv_agg = conn.execute(
            """
            SELECT
                COALESCE(SUM(total_inr), 0) AS total_invoiced,
                COALESCE(SUM(paid_inr), 0) AS total_collected,
                COALESCE(SUM(CASE WHEN status = 'paid' THEN 1 ELSE 0 END), 0) AS paid_count,
                COALESCE(SUM(CASE WHEN status != 'paid' THEN 1 ELSE 0 END), 0) AS unpaid_count
            FROM freelance_invoices;
            """
        ).fetchone()
        pending_followups = conn.execute(
            "SELECT COUNT(*) FROM freelance_followups WHERE status = 'pending_approval';"
        ).fetchone()[0]

    total_invoiced = round(float(inv_agg["total_invoiced"]), 2)
    total_collected = round(float(inv_agg["total_collected"]), 2)
    pending_receivables = round(max(0.0, total_invoiced - total_collected), 2)
    reminders = get_deadline_reminders(within_days=7)

    return {
        "clients_count": int(clients_count),
        "leads_count": int(leads_count),
        "active_projects_count": int(active_projects),
        "total_invoiced_inr": total_invoiced,
        "total_invoiced_formatted": format_inr(total_invoiced),
        "total_collected_inr": total_collected,
        "total_collected_formatted": format_inr(total_collected),
        "pending_receivables_inr": pending_receivables,
        "pending_receivables_formatted": format_inr(pending_receivables),
        "paid_invoices_count": int(inv_agg["paid_count"]),
        "unpaid_invoices_count": int(inv_agg["unpaid_count"]),
        "pending_followups_count": int(pending_followups),
        "upcoming_deadlines": reminders,
        "today_in": date.today().strftime("%d/%m/%Y"),
    }
