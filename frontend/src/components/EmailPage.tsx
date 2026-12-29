import { useCallback, useEffect, useState } from "react";

interface GmailStatus {
  connected: boolean;
  email_address: string;
  scopes: string[];
  token_storage: string;
  credentials_file_exists: boolean;
  credentials_path: string;
  setup_steps: string[];
}

interface EmailSignature {
  name: string;
  role: string;
  phone: string;
  website: string;
  linkedin: string;
  github: string;
}

interface EmailContact {
  id: number;
  name: string;
  email: string;
  company: string;
  role: string;
}

interface EmailTemplate {
  id: number;
  category: string;
  name: string;
  subject_template: string;
  body_template: string;
}

interface EmailDraft {
  id: number;
  to_addr: string;
  cc_addr: string;
  bcc_addr: string;
  subject: string;
  body: string;
  attachments: string[];
  category: string;
  scheduled_at: string;
  status: string;
  approval_hash: string;
  created_at: string;
}

interface InboxEmail {
  id: string;
  thread_id: string;
  from: string;
  subject: string;
  date: string;
  unread: boolean;
  snippet: string;
  untrusted_body: string;
}

interface EmailActivity {
  id: number;
  action: string;
  details: string;
  status: string;
  created_at: string;
}

interface EmailPageProps {
  onLogEvent: (
    source: string,
    message: string,
    level?: "info" | "warn" | "error"
  ) => void;
  onSpeakText?: (text: string) => void;
}

type EmailTab =
  | "inbox"
  | "compose"
  | "drafts"
  | "sent"
  | "scheduled"
  | "contacts"
  | "templates"
  | "settings"
  | "activity";

async function getApiConfig() {
  if (window.tigerAPI) {
    return window.tigerAPI.getApiConfig();
  }
  return { baseUrl: "http://127.0.0.1:8765", apiToken: "" };
}

export function EmailPage({ onLogEvent, onSpeakText }: EmailPageProps) {
  const [tab, setTab] = useState<EmailTab>("compose");
  const [gmail, setGmail] = useState<GmailStatus | null>(null);
  const [signature, setSignature] = useState<EmailSignature>({
    name: "Arockia Jerin Infant J",
    role: "Freelance Web Developer",
    phone: "",
    website: "",
    linkedin: "",
    github: "",
  });
  const [contacts, setContacts] = useState<EmailContact[]>([]);
  const [templates, setTemplates] = useState<EmailTemplate[]>([]);
  const [drafts, setDrafts] = useState<EmailDraft[]>([]);
  const [activity, setActivity] = useState<EmailActivity[]>([]);
  const [inbox, setInbox] = useState<InboxEmail[]>([]);

  // Compose & Approval State
  const [aiPrompt, setAiPrompt] = useState("");
  const [activeDraft, setActiveDraft] = useState<EmailDraft | null>(null);
  const [editingDraft, setEditingDraft] = useState(false);
  const [editTo, setEditTo] = useState("");
  const [editCc, setEditCc] = useState("");
  const [editBcc, setEditBcc] = useState("");
  const [editSubject, setEditSubject] = useState("");
  const [editBody, setEditBody] = useState("");
  const [editScheduled, setEditScheduled] = useState("");

  // Contact form
  const [cName, setCName] = useState("");
  const [cEmail, setCEmail] = useState("");
  const [cCompany, setCCompany] = useState("");

  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const apiRequest = useCallback(
    async (path: string, method = "GET", body?: Record<string, unknown>) => {
      setError(null);
      const cfg = await getApiConfig();
      const res = await fetch(`${cfg.baseUrl}${path}`, {
        method,
        headers: {
          "Content-Type": "application/json",
          "X-API-Token": cfg.apiToken,
        },
        body: body ? JSON.stringify(body) : undefined,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      return data;
    },
    []
  );

  const loadStatus = useCallback(async () => {
    try {
      const data = await apiRequest("/api/email/status");
      setGmail(data.gmail);
      setSignature(data.signature);
      setContacts(data.contacts);
      setTemplates(data.templates);
      setDrafts(data.drafts);
      setActivity(data.activity);
    } catch {
      // Ignore transient load errors
    }
  }, [apiRequest]);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  const syncEditorFromDraft = (d: EmailDraft) => {
    setActiveDraft(d);
    setEditTo(d.to_addr);
    setEditCc(d.cc_addr);
    setEditBcc(d.bcc_addr);
    setEditSubject(d.subject);
    setEditBody(d.body);
    setEditScheduled(d.scheduled_at);
    setEditingDraft(false);
  };

  const handleAiCompose = async () => {
    if (!aiPrompt.trim()) return;
    setNotice(null);
    try {
      const data = await apiRequest("/api/email/compose", "POST", {
        prompt: aiPrompt.trim(),
      });
      syncEditorFromDraft(data.draft);
      setNotice(data.question);
      onLogEvent("EMAIL", `Drafted email #${data.draft.id}`, "info");
      void loadStatus();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to compose email");
    }
  };

  const handleSaveEdit = async (newStatus?: string) => {
    if (!activeDraft) return;
    try {
      const data = await apiRequest(`/api/email/drafts/${activeDraft.id}`, "PUT", {
        to_addr: editTo,
        cc_addr: editCc,
        bcc_addr: editBcc,
        subject: editSubject,
        body: editBody,
        scheduled_at: editScheduled,
        status: newStatus ?? activeDraft.status,
      });
      syncEditorFromDraft(data.draft);
      setNotice(newStatus === "draft" ? "Saved as draft." : "Draft updated.");
      void loadStatus();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update draft");
    }
  };

  const handleApproveAndSend = async () => {
    if (!activeDraft) return;
    try {
      const data = await apiRequest(
        `/api/email/drafts/${activeDraft.id}/send`,
        "POST",
        {
          confirmed: true,
          approval_hash: activeDraft.approval_hash,
        }
      );
      setNotice(
        data.status === "scheduled"
          ? `Email scheduled for ${data.draft.scheduled_at}.`
          : `Email sent to ${data.draft.to_addr}.`
      );
      onLogEvent("EMAIL", `Email #${activeDraft.id} ${data.status}`, "info");
      setActiveDraft(null);
      void loadStatus();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to send email");
    }
  };

  const handleLoadInbox = async (unreadOnly = false) => {
    try {
      const data = await apiRequest(
        `/api/email/inbox?unread_only=${unreadOnly}&max_results=12`
      );
      setInbox(data.emails);
      setNotice(data.untrusted_notice);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load inbox");
    }
  };

  const filteredDrafts = (status: string) =>
    drafts.filter((d) => d.status === status);

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      {/* Header & Tabs */}
      <div className="rounded-2xl bg-[#111827]/90 border border-[#00D9FF]/25 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold tracking-wide text-[#F8FAFC]">
              Professional Email Agent
            </h2>
            <p className="text-xs text-[#F8FAFC]/60">
              Official Gmail API (Windows Credential Manager OAuth 2.0) • AI
              Composer • Explicit Approval Before Sending
            </p>
          </div>
          <span
            className={`px-3 py-1 rounded-full text-xs font-mono border ${
              gmail?.connected
                ? "bg-[#00D9FF]/15 text-[#00D9FF] border-[#00D9FF]/40"
                : "bg-[#FF9D00]/15 text-[#FF9D00] border-[#FF9D00]/40"
            }`}
          >
            {gmail?.connected
              ? `GMAIL: ${gmail.email_address || "CONNECTED"}`
              : "GMAIL: DISCONNECTED"}
          </span>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {(
            [
              ["inbox", "Inbox"],
              ["compose", "Compose & Approve"],
              ["drafts", "Drafts"],
              ["sent", "Sent"],
              ["scheduled", "Scheduled"],
              ["contacts", "Contacts"],
              ["templates", "Templates"],
              ["settings", "Gmail & Signature"],
              ["activity", "Activity"],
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

        {notice && (
          <div className="rounded-xl border border-[#00D9FF]/35 bg-[#00D9FF]/10 px-4 py-2 text-xs text-[#00D9FF]">
            {notice}
          </div>
        )}
        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs text-rose-300">
            {error}
          </div>
        )}
      </div>

      {/* Compose & Approval Tab */}
      {tab === "compose" && (
        <div className="space-y-4">
          <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
              AI Email Composer (English &amp; தமிழ்)
            </h3>
            <div className="flex gap-2">
              <input
                value={aiPrompt}
                onChange={(e) => setAiPrompt(e.target.value)}
                placeholder="e.g., 'Send a payment reminder to my client', 'Send today's Meta Ads performance report', 'Attach quotation PDF'..."
                className="flex-1 bg-[#080C14] border border-[#00D9FF]/25 rounded-xl px-3.5 py-2 text-xs text-[#F8FAFC] outline-none"
              />
              <button
                type="button"
                onClick={() => void handleAiCompose()}
                className="px-4 py-2 rounded-xl bg-[#00D9FF] text-[#080C14] font-semibold text-xs cursor-pointer"
              >
                Generate Draft
              </button>
            </div>
          </div>

          {activeDraft && (
            <div className="rounded-2xl bg-[#111827]/90 border border-[#FF9D00]/40 p-5 space-y-3 text-xs">
              <div className="flex justify-between items-center">
                <span className="font-mono text-[#FF9D00] uppercase">
                  Approval Required • Draft #{activeDraft.id} (
                  {activeDraft.category})
                </span>
                <button
                  type="button"
                  onClick={() => setEditingDraft(!editingDraft)}
                  className="px-3 py-1 rounded-lg bg-[#080C14] border border-[#00D9FF]/30 text-[#00D9FF] cursor-pointer"
                >
                  {editingDraft ? "Preview" : "Edit"}
                </button>
              </div>

              {editingDraft ? (
                <div className="space-y-2">
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                    <input
                      value={editTo}
                      onChange={(e) => setEditTo(e.target.value)}
                      placeholder="Recipient (To)"
                      className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5"
                    />
                    <input
                      value={editCc}
                      onChange={(e) => setEditCc(e.target.value)}
                      placeholder="CC"
                      className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5"
                    />
                    <input
                      value={editBcc}
                      onChange={(e) => setEditBcc(e.target.value)}
                      placeholder="BCC"
                      className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5"
                    />
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <input
                      value={editSubject}
                      onChange={(e) => setEditSubject(e.target.value)}
                      placeholder="Subject"
                      className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5"
                    />
                    <input
                      value={editScheduled}
                      onChange={(e) => setEditScheduled(e.target.value)}
                      placeholder="Scheduled time (optional, e.g. 2026-12-30 09:00)"
                      className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5"
                    />
                  </div>
                  <textarea
                    value={editBody}
                    onChange={(e) => setEditBody(e.target.value)}
                    rows={8}
                    className="w-full bg-[#080C14] border border-[#00D9FF]/25 rounded-lg p-3"
                  />
                  <button
                    type="button"
                    onClick={() => void handleSaveEdit()}
                    className="px-3 py-1.5 rounded-lg bg-[#00D9FF] text-[#080C14] font-semibold cursor-pointer"
                  >
                    Save Edits
                  </button>
                </div>
              ) : (
                <div className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-4 space-y-1.5">
                  <div>
                    <strong>To:</strong> {activeDraft.to_addr || "(missing)"}
                  </div>
                  {activeDraft.cc_addr && (
                    <div>
                      <strong>CC:</strong> {activeDraft.cc_addr}
                    </div>
                  )}
                  {activeDraft.bcc_addr && (
                    <div>
                      <strong>BCC:</strong> {activeDraft.bcc_addr}
                    </div>
                  )}
                  <div>
                    <strong>Subject:</strong> {activeDraft.subject}
                  </div>
                  {activeDraft.attachments.length > 0 && (
                    <div>
                      <strong>Attachments:</strong>{" "}
                      {activeDraft.attachments.join(", ")}
                    </div>
                  )}
                  {activeDraft.scheduled_at && (
                    <div>
                      <strong>Scheduled:</strong> {activeDraft.scheduled_at}
                    </div>
                  )}
                  <pre className="pt-2 border-t border-[#00D9FF]/15 whitespace-pre-wrap font-sans text-[#F8FAFC]/90">
                    {activeDraft.body}
                  </pre>
                </div>
              )}

              <div className="flex flex-wrap justify-end gap-2">
                <button
                  type="button"
                  onClick={() => void handleSaveEdit("cancelled").then(() => setActiveDraft(null))}
                  className="px-3 py-1.5 rounded-lg bg-[#080C14] border border-rose-500/35 text-rose-300 cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={() => void handleSaveEdit("draft")}
                  className="px-3 py-1.5 rounded-lg bg-[#080C14] border border-[#00D9FF]/35 text-[#00D9FF] cursor-pointer"
                >
                  Save Draft
                </button>
                <button
                  type="button"
                  onClick={() => void handleApproveAndSend()}
                  className="px-4 py-1.5 rounded-lg bg-[#FF9D00] text-[#080C14] font-semibold cursor-pointer"
                >
                  Approve &amp; Send
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Inbox Tab */}
      {tab === "inbox" && (
        <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3 text-xs">
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => void handleLoadInbox(false)}
              className="px-3 py-1.5 rounded-lg bg-[#00D9FF] text-[#080C14] font-semibold cursor-pointer"
            >
              Load Inbox
            </button>
            <button
              type="button"
              onClick={() => void handleLoadInbox(true)}
              className="px-3 py-1.5 rounded-lg bg-[#FF9D00] text-[#080C14] font-semibold cursor-pointer"
            >
              Unread Only
            </button>
          </div>
          {inbox.map((m) => (
            <div
              key={m.id}
              className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-3 space-y-1.5"
            >
              <div className="flex justify-between">
                <strong className="text-[#00D9FF]">{m.subject}</strong>
                <span className="text-[#F8FAFC]/50">{m.date}</span>
              </div>
              <div className="text-[#F8FAFC]/70">From: {m.from}</div>
              <pre className="text-[#F8FAFC]/80 whitespace-pre-wrap font-sans">
                {m.untrusted_body}
              </pre>
              {onSpeakText && (
                <button
                  type="button"
                  onClick={() => onSpeakText(`Email from ${m.from}. Subject: ${m.subject}. ${m.snippet}`)}
                  className="px-2.5 py-1 rounded bg-[#111827] border border-[#00D9FF]/30 text-[#00D9FF] cursor-pointer"
                >
                  Read Aloud
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Drafts / Sent / Scheduled Tabs */}
      {(tab === "drafts" || tab === "sent" || tab === "scheduled") && (
        <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-2 text-xs">
          {(tab === "drafts"
            ? [...filteredDrafts("draft"), ...filteredDrafts("pending_approval")]
            : filteredDrafts(tab)
          ).map((d) => (
            <div
              key={d.id}
              className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-3 flex justify-between items-center"
            >
              <div>
                <strong>{d.subject || "(no subject)"}</strong> →{" "}
                {d.to_addr || "(no recipient)"} [{d.status}]
              </div>
              {(d.status === "draft" || d.status === "pending_approval") && (
                <button
                  type="button"
                  onClick={() => {
                    syncEditorFromDraft(d);
                    setTab("compose");
                  }}
                  className="px-3 py-1 rounded bg-[#00D9FF]/15 text-[#00D9FF] border border-[#00D9FF]/30 cursor-pointer"
                >
                  Open
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Contacts Tab */}
      {tab === "contacts" && (
        <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3 text-xs">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <input
              value={cName}
              onChange={(e) => setCName(e.target.value)}
              placeholder="Name"
              className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5"
            />
            <input
              value={cEmail}
              onChange={(e) => setCEmail(e.target.value)}
              placeholder="Email"
              className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5"
            />
            <input
              value={cCompany}
              onChange={(e) => setCCompany(e.target.value)}
              placeholder="Company"
              className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5"
            />
          </div>
          <button
            type="button"
            onClick={() =>
              void apiRequest("/api/email/contacts", "POST", {
                name: cName,
                email: cEmail,
                company: cCompany,
              }).then(() => {
                setCName("");
                setCEmail("");
                setCCompany("");
                void loadStatus();
              })
            }
            className="px-4 py-1.5 rounded-lg bg-[#00D9FF] text-[#080C14] font-semibold cursor-pointer"
          >
            Save Contact
          </button>
          {contacts.map((c) => (
            <div
              key={c.id}
              className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-2.5 flex justify-between"
            >
              <span>
                <strong>{c.name}</strong> ({c.email}) {c.company}
              </span>
              <button
                type="button"
                onClick={() =>
                  void apiRequest(`/api/email/contacts/${c.id}`, "DELETE").then(
                    () => void loadStatus()
                  )
                }
                className="text-rose-300 cursor-pointer"
              >
                Delete
              </button>
            </div>
          ))}
        </div>
      )}

      {/* Templates Tab */}
      {tab === "templates" && (
        <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-2 text-xs">
          {templates.map((t) => (
            <div
              key={t.id}
              className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-3 flex justify-between items-center"
            >
              <div>
                <strong className="text-[#00D9FF]">{t.name}</strong> —{" "}
                {t.subject_template}
              </div>
              <button
                type="button"
                onClick={() => {
                  setAiPrompt(`Use template ${t.name}: ${t.body_template}`);
                  setTab("compose");
                }}
                className="px-3 py-1 rounded bg-[#00D9FF]/15 text-[#00D9FF] cursor-pointer"
              >
                Use
              </button>
            </div>
          ))}
        </div>
      )}

      {/* Gmail & Signature Settings Tab */}
      {tab === "settings" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 text-xs">
          <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3">
            <h3 className="font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
              Gmail OAuth 2.0 Connection
            </h3>
            <p className="text-[#F8FAFC]/70">
              Tokens stored in: {gmail?.token_storage || "Windows Credential Manager"}
            </p>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() =>
                  void apiRequest("/api/email/connect", "POST")
                    .then(() => void loadStatus())
                    .catch((e) => setError(e.message))
                }
                className="px-4 py-1.5 rounded-lg bg-[#00D9FF] text-[#080C14] font-semibold cursor-pointer"
              >
                Connect Gmail
              </button>
              <button
                type="button"
                onClick={() =>
                  void apiRequest("/api/email/disconnect", "POST").then(() =>
                    void loadStatus()
                  )
                }
                className="px-4 py-1.5 rounded-lg bg-[#080C14] border border-[#FF9D00]/40 text-[#FF9D00] cursor-pointer"
              >
                Disconnect Gmail
              </button>
            </div>
            {gmail && (
              <ol className="list-decimal list-inside space-y-1 text-[#F8FAFC]/70">
                {gmail.setup_steps.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ol>
            )}
          </div>

          <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-2.5">
            <h3 className="font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
              Email Signature
            </h3>
            {(
              [
                ["name", "Name"],
                ["role", "Role"],
                ["phone", "Phone Number"],
                ["website", "Website"],
                ["linkedin", "LinkedIn URL"],
                ["github", "GitHub URL"],
              ] as const
            ).map(([field, label]) => (
              <input
                key={field}
                value={signature[field]}
                onChange={(e) =>
                  setSignature({ ...signature, [field]: e.target.value })
                }
                placeholder={label}
                className="w-full bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5"
              />
            ))}
            <button
              type="button"
              onClick={() =>
                void apiRequest(
                  "/api/email/signature",
                  "PUT",
                  signature as unknown as Record<string, unknown>
                ).then(() => setNotice("Email signature saved."))
              }
              className="px-4 py-1.5 rounded-lg bg-[#00D9FF] text-[#080C14] font-semibold cursor-pointer"
            >
              Save Signature
            </button>
          </div>
        </div>
      )}

      {/* Activity Tab */}
      {tab === "activity" && (
        <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-2 text-xs">
          {activity.map((a) => (
            <div
              key={a.id}
              className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-2.5 flex justify-between"
            >
              <span>
                <strong className="text-[#00D9FF]">{a.action}</strong> —{" "}
                {a.details}
              </span>
              <span className="text-[#F8FAFC]/45">{a.created_at}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
