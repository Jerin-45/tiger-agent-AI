import { FormEvent, useCallback, useEffect, useState } from "react";

interface RevenueDashboard {
  clients_count: number;
  leads_count: number;
  active_projects_count: number;
  total_invoiced_formatted: string;
  total_collected_formatted: string;
  pending_receivables_formatted: string;
  paid_invoices_count: number;
  unpaid_invoices_count: number;
  pending_followups_count: number;
  today_in: string;
  upcoming_deadlines: Array<{
    project_id: number;
    title: string;
    client_name: string;
    deadline_in: string;
    days_remaining: number;
    overdue: boolean;
  }>;
}

interface Client {
  id: number;
  name: string;
  company: string;
  email: string;
  phone: string;
  location: string;
}

interface Lead {
  id: number;
  business_name: string;
  category: string;
  location: string;
  source: string;
}

interface Project {
  id: number;
  client_id: number;
  client_name: string;
  title: string;
  budget_formatted: string;
  deadline_in: string;
  status: string;
}

interface Invoice {
  id: number;
  invoice_number: string;
  client_name: string;
  issue_date_in: string;
  due_date_in: string;
  total_formatted: string;
  paid_formatted: string;
  balance_inr: number;
  balance_formatted: string;
  status: string;
  pdf_path: string;
}

interface Followup {
  id: number;
  client_name: string;
  client_email: string;
  subject: string;
  message_body: string;
  channel: string;
  status: string;
}

interface FreelancingPageProps {
  onLogEvent: (
    source: string,
    message: string,
    level?: "info" | "warn" | "error"
  ) => void;
}

async function getApiConfig() {
  if (window.tigerAPI) {
    return window.tigerAPI.getApiConfig();
  }
  return { baseUrl: "http://127.0.0.1:8765", apiToken: "" };
}

export function FreelancingPage({ onLogEvent }: FreelancingPageProps) {
  const [tab, setTab] = useState<
    "overview" | "clients" | "projects" | "billing" | "followups"
  >("overview");
  const [revenue, setRevenue] = useState<RevenueDashboard | null>(null);
  const [dailyReport, setDailyReport] = useState<string>("");
  const [clients, setClients] = useState<Client[]>([]);
  const [leads, setLeads] = useState<Lead[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [followups, setFollowups] = useState<Followup[]>([]);
  const [nlPrompt, setNlPrompt] = useState("");
  const [nlResult, setNlResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Forms
  const [clientName, setClientName] = useState("");
  const [clientCompany, setClientCompany] = useState("");
  const [clientEmail, setClientEmail] = useState("");
  const [leadQuery, setLeadQuery] = useState("software agency");
  const [leadCity, setLeadCity] = useState("Chennai");

  const [projClientId, setProjClientId] = useState<number>(1);
  const [projTitle, setProjTitle] = useState("");
  const [projBudget, setProjBudget] = useState("25000");
  const [projDeadline, setProjDeadline] = useState("31/12/2026");

  const [invClientId, setInvClientId] = useState<number>(1);
  const [invDesc, setInvDesc] = useState("AI Automation Milestone");
  const [invAmount, setInvAmount] = useState("25000");
  const [invDue, setInvDue] = useState("05/01/2027");

  const [fuClientId, setFuClientId] = useState<number>(1);
  const [fuSubject, setFuSubject] = useState("Project Status & Payment Follow-up");
  const [fuBody, setFuBody] = useState(
    "Hi, sharing a quick update on our project deliverables. Please let me know if you have any feedback."
  );

  const loadAll = useCallback(async () => {
    try {
      const cfg = await getApiConfig();
      const headers = { "X-API-Token": cfg.apiToken };
      const [dRes, cRes, lRes, pRes, iRes, fRes] = await Promise.all([
        fetch(`${cfg.baseUrl}/api/freelance/dashboard`, { headers }),
        fetch(`${cfg.baseUrl}/api/freelance/clients`, { headers }),
        fetch(`${cfg.baseUrl}/api/freelance/leads`, { headers }),
        fetch(`${cfg.baseUrl}/api/freelance/projects`, { headers }),
        fetch(`${cfg.baseUrl}/api/freelance/invoices`, { headers }),
        fetch(`${cfg.baseUrl}/api/freelance/followups`, { headers }),
      ]);
      if (dRes.ok) {
        const d = (await dRes.json()) as {
          revenue: RevenueDashboard;
          daily_report: { summary_text: string };
        };
        setRevenue(d.revenue);
        setDailyReport(d.daily_report.summary_text);
      }
      if (cRes.ok) {
        const c = (await cRes.json()) as { clients: Client[] };
        setClients(c.clients);
        if (c.clients.length > 0) {
          setProjClientId((prev) => prev || c.clients[0].id);
          setInvClientId((prev) => prev || c.clients[0].id);
          setFuClientId((prev) => prev || c.clients[0].id);
        }
      }
      if (lRes.ok) setLeads(((await lRes.json()) as { leads: Lead[] }).leads);
      if (pRes.ok) setProjects(((await pRes.json()) as { projects: Project[] }).projects);
      if (iRes.ok) setInvoices(((await iRes.json()) as { invoices: Invoice[] }).invoices);
      if (fRes.ok) setFollowups(((await fRes.json()) as { followups: Followup[] }).followups);
    } catch {
      // Ignore transient load error
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const apiPost = async (path: string, body: Record<string, unknown>) => {
    setError(null);
    const cfg = await getApiConfig();
    const res = await fetch(`${cfg.baseUrl}${path}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-API-Token": cfg.apiToken,
      },
      body: JSON.stringify(body),
    });
    const data = (await res.json()) as { detail?: string };
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }
    return data;
  };

  const handleNLSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!nlPrompt.trim()) return;
    try {
      const res = await apiPost("/api/freelance/nl", { prompt: nlPrompt.trim() });
      setNlResult(JSON.stringify(res, null, 2));
      onLogEvent("FREELANCE", `NL command executed: ${nlPrompt}`, "info");
      setNlPrompt("");
      void loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Command failed");
    }
  };

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      {/* Header & NL Bar */}
      <div className="rounded-2xl bg-[#111827]/90 border border-[#00D9FF]/25 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold tracking-wide text-[#F8FAFC]">
              Freelancing Business Suite (INR ₹ • DD/MM/YYYY)
            </h2>
            <p className="text-xs text-[#F8FAFC]/60">
              Real SQLite revenue stats, clients, leads, projects, PDF invoices,
              payments, and approval-gated follow-ups
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {(
              [
                ["overview", "Revenue & Report"],
                ["clients", "Clients & Leads"],
                ["projects", "Projects & Deadlines"],
                ["billing", "PDF Invoices & Pay"],
                ["followups", "Follow-ups"],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => setTab(id)}
                className={`px-3 py-1.5 rounded-lg text-xs font-medium border cursor-pointer ${
                  tab === id
                    ? "bg-[#00D9FF]/15 text-[#00D9FF] border-[#00D9FF]/45"
                    : "bg-[#080C14] text-[#F8FAFC]/70 border-[#00D9FF]/15"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <form onSubmit={(e) => void handleNLSubmit(e)} className="flex gap-2">
          <input
            type="text"
            value={nlPrompt}
            onChange={(e) => setNlPrompt(e.target.value)}
            placeholder="Natural language command (e.g., 'show revenue dashboard', 'daily business report', 'add client Priya', 'research leads for cafe in Chennai')..."
            className="flex-1 bg-[#080C14] border border-[#00D9FF]/25 rounded-xl px-3.5 py-2 text-xs text-[#F8FAFC] outline-none"
          />
          <button
            type="submit"
            disabled={!nlPrompt.trim()}
            className="px-4 py-2 rounded-xl bg-[#00D9FF] text-[#080C14] font-semibold text-xs cursor-pointer disabled:opacity-40"
          >
            Run Command
          </button>
        </form>

        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs text-rose-300">
            {error}
          </div>
        )}
        {nlResult && (
          <pre className="rounded-xl bg-[#080C14] border border-[#00D9FF]/20 p-3 text-xs font-mono text-[#00D9FF] max-h-40 overflow-auto">
            {nlResult}
          </pre>
        )}
      </div>

      {/* Overview Tab */}
      {tab === "overview" && revenue && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            {[
              ["Total Invoiced", revenue.total_invoiced_formatted, "text-[#00D9FF]"],
              ["Collected", revenue.total_collected_formatted, "text-emerald-400"],
              ["Pending", revenue.pending_receivables_formatted, "text-[#FF9D00]"],
              ["Active Projects", String(revenue.active_projects_count), "text-[#F8FAFC]"],
            ].map(([label, val, cls]) => (
              <div
                key={label}
                className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-4"
              >
                <div className="text-[11px] uppercase tracking-wider text-[#F8FAFC]/55">
                  {label}
                </div>
                <div className={`mt-1 text-xl font-bold font-mono ${cls}`}>
                  {val}
                </div>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-2">
              <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
                Daily Business Report ({revenue.today_in})
              </h3>
              <pre className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-3.5 text-xs font-mono text-[#F8FAFC]/85 whitespace-pre-wrap">
                {dailyReport}
              </pre>
            </div>
            <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-2">
              <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#FF9D00]">
                Deadline Reminders (Next 7 Days)
              </h3>
              {revenue.upcoming_deadlines.length === 0 ? (
                <p className="text-xs text-[#F8FAFC]/50 py-4">
                  No upcoming or overdue deadlines.
                </p>
              ) : (
                revenue.upcoming_deadlines.map((d) => (
                  <div
                    key={d.project_id}
                    className="rounded-xl bg-[#080C14] border border-[#FF9D00]/25 px-3.5 py-2 text-xs flex justify-between"
                  >
                    <span>
                      {d.title} ({d.client_name})
                    </span>
                    <span className="font-mono text-[#FF9D00]">
                      {d.deadline_in} ({d.overdue ? "OVERDUE" : `${d.days_remaining}d`})
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Clients & Leads Tab */}
      {tab === "clients" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
              Add Client
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <input
                value={clientName}
                onChange={(e) => setClientName(e.target.value)}
                placeholder="Client Name"
                className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
              />
              <input
                value={clientCompany}
                onChange={(e) => setClientCompany(e.target.value)}
                placeholder="Company"
                className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
              />
              <input
                value={clientEmail}
                onChange={(e) => setClientEmail(e.target.value)}
                placeholder="Email"
                className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
              />
            </div>
            <button
              type="button"
              onClick={() =>
                void apiPost("/api/freelance/clients", {
                  name: clientName,
                  company: clientCompany,
                  email: clientEmail,
                }).then(() => {
                  setClientName("");
                  setClientCompany("");
                  setClientEmail("");
                  void loadAll();
                }).catch((e) => setError(e.message))
              }
              className="px-4 py-1.5 rounded-lg bg-[#00D9FF] text-[#080C14] text-xs font-semibold cursor-pointer"
            >
              Save Client
            </button>
            <div className="space-y-2 max-h-60 overflow-y-auto pt-2">
              {clients.map((c) => (
                <div
                  key={c.id}
                  className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-2.5 text-xs flex justify-between"
                >
                  <span>
                    #{c.id} <strong>{c.name}</strong> {c.company && `(${c.company})`}
                  </span>
                  <span className="text-[#F8FAFC]/50">{c.email}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
              Public Business Lead Research
            </h3>
            <div className="flex gap-2">
              <input
                value={leadQuery}
                onChange={(e) => setLeadQuery(e.target.value)}
                placeholder="Business category"
                className="flex-1 bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
              />
              <input
                value={leadCity}
                onChange={(e) => setLeadCity(e.target.value)}
                placeholder="City / Location"
                className="w-32 bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
              />
              <button
                type="button"
                onClick={() =>
                  void apiPost("/api/freelance/leads/research", {
                    query: leadQuery,
                    location: leadCity,
                  }).then(() => void loadAll()).catch((e) => setError(e.message))
                }
                className="px-3 py-1.5 rounded-lg bg-[#FF9D00] text-[#080C14] text-xs font-semibold cursor-pointer"
              >
                Search
              </button>
            </div>
            <div className="space-y-2 max-h-60 overflow-y-auto pt-2">
              {leads.map((l) => (
                <div
                  key={l.id}
                  className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-2.5 text-xs"
                >
                  <div className="font-semibold text-[#00D9FF]">{l.business_name}</div>
                  <div className="text-[#F8FAFC]/60 truncate">{l.location}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Projects Tab */}
      {tab === "projects" && (
        <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-4">
          <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
            Create Project (INR ₹ &amp; DD/MM/YYYY)
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
            <input
              type="number"
              value={projClientId}
              onChange={(e) => setProjClientId(Number(e.target.value))}
              placeholder="Client ID"
              className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
            />
            <input
              value={projTitle}
              onChange={(e) => setProjTitle(e.target.value)}
              placeholder="Project Title"
              className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
            />
            <input
              value={projBudget}
              onChange={(e) => setProjBudget(e.target.value)}
              placeholder="Budget INR"
              className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
            />
            <input
              value={projDeadline}
              onChange={(e) => setProjDeadline(e.target.value)}
              placeholder="DD/MM/YYYY"
              className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
            />
          </div>
          <button
            type="button"
            onClick={() =>
              void apiPost("/api/freelance/projects", {
                client_id: projClientId,
                title: projTitle,
                budget_inr: Number(projBudget),
                deadline: projDeadline,
              }).then(() => {
                setProjTitle("");
                void loadAll();
              }).catch((e) => setError(e.message))
            }
            className="px-4 py-1.5 rounded-lg bg-[#00D9FF] text-[#080C14] text-xs font-semibold cursor-pointer"
          >
            Add Project
          </button>
          <div className="space-y-2">
            {projects.map((p) => (
              <div
                key={p.id}
                className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-3 text-xs flex justify-between"
              >
                <span>
                  <strong>{p.title}</strong> ({p.client_name}) • {p.budget_formatted}
                </span>
                <span className="font-mono text-[#FF9D00]">
                  Due {p.deadline_in} [{p.status}]
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Billing & PDF Invoices Tab */}
      {tab === "billing" && (
        <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-4">
          <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
            Generate PDF Invoice (INR ₹ + 18% GST)
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
            <input
              type="number"
              value={invClientId}
              onChange={(e) => setInvClientId(Number(e.target.value))}
              placeholder="Client ID"
              className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
            />
            <input
              value={invDesc}
              onChange={(e) => setInvDesc(e.target.value)}
              placeholder="Service Description"
              className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
            />
            <input
              value={invAmount}
              onChange={(e) => setInvAmount(e.target.value)}
              placeholder="Amount INR"
              className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
            />
            <input
              value={invDue}
              onChange={(e) => setInvDue(e.target.value)}
              placeholder="Due DD/MM/YYYY"
              className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
            />
          </div>
          <button
            type="button"
            onClick={() =>
              void apiPost("/api/freelance/invoices", {
                client_id: invClientId,
                due_date: invDue,
                gst_percent: 18,
                items: [
                  {
                    description: invDesc,
                    quantity: 1,
                    unit_price_inr: Number(invAmount),
                  },
                ],
              }).then(() => void loadAll()).catch((e) => setError(e.message))
            }
            className="px-4 py-1.5 rounded-lg bg-[#00D9FF] text-[#080C14] text-xs font-semibold cursor-pointer"
          >
            Generate PDF Invoice
          </button>

          <div className="space-y-2">
            {invoices.map((inv) => (
              <div
                key={inv.id}
                className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-3 text-xs flex flex-wrap items-center justify-between gap-2"
              >
                <div>
                  <strong className="text-[#00D9FF]">{inv.invoice_number}</strong>{" "}
                  • {inv.client_name} • Total: {inv.total_formatted} • Balance:{" "}
                  {inv.balance_formatted} ({inv.status})
                  <div className="text-[10px] font-mono text-[#F8FAFC]/45">
                    Due: {inv.due_date_in} • PDF: {inv.pdf_path}
                  </div>
                </div>
                {inv.balance_inr > 0 && (
                  <button
                    type="button"
                    onClick={() =>
                      void apiPost(`/api/freelance/invoices/${inv.id}/pay`, {
                        amount_inr: inv.balance_inr,
                        method: "UPI",
                      }).then(() => void loadAll()).catch((e) => setError(e.message))
                    }
                    className="px-3 py-1 rounded-lg bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 cursor-pointer"
                  >
                    Mark Paid ({inv.balance_formatted})
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Follow-up Drafts Tab */}
      {tab === "followups" && (
        <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-4">
          <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
            Client Follow-up Drafts (Approval Required Before Sending)
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <input
              type="number"
              value={fuClientId}
              onChange={(e) => setFuClientId(Number(e.target.value))}
              placeholder="Client ID"
              className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
            />
            <input
              value={fuSubject}
              onChange={(e) => setFuSubject(e.target.value)}
              placeholder="Subject"
              className="sm:col-span-2 bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
            />
          </div>
          <textarea
            value={fuBody}
            onChange={(e) => setFuBody(e.target.value)}
            rows={2}
            className="w-full bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-2 text-xs"
          />
          <button
            type="button"
            onClick={() =>
              void apiPost("/api/freelance/followups", {
                client_id: fuClientId,
                subject: fuSubject,
                message_body: fuBody,
              }).then(() => void loadAll()).catch((e) => setError(e.message))
            }
            className="px-4 py-1.5 rounded-lg bg-[#00D9FF] text-[#080C14] text-xs font-semibold cursor-pointer"
          >
            Save Draft
          </button>

          <div className="space-y-2">
            {followups.map((f) => (
              <div
                key={f.id}
                className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-3 text-xs space-y-1.5"
              >
                <div className="flex justify-between items-center">
                  <span>
                    <strong>{f.subject}</strong> → {f.client_name} ({f.channel})
                  </span>
                  {f.status === "pending_approval" ? (
                    <button
                      type="button"
                      onClick={() =>
                        void apiPost(
                          `/api/freelance/followups/${f.id}/approve`,
                          { confirmed: true }
                        ).then(() => void loadAll()).catch((e) => setError(e.message))
                      }
                      className="px-3 py-1 rounded-lg bg-[#FF9D00] text-[#080C14] font-semibold cursor-pointer"
                    >
                      Approve to Send
                    </button>
                  ) : (
                    <span className="font-mono text-emerald-400">
                      [{f.status.toUpperCase()}]
                    </span>
                  )}
                </div>
                <p className="text-[#F8FAFC]/75 whitespace-pre-wrap">
                  {f.message_body}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
