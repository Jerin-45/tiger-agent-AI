import { FormEvent, useCallback, useEffect, useState } from "react";

interface ControlStatus {
  emergency_halted: boolean;
  permissions: Record<string, boolean>;
  approved_file_sandbox: string;
  screenshots_dir: string;
  allowlisted_apps: string[];
  allowlisted_commands: string[];
  folder_aliases: string[];
}

interface ActionPreview {
  action_id: string;
  tool_name: string;
  arguments: Record<string, unknown>;
  risk_level: "safe" | "sensitive" | "destructive";
  requires_confirmation: boolean;
  human_summary: string;
  permission_ok: boolean;
  permission_reason: string | null;
  planner_source?: string;
}

interface ControlLog {
  id: number;
  action_id: string;
  tool_name: string;
  arguments_json: string;
  risk_level: string;
  status: string;
  result_summary: string;
  created_at: string;
}

interface ComputerControlPageProps {
  emergencyStopped: boolean;
  onLogEvent: (source: string, message: string, level?: "info" | "warn" | "error") => void;
}

const PERMISSION_LABELS: Record<string, string> = {
  allow_apps: "Open Installed Apps",
  allow_folders: "Open Approved Folders",
  allow_input: "Mouse, Keyboard & Typing",
  allow_screenshots: "Capture Screenshots",
  allow_files: "Manage Approved Files",
  allow_terminal: "Allowlisted Terminal Commands",
  allow_cloud_vision: "Send Screenshots to Gemini Vision",
  allow_browser: "Structured Browser Automation (Playwright)",
  allow_camera_capture: "Camera Image/Video Capture",
};

async function getApiConfig() {
  if (window.tigerAPI) {
    return window.tigerAPI.getApiConfig();
  }
  return { baseUrl: "http://127.0.0.1:8765", apiToken: "" };
}

export function ComputerControlPage({
  emergencyStopped,
  onLogEvent,
}: ComputerControlPageProps) {
  const [prompt, setPrompt] = useState("");
  const [status, setStatus] = useState<ControlStatus | null>(null);
  const [preview, setPreview] = useState<ActionPreview | null>(null);
  const [execResult, setExecResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [logs, setLogs] = useState<ControlLog[]>([]);
  const [busy, setBusy] = useState(false);

  const [screenQuestion, setScreenQuestion] = useState(
    "Identify any visible errors, explain them, and suggest solutions."
  );
  const [cloudApproved, setCloudApproved] = useState(false);
  const [screenResult, setScreenResult] = useState<string | null>(null);
  const [browserUrl, setBrowserUrl] = useState("http://127.0.0.1:8765/api/health");
  const [browserGoal, setBrowserGoal] = useState("Inspect page and capture screenshot");
  const [browserPlan, setBrowserPlan] = useState<{
    plan_id: string;
    goal: string;
    steps: Array<Record<string, unknown>>;
    permission_ok: boolean;
  } | null>(null);
  const [browserResult, setBrowserResult] = useState<string | null>(null);

  const loadStatusAndLogs = useCallback(async () => {
    try {
      const cfg = await getApiConfig();
      const headers = { "X-API-Token": cfg.apiToken };
      const [statusRes, logsRes] = await Promise.all([
        fetch(`${cfg.baseUrl}/api/control/status`, { headers }),
        fetch(`${cfg.baseUrl}/api/control/logs?limit=25`, { headers }),
      ]);
      if (statusRes.ok) {
        setStatus((await statusRes.json()) as ControlStatus);
      }
      if (logsRes.ok) {
        const logsData = (await logsRes.json()) as { logs: ControlLog[] };
        setLogs(logsData.logs);
      }
    } catch {
      // Ignore transient load error
    }
  }, []);

  useEffect(() => {
    void loadStatusAndLogs();
  }, [loadStatusAndLogs]);

  const handleTogglePermission = async (key: string, enabled: boolean) => {
    setError(null);
    try {
      const cfg = await getApiConfig();
      const res = await fetch(`${cfg.baseUrl}/api/control/permissions`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Token": cfg.apiToken,
        },
        body: JSON.stringify({ key, enabled }),
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const data = (await res.json()) as { permissions: Record<string, boolean> };
      setStatus((prev) =>
        prev ? { ...prev, permissions: data.permissions } : prev
      );
      onLogEvent(
        "CONTROL",
        `Permission '${key}' set to ${enabled ? "ENABLED" : "DISABLED"}`,
        "info"
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update permission");
    }
  };

  const requestPreview = async (
    endpoint: "/api/control/plan" | "/api/control/preview",
    body: Record<string, unknown>
  ) => {
    setError(null);
    setExecResult(null);
    setBusy(true);
    try {
      const cfg = await getApiConfig();
      const res = await fetch(`${cfg.baseUrl}${endpoint}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Token": cfg.apiToken,
        },
        body: JSON.stringify(body),
      });
      const data = (await res.json()) as ActionPreview & { detail?: string };
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      setPreview(data);
      void loadStatusAndLogs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to preview action");
    } finally {
      setBusy(false);
    }
  };

  const handlePlanSubmit = (e: FormEvent) => {
    e.preventDefault();
    const cleaned = prompt.trim();
    if (!cleaned || busy || emergencyStopped) {
      return;
    }
    void requestPreview("/api/control/plan", { prompt: cleaned });
  };

  const handleExecutePreview = async () => {
    if (!preview || busy || emergencyStopped) {
      return;
    }
    setError(null);
    setBusy(true);
    try {
      const cfg = await getApiConfig();
      const res = await fetch(`${cfg.baseUrl}/api/control/execute`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Token": cfg.apiToken,
        },
        body: JSON.stringify({
          action_id: preview.action_id,
          confirmed: true,
        }),
      });
      const data = (await res.json()) as {
        status?: string;
        result?: unknown;
        detail?: string;
      };
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      setExecResult(JSON.stringify(data.result, null, 2));
      onLogEvent("CONTROL", `Executed: ${preview.human_summary}`, "info");
      setPreview(null);
      void loadStatusAndLogs();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Execution failed";
      setError(msg);
      onLogEvent("CONTROL", msg, "error");
      void loadStatusAndLogs();
    } finally {
      setBusy(false);
    }
  };

  const handleClearLogs = async () => {
    try {
      const cfg = await getApiConfig();
      await fetch(`${cfg.baseUrl}/api/control/logs`, {
        method: "DELETE",
        headers: { "X-API-Token": cfg.apiToken },
      });
      setLogs([]);
    } catch {
      // Ignore
    }
  };

  const handleAnalyzeScreen = async () => {
    if (busy || emergencyStopped) {
      return;
    }
    setError(null);
    setScreenResult(null);
    setBusy(true);
    try {
      const cfg = await getApiConfig();
      const res = await fetch(`${cfg.baseUrl}/api/screen/analyze`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Token": cfg.apiToken,
        },
        body: JSON.stringify({
          question: screenQuestion,
          cloud_vision_approved: cloudApproved,
        }),
      });
      const data = (await res.json()) as { detail?: string };
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      setScreenResult(JSON.stringify(data, null, 2));
      onLogEvent("SCREEN", "Screen understanding analysis completed", "info");
      void loadStatusAndLogs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Screen analysis failed");
    } finally {
      setBusy(false);
    }
  };

  const handlePlanBrowser = async () => {
    if (busy || emergencyStopped) {
      return;
    }
    setError(null);
    setBrowserResult(null);
    setBusy(true);
    try {
      const cfg = await getApiConfig();
      const res = await fetch(`${cfg.baseUrl}/api/screen/browser/plan`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Token": cfg.apiToken,
        },
        body: JSON.stringify({ goal: browserGoal, start_url: browserUrl }),
      });
      const data = (await res.json()) as {
        plan_id: string;
        goal: string;
        steps: Array<Record<string, unknown>>;
        permission_ok: boolean;
        detail?: string;
      };
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      setBrowserPlan(data);
      void loadStatusAndLogs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Browser planning failed");
    } finally {
      setBusy(false);
    }
  };

  const handleExecuteBrowser = async () => {
    if (!browserPlan || busy || emergencyStopped) {
      return;
    }
    setError(null);
    setBusy(true);
    try {
      const cfg = await getApiConfig();
      const res = await fetch(`${cfg.baseUrl}/api/screen/browser/execute`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Token": cfg.apiToken,
        },
        body: JSON.stringify({ plan_id: browserPlan.plan_id, confirmed: true }),
      });
      const data = (await res.json()) as { detail?: string };
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      setBrowserResult(JSON.stringify(data, null, 2));
      setBrowserPlan(null);
      onLogEvent("BROWSER", "Playwright task executed and verified", "info");
      void loadStatusAndLogs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Browser execution failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      {/* Natural Language Command Bar + Quick Tools */}
      <div className="rounded-2xl bg-[#111827]/90 border border-[#00D9FF]/25 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold tracking-wide text-[#F8FAFC]">
              Secure Computer Control Agent
            </h2>
            <p className="text-xs text-[#F8FAFC]/60">
              PyAutoGUI + pywinauto structured Windows automation with action
              previews, permissions &amp; confirmation
            </p>
          </div>
          <span
            className={`px-3 py-1 rounded-full text-xs font-mono uppercase border ${
              emergencyStopped || status?.emergency_halted
                ? "bg-[#FF9D00]/20 text-[#FF9D00] border-[#FF9D00]"
                : "bg-[#00D9FF]/12 text-[#00D9FF] border-[#00D9FF]/35"
            }`}
          >
            {emergencyStopped || status?.emergency_halted
              ? "EMERGENCY HALTED"
              : "SAFEGUARD ACTIVE"}
          </span>
        </div>

        <form onSubmit={handlePlanSubmit} className="flex gap-2.5">
          <input
            type="text"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            disabled={busy || emergencyStopped}
            placeholder="Describe an action (e.g., 'open calculator', 'open chrome', 'take a screenshot', 'read system info', 'git status')..."
            className="flex-1 bg-[#080C14]/85 border border-[#00D9FF]/20 focus:border-[#00D9FF]/60 rounded-xl px-4 py-2.5 text-sm text-[#F8FAFC] placeholder-[#F8FAFC]/40 outline-none"
          />
          <button
            type="submit"
            disabled={busy || emergencyStopped || prompt.trim().length === 0}
            className="px-5 py-2.5 rounded-xl bg-[#00D9FF] hover:bg-[#33e1ff] text-[#080C14] font-semibold text-sm cursor-pointer disabled:opacity-40"
          >
            Preview Action
          </button>
        </form>

        <div className="flex flex-wrap gap-2">
          {[
            { label: "Camera", tool: "open_app", args: { app_name: "camera" } },
            { label: "WhatsApp", tool: "open_app", args: { app_name: "whatsapp" } },
            { label: "Calculator", tool: "open_app", args: { app_name: "calculator" } },
            { label: "Notepad", tool: "open_app", args: { app_name: "notepad" } },
            { label: "Chrome", tool: "open_app", args: { app_name: "chrome" } },
            { label: "Edge", tool: "open_app", args: { app_name: "edge" } },
            { label: "VS Code", tool: "open_app", args: { app_name: "vscode" } },
            { label: "Antigravity", tool: "open_app", args: { app_name: "antigravity" } },
            { label: "Settings", tool: "open_app", args: { app_name: "settings" } },
            { label: "Workspace Folder", tool: "open_folder", args: { folder_path: "workspace" } },
            { label: "System Info", tool: "read_system_info", args: {} },
            { label: "Screenshot", tool: "capture_screenshot", args: {} },
          ].map((quick) => (
            <button
              key={quick.label}
              type="button"
              disabled={busy || emergencyStopped}
              onClick={() =>
                void requestPreview("/api/control/preview", {
                  tool_name: quick.tool,
                  arguments: quick.args,
                })
              }
              className="px-3 py-1.5 rounded-lg text-xs font-mono bg-[#080C14] border border-[#00D9FF]/25 text-[#00D9FF] hover:bg-[#00D9FF]/12 cursor-pointer disabled:opacity-40"
            >
              {quick.label}
            </button>
          ))}
        </div>

        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300">
            {error}
          </div>
        )}
      </div>

      {/* Action Preview & Confirmation + Permissions */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-7 rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-4">
          <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
            Action Preview &amp; Confirmation
          </h3>

          {!preview ? (
            <div className="rounded-xl bg-[#080C14]/75 border border-[#00D9FF]/10 p-5 text-xs text-[#F8FAFC]/55">
              Select a quick action or enter a natural-language command above to
              inspect its validated tool call before execution.
            </div>
          ) : (
            <div className="rounded-xl bg-[#080C14]/90 border border-[#00D9FF]/30 p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-sm font-bold text-[#F8FAFC]">
                  {preview.tool_name}
                </span>
                <span
                  className={`px-2.5 py-0.5 rounded-full text-[10px] font-mono uppercase border ${
                    preview.risk_level === "destructive"
                      ? "bg-rose-500/15 text-rose-300 border-rose-500/40"
                      : preview.risk_level === "sensitive"
                        ? "bg-[#FF9D00]/15 text-[#FF9D00] border-[#FF9D00]/40"
                        : "bg-[#00D9FF]/15 text-[#00D9FF] border-[#00D9FF]/40"
                  }`}
                >
                  {preview.risk_level}
                  {preview.requires_confirmation ? " • CONFIRMATION REQUIRED" : ""}
                </span>
              </div>

              <p className="text-sm text-[#F8FAFC]/85">{preview.human_summary}</p>

              <pre className="rounded-lg bg-[#111827] border border-[#00D9FF]/15 p-3 text-xs font-mono text-[#00D9FF] overflow-x-auto">
                {JSON.stringify(preview.arguments, null, 2)}
              </pre>

              {!preview.permission_ok && (
                <div className="rounded-lg border border-[#FF9D00]/40 bg-[#FF9D00]/10 px-3 py-2 text-xs text-[#FF9D00]">
                  {preview.permission_reason} Enable the permission on the right
                  to run this action.
                </div>
              )}

              <div className="flex justify-end gap-2.5 pt-1">
                <button
                  type="button"
                  onClick={() => setPreview(null)}
                  className="px-4 py-2 rounded-xl text-xs font-medium bg-[#111827] border border-[#F8FAFC]/20 text-[#F8FAFC]/75 hover:text-[#F8FAFC] cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={busy || emergencyStopped || !preview.permission_ok}
                  onClick={() => void handleExecutePreview()}
                  className="px-4 py-2 rounded-xl text-xs font-semibold bg-[#FF9D00] hover:bg-[#ffb033] text-[#080C14] cursor-pointer disabled:opacity-40"
                >
                  {preview.requires_confirmation
                    ? "Confirm & Execute"
                    : "Execute Action"}
                </button>
              </div>
            </div>
          )}

          {execResult && (
            <div className="space-y-1.5">
              <div className="text-[11px] font-mono uppercase tracking-wider text-[#00D9FF]">
                Execution Output
              </div>
              <pre className="rounded-xl bg-[#080C14]/90 border border-[#00D9FF]/20 p-3 text-xs font-mono text-[#F8FAFC]/85 max-h-52 overflow-auto">
                {execResult}
              </pre>
            </div>
          )}
        </div>

        {/* Permission Controls */}
        <div className="lg:col-span-5 rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
            Permission Controls
          </h3>
          <div className="space-y-2">
            {Object.entries(PERMISSION_LABELS).map(([key, label]) => {
              const enabled = Boolean(status?.permissions?.[key]);
              return (
                <div
                  key={key}
                  className="flex items-center justify-between rounded-xl bg-[#080C14]/80 border border-[#00D9FF]/12 px-3.5 py-2.5"
                >
                  <span className="text-xs text-[#F8FAFC]/85">{label}</span>
                  <button
                    type="button"
                    onClick={() => void handleTogglePermission(key, !enabled)}
                    className={`px-3 py-1 rounded-lg text-[11px] font-mono border cursor-pointer transition-colors ${
                      enabled
                        ? "bg-[#00D9FF]/15 text-[#00D9FF] border-[#00D9FF]/40"
                        : "bg-[#111827] text-[#F8FAFC]/50 border-[#F8FAFC]/15"
                    }`}
                  >
                    {enabled ? "ENABLED" : "DISABLED"}
                  </button>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Screen Understanding & Structured Browser Tasks */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
            Screen Understanding (OCR + UIA + Gemini Vision)
          </h3>
          <input
            type="text"
            value={screenQuestion}
            onChange={(e) => setScreenQuestion(e.target.value)}
            className="w-full bg-[#080C14]/85 border border-[#00D9FF]/20 rounded-xl px-3 py-2 text-xs text-[#F8FAFC] outline-none"
          />
          <label className="flex items-center gap-2 text-xs text-[#F8FAFC]/80 cursor-pointer">
            <input
              type="checkbox"
              checked={cloudApproved}
              onChange={(e) => setCloudApproved(e.target.checked)}
              className="accent-[#FF9D00]"
            />
            <span>
              Approve sending redacted screenshot to Gemini Vision (requires
              permission)
            </span>
          </label>
          <button
            type="button"
            disabled={busy || emergencyStopped}
            onClick={() => void handleAnalyzeScreen()}
            className="px-4 py-2 rounded-xl text-xs font-semibold bg-[#00D9FF] text-[#080C14] cursor-pointer disabled:opacity-40"
          >
            Analyze Visible Screen
          </button>
          {screenResult && (
            <pre className="rounded-xl bg-[#080C14]/90 border border-[#00D9FF]/20 p-3 text-xs font-mono text-[#F8FAFC]/85 max-h-56 overflow-auto">
              {screenResult}
            </pre>
          )}
        </div>

        <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
            Structured Browser Automation (Playwright)
          </h3>
          <input
            type="text"
            value={browserUrl}
            onChange={(e) => setBrowserUrl(e.target.value)}
            placeholder="Approved URL (http://127.0.0.1:... or https://...)"
            className="w-full bg-[#080C14]/85 border border-[#00D9FF]/20 rounded-xl px-3 py-2 text-xs text-[#F8FAFC] outline-none"
          />
          <input
            type="text"
            value={browserGoal}
            onChange={(e) => setBrowserGoal(e.target.value)}
            placeholder="Browser task goal..."
            className="w-full bg-[#080C14]/85 border border-[#00D9FF]/20 rounded-xl px-3 py-2 text-xs text-[#F8FAFC] outline-none"
          />
          <div className="flex gap-2">
            <button
              type="button"
              disabled={busy || emergencyStopped}
              onClick={() => void handlePlanBrowser()}
              className="px-4 py-2 rounded-xl text-xs font-semibold bg-[#00D9FF] text-[#080C14] cursor-pointer disabled:opacity-40"
            >
              Plan Browser Task
            </button>
            {browserPlan && (
              <button
                type="button"
                disabled={busy || emergencyStopped || !browserPlan.permission_ok}
                onClick={() => void handleExecuteBrowser()}
                className="px-4 py-2 rounded-xl text-xs font-semibold bg-[#FF9D00] text-[#080C14] cursor-pointer disabled:opacity-40"
              >
                Confirm &amp; Execute ({browserPlan.steps.length} steps)
              </button>
            )}
          </div>
          {browserPlan && (
            <pre className="rounded-xl bg-[#080C14]/90 border border-[#FF9D00]/30 p-3 text-xs font-mono text-[#FF9D00] max-h-40 overflow-auto">
              {JSON.stringify(browserPlan.steps, null, 2)}
            </pre>
          )}
          {browserResult && (
            <pre className="rounded-xl bg-[#080C14]/90 border border-[#00D9FF]/20 p-3 text-xs font-mono text-[#F8FAFC]/85 max-h-48 overflow-auto">
              {browserResult}
            </pre>
          )}
        </div>
      </div>

      {/* Execution Logs */}
      <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
            Execution Audit Logs (SQLite)
          </h3>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => void loadStatusAndLogs()}
              className="px-3 py-1 rounded-lg text-xs bg-[#080C14] border border-[#00D9FF]/30 text-[#00D9FF] cursor-pointer"
            >
              Refresh
            </button>
            <button
              type="button"
              onClick={() => void handleClearLogs()}
              className="px-3 py-1 rounded-lg text-xs bg-[#080C14] border border-[#FF9D00]/30 text-[#FF9D00] cursor-pointer"
            >
              Clear
            </button>
          </div>
        </div>

        <div className="max-h-56 overflow-y-auto space-y-2">
          {logs.length === 0 ? (
            <div className="text-xs text-[#F8FAFC]/50 py-4 text-center">
              No computer control actions recorded yet.
            </div>
          ) : (
            logs.map((log) => (
              <div
                key={log.id}
                className="rounded-xl bg-[#080C14]/85 border border-[#00D9FF]/12 px-3.5 py-2 text-xs flex flex-wrap items-center justify-between gap-2"
              >
                <div className="space-y-0.5 min-w-0">
                  <div className="flex items-center gap-2 font-mono">
                    <span className="text-[#00D9FF]">{log.tool_name}</span>
                    <span
                      className={
                        log.status === "executed"
                          ? "text-emerald-400"
                          : log.status === "blocked" || log.status === "halted"
                            ? "text-[#FF9D00]"
                            : log.status === "error"
                              ? "text-rose-400"
                              : "text-[#F8FAFC]/60"
                      }
                    >
                      [{log.status.toUpperCase()}]
                    </span>
                    <span className="text-[#F8FAFC]/40">{log.created_at}</span>
                  </div>
                  <p className="text-[#F8FAFC]/80 truncate">
                    {log.result_summary}
                  </p>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
