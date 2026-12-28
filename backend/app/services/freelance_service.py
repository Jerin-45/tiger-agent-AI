"""Freelancing business services: lead research, proposals, PDF invoices, reports, and NL commands."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx
from fpdf import FPDF
from google import genai

from app.config import DATA_DIR, get_gemini_api_key, settings
from app.freelance_db import (
    create_client,
    create_followup_draft,
    create_invoice_record,
    create_project,
    format_indian_date,
    format_inr,
    get_deadline_reminders,
    get_revenue_dashboard,
    list_clients,
    list_followups,
    list_invoices,
    list_projects,
    save_lead,
    save_proposal,
    update_invoice_pdf_path,
)

INVOICES_DIR = (DATA_DIR / "invoices").resolve()


class FreelanceServiceError(Exception):
    """Raised when a freelancing operation fails."""


def research_public_leads(
    query: str, location: str = "India", limit: int = 5
) -> list[dict[str, Any]]:
    """Search public business listings via OpenStreetMap Nominatim and store leads."""
    cleaned_q = query.strip()
    if not cleaned_q:
        raise FreelanceServiceError("Lead research query cannot be empty.")

    search_term = f"{cleaned_q} {location.strip()}".strip()
    try:
        resp = httpx.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": search_term, "format": "jsonv2", "limit": limit},
            headers={"User-Agent": "TIGER-AI-Desktop/0.1"},
            timeout=12.0,
        )
        resp.raise_for_status()
        places = resp.json()
    except Exception as exc:
        raise FreelanceServiceError(
            f"Public lead search failed ({type(exc).__name__}). Check internet connectivity."
        ) from exc

    saved: list[dict[str, Any]] = []
    for place in places:
        display_name = str(place.get("display_name", "")).strip()
        if not display_name:
            continue
        short_name = str(place.get("name") or display_name.split(",")[0]).strip()
        saved.append(
            save_lead(
                business_name=short_name[:120],
                category=cleaned_q,
                location=display_name[:200],
                source="openstreetmap",
                notes=f"OSM type: {place.get('type', 'business')}",
            )
        )
    return saved


def generate_proposal(
    client_id: int,
    project_title: str,
    scope: str,
    proposed_inr: float,
) -> dict[str, Any]:
    """Generate a tailored freelance proposal in INR and save to SQLite."""
    clients = [c for c in list_clients() if c["id"] == client_id]
    if not clients:
        raise FreelanceServiceError(f"Client #{client_id} not found.")
    client = clients[0]

    today_in = date.today().strftime("%d/%m/%Y")
    amount_str = format_inr(proposed_inr)
    content = ""

    api_key = get_gemini_api_key()
    if api_key:
        try:
            genai_client = genai.Client(api_key=api_key)
            prompt = (
                f"Write a concise, professional freelance project proposal.\n"
                f"Date: {today_in}\n"
                f"Client: {client['name']} ({client.get('company', '')})\n"
                f"Project: {project_title}\n"
                f"Scope: {scope}\n"
                f"Proposed Fee: {amount_str} (Indian Rupees)\n"
                "Include Executive Summary, Deliverables, Timeline, and Investment."
            )
            resp = genai_client.models.generate_content(
                model=settings.gemini_model,
                contents=prompt,
            )
            content = (resp.text or "").strip()
        except Exception:
            content = ""

    if not content:
        content = (
            f"PROPOSAL: {project_title}\n"
            f"Date: {today_in}\n"
            f"Prepared For: {client['name']}"
            f"{' (' + client['company'] + ')' if client.get('company') else ''}\n\n"
            f"1. Scope & Deliverables\n{scope or 'Custom software/AI delivery as discussed.'}\n\n"
            f"2. Investment\nTotal Proposed Fee: {amount_str} (INR, exclusive of applicable GST)\n\n"
            "3. Next Steps\nReply to approve this proposal so we can issue the formal quotation and kick off."
        )

    return save_proposal(
        client_id=client_id,
        project_title=project_title,
        scope=scope,
        proposed_inr=proposed_inr,
        content=content,
    )


def _format_pdf_inr(amount: float) -> str:
    return format_inr(amount).replace("₹", "Rs. ")


def generate_pdf_invoice(
    client_id: int,
    items: list[dict[str, Any]],
    due_date: str,
    gst_percent: float = 18.0,
    project_id: int | None = None,
) -> dict[str, Any]:
    """Create a SQLite invoice record and render a PDF invoice via fpdf2."""
    clients = [c for c in list_clients() if c["id"] == client_id]
    if not clients:
        raise FreelanceServiceError(f"Client #{client_id} not found.")
    if not items:
        raise FreelanceServiceError("Invoice must contain at least one line item.")

    invoice = create_invoice_record(
        client_id=client_id,
        items=items,
        due_date=due_date,
        gst_percent=gst_percent,
        project_id=project_id,
    )

    INVOICES_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path = (INVOICES_DIR / f"{invoice['invoice_number']}.pdf").resolve()

    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

    pdf.set_font("Helvetica", "B", 18)
    pdf.cell(0, 10, "TIGER AI - TAX INVOICE", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, f"Invoice No: {invoice['invoice_number']}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Issue Date: {invoice['issue_date_in']}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Due Date: {invoice['due_date_in']}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    client = clients[0]
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 6, "Billed To:", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, client["name"], new_x="LMARGIN", new_y="NEXT")
    if client.get("company"):
        pdf.cell(0, 6, client["company"], new_x="LMARGIN", new_y="NEXT")
    if client.get("email"):
        pdf.cell(0, 6, client["email"], new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)

    # Table header
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(95, 8, "Description", border=1)
    pdf.cell(20, 8, "Qty", border=1, align="R")
    pdf.cell(35, 8, "Rate (INR)", border=1, align="R")
    pdf.cell(40, 8, "Amount (INR)", border=1, align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 10)
    for item in items:
        qty = float(item["quantity"])
        rate = float(item["unit_price_inr"])
        line_total = qty * rate
        pdf.cell(95, 8, str(item["description"])[:45], border=1)
        pdf.cell(20, 8, f"{qty:g}", border=1, align="R")
        pdf.cell(35, 8, _format_pdf_inr(rate), border=1, align="R")
        pdf.cell(
            40,
            8,
            _format_pdf_inr(line_total),
            border=1,
            align="R",
            new_x="LMARGIN",
            new_y="NEXT",
        )

    pdf.ln(4)
    pdf.cell(150, 7, "Subtotal:", align="R")
    pdf.cell(40, 7, _format_pdf_inr(invoice["subtotal_inr"]), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(150, 7, f"GST ({invoice['gst_percent']}%):", align="R")
    pdf.cell(40, 7, _format_pdf_inr(invoice["gst_inr"]), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(150, 8, "Total (INR):", align="R")
    pdf.cell(40, 8, _format_pdf_inr(invoice["total_inr"]), align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.output(str(pdf_path))
    update_invoice_pdf_path(invoice["id"], str(pdf_path))
    invoice["pdf_path"] = str(pdf_path)
    return invoice


def generate_daily_business_report() -> dict[str, Any]:
    """Build a daily business report from real SQLite records."""
    dash = get_revenue_dashboard()
    followups = list_followups()
    pending_drafts = [f for f in followups if f["status"] == "pending_approval"]
    invoices = list_invoices()
    unpaid_invoices = [i for i in invoices if i["status"] != "paid"]

    lines = [
        f"TIGER AI Daily Business Report — {dash['today_in']}",
        f"Clients: {dash['clients_count']} | Active Projects: {dash['active_projects_count']} | Saved Leads: {dash['leads_count']}",
        f"Total Invoiced: {dash['total_invoiced_formatted']}",
        f"Total Collected: {dash['total_collected_formatted']}",
        f"Pending Receivables: {dash['pending_receivables_formatted']} ({len(unpaid_invoices)} unpaid/partial invoice(s))",
        f"Upcoming/Overdue Deadlines (7 days): {len(dash['upcoming_deadlines'])}",
        f"Follow-up Drafts Awaiting Approval: {len(pending_drafts)}",
    ]

    return {
        "date_in": dash["today_in"],
        "summary_text": "\n".join(lines),
        "metrics": dash,
        "pending_followups": pending_drafts,
    }


def handle_freelance_nl(prompt: str) -> dict[str, Any]:
    """Execute or draft freelancing actions from natural language commands."""
    cleaned = prompt.strip()
    lower = cleaned.lower()

    if "revenue" in lower or "dashboard" in lower:
        return {"action": "revenue_dashboard", "data": get_revenue_dashboard()}

    if "daily" in lower and "report" in lower:
        return {"action": "daily_report", "data": generate_daily_business_report()}

    if "deadline" in lower or "reminder" in lower:
        return {"action": "deadline_reminders", "data": get_deadline_reminders(within_days=14)}

    if "list client" in lower or "show client" in lower:
        return {"action": "list_clients", "data": list_clients()}

    if "list project" in lower or "show project" in lower:
        return {"action": "list_projects", "data": list_projects()}

    add_client_match = re.match(
        r"^(?:add|create)\s+client\s+(.+)$", cleaned, re.IGNORECASE
    )
    if add_client_match:
        name = add_client_match.group(1).strip()
        client = create_client(name=name)
        return {"action": "create_client", "data": client}

    lead_match = re.search(
        r"(?:research|find)\s+leads?\s+(?:for\s+)?(.+?)(?:\s+in\s+(.+))?$",
        cleaned,
        re.IGNORECASE,
    )
    if lead_match:
        query = lead_match.group(1).strip()
        loc = (lead_match.group(2) or "India").strip()
        leads = research_public_leads(query=query, location=loc)
        return {"action": "research_leads", "data": leads}

    followup_match = re.search(r"follow[\s-]?up.*client\s+#?(\d+)", lower)
    if followup_match:
        cid = int(followup_match.group(1))
        clients = [c for c in list_clients() if c["id"] == cid]
        if not clients:
            raise FreelanceServiceError(f"Client #{cid} not found.")
        draft = create_followup_draft(
            client_id=cid,
            subject=f"Project & Payment Follow-up - {date.today().strftime('%d/%m/%Y')}",
            message_body=(
                f"Hi {clients[0]['name']},\n\n"
                "Hope you are doing well. Following up on our current project milestone and upcoming schedule. "
                "Please let me know if you need anything from my side.\n\nBest regards,\nTIGER AI Freelance"
            ),
        )
        return {
            "action": "followup_draft_created",
            "requires_approval": True,
            "data": draft,
        }

    # Optional Gemini structured fallback
    api_key = get_gemini_api_key()
    if api_key:
        try:
            genai_client = genai.Client(api_key=api_key)
            resp = genai_client.models.generate_content(
                model=settings.gemini_model,
                contents=(
                    "Map this freelancing request to one JSON action: "
                    '{"action": "revenue_dashboard" | "daily_report" | "deadline_reminders" | "list_clients" | "list_projects"}\n'
                    f"Request: {cleaned}"
                ),
                config={"response_mime_type": "application/json"},
            )
            parsed = json.loads(resp.text or "{}")
            act = parsed.get("action")
            if act == "revenue_dashboard":
                return {"action": act, "data": get_revenue_dashboard()}
            if act == "daily_report":
                return {"action": act, "data": generate_daily_business_report()}
            if act == "deadline_reminders":
                return {"action": act, "data": get_deadline_reminders(14)}
            if act == "list_clients":
                return {"action": act, "data": list_clients()}
            if act == "list_projects":
                return {"action": act, "data": list_projects()}
        except Exception:
            pass

    raise FreelanceServiceError(
        "Unrecognized freelancing command. Try: 'show revenue dashboard', 'daily business report', "
        "'deadline reminders', 'add client <name>', 'research leads for <type> in <city>', or 'draft followup for client <id>'."
    )
