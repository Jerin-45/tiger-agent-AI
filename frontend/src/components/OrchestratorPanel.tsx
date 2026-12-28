import { FormEvent, useCallback, useEffect, useState } from "react";

interface OrchestratorTaskResult {
  task_id: string;
  user_prompt: string;
  selected_agent: string;
  plan: string[];
  required_permission: string | null;
  requires_confirmation: boolean;
  step_count: number;
  max_steps: number;
  status: string;
  verified: boolean;
  error: string | null;
  result: Record<string, unknown>;
  activity_log: Array<{
    timestamp: string;
    node: string;
    level: string;
    message: string;
  }>;
}

interface OrchestratorPanelProps {
  emergencyStopped: boolean;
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

export function OrchestratorPanel({
  emergencyStopped,
  onLogEvent,
}: OrchestratorPanelProps) {
  const [agents, setAgents] = useState<Record<string, string>>({});
  const [prompt, setPrompt] = useState("");
  const [task, setTask] = useState<OrchestratorTaskResult | null>(null);
  const [busy, setBusy] = useState(false);

  const loadStatus = useCallback(async () => {
    try {
      const cfg = await getApiConfig();
      const res = await fetch(`${cfg.baseUrl}/api/orchestrator/status`, {
        headers: { "X-API-Token": cfg.apiToken },
      });
      if (res.ok) {
        const data = (await res.json()) as { agents: Record<string, string> };
        setAgents(data.agents);
      }
    } catch {
      // Ignore
    }
  }, []);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  const runTask = async (taskPrompt: string, confirmed = false) => {
    if (!taskPrompt.trim() || busy || emergencyStopped) return;
    setBusy(true);
    try {
      const cfg = await getApiConfig();
      const res = await fetch(`${cfg.baseUrl}/api/orchestrator/run`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Token": cfg.apiToken,
        },
        body: JSON.stringify({
          prompt: taskPrompt.trim(),
          confirmed,
          max_steps: 6,
        }),
      });
      const data = (await res.json()) as OrchestratorTaskResult;
      setTask(data);
      onLogEvent(
        "ORCHESTRATOR",
        `[${data.selected_agent || "core"}] ${data.status.toUpperCase()} (verified=${data.verified})`,
        data.status === "completed" ? "info" : "warn"
      );
      void loadStatus();
    } catch (err) {
      onLogEvent(
        "ORCHESTRATOR",
        err instanceof Error ? err.message : "Orchestrator run failed",
        "error"
      );
    } finally {
      setBusy(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void runTask(prompt, false);
    setPrompt("");
  };

  const handleResume = async () => {
    if (!task) return;
    setBusy(true);
    try {
      const cfg = await getApiConfig();
      const res = await fetch(
        `${cfg.baseUrl}/api/orchestrator/tasks/${task.task_id}/resume`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-API-Token": cfg.apiToken,
          },
          body: JSON.stringify({ confirmed: true }),
        }
      );
      const data = (await res.json()) as OrchestratorTaskResult;
      setTask(data);
      void loadStatus();
    } finally {
      setBusy(false);
    }
  };

  const handleCancel = async () => {
    if (!task) return;
    const cfg = await getApiConfig();
    await fetch(
      `${cfg.baseUrl}/api/orchestrator/tasks/${task.task_id}/cancel`,
      {
        method: "POST",
        headers: { "X-API-Token": cfg.apiToken },
      }
    );
    setTask((prev) => (prev ? { ...prev, status: "cancelled" } : prev));
    onLogEvent("ORCHESTRATOR", `Cancelled task ${task.task_id}`, "warn");
  };

  return (
    <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
            LangGraph Multi-Agent Orchestrator
          </h3>
          <p className="text-[11px] text-[#F8FAFC]/55">
            Routes intent across 7 connected agents with planning, permission
            checks, execution limits &amp; verification
          </p>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {Object.entries(agents).map(([name, state]) => (
            <span
              key={name}
              className={`px-2 py-0.5 rounded-full text-[10px] font-mono border ${
                state === "active"
                  ? "bg-[#FF9D00]/20 text-[#FF9D00] border-[#FF9D00]"
                  : state === "error"
                    ? "bg-rose-500/15 text-rose-300 border-rose-500/40"
                    : "bg-[#00D9FF]/10 text-[#00D9FF] border-[#00D9FF]/30"
              }`}
            >
              {name}: {state}
            </span>
          ))}
        </div>
      </div>

      <form onSubmit={handleSubmit} className="flex flex-wrap gap-2">
        <input
          type="text"
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          disabled={busy || emergencyStopped}
          placeholder="Orchestrate any task (e.g., 'check git status', 'show revenue dashboard', 'read system info')..."
          className="flex-1 min-w-[220px] bg-[#080C14]/85 border border-[#00D9FF]/20 rounded-xl px-3.5 py-2 text-xs text-[#F8FAFC] outline-none"
        />
        <button
          type="submit"
          disabled={busy || emergencyStopped || !prompt.trim()}
          className="px-4 py-2 rounded-xl bg-[#00D9FF] text-[#080C14] font-semibold text-xs cursor-pointer disabled:opacity-40"
        >
          {busy ? "Running..." : "Orchestrate"}
        </button>
      </form>

      <div className="flex flex-wrap gap-1.5">
        {[
          "Check git status",
          "Show revenue dashboard",
          "Check voice status",
          "Retrieve my stored memories",
          "Meta Ads ROAS report",
          "Inspect system info",
        ].map((sample) => (
          <button
            key={sample}
            type="button"
            disabled={busy || emergencyStopped}
            onClick={() => void runTask(sample, false)}
            className="px-2.5 py-1 rounded-lg text-[11px] font-mono bg-[#080C14] border border-[#00D9FF]/20 text-[#00D9FF] hover:bg-[#00D9FF]/10 cursor-pointer disabled:opacity-40"
          >
            {sample}
          </button>
        ))}
      </div>

      {task && (
        <div className="rounded-xl bg-[#080C14]/90 border border-[#00D9FF]/25 p-4 space-y-2.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="font-mono">
              <span className="text-[#00D9FF]">{task.selected_agent}</span> •{" "}
              <span className="text-[#FF9D00]">{task.status.toUpperCase()}</span>{" "}
              • Steps: {task.step_count}/{task.max_steps} • Verified:{" "}
              {String(task.verified)}
            </div>
            <div className="flex gap-2">
              {(task.status === "awaiting_confirmation" ||
                task.status === "awaiting_permission") && (
                <button
                  type="button"
                  onClick={() => void handleResume()}
                  className="px-3 py-1 rounded-lg bg-[#FF9D00] text-[#080C14] font-semibold cursor-pointer"
                >
                  Approve &amp; Resume
                </button>
              )}
              {task.status === "running" && (
                <button
                  type="button"
                  onClick={() => void handleCancel()}
                  className="px-3 py-1 rounded-lg bg-rose-500/20 text-rose-300 border border-rose-500/40 cursor-pointer"
                >
                  Cancel
                </button>
              )}
            </div>
          </div>

          {task.error && (
            <div className="text-[#FF9D00] font-mono">{task.error}</div>
          )}

          <div className="space-y-1 text-[11px] font-mono text-[#F8FAFC]/70">
            {task.activity_log.map((entry, idx) => (
              <div key={idx}>
                [{entry.timestamp}] ({entry.node}) {entry.message}
              </div>
            ))}
          </div>

          {Object.keys(task.result || {}).length > 0 && (
            <pre className="rounded-lg bg-[#111827] border border-[#00D9FF]/15 p-2.5 text-[11px] font-mono text-[#F8FAFC]/85 max-h-40 overflow-auto">
              {JSON.stringify(task.result, null, 2)}
            </pre>
          )}
        </div>
      )}
    </div>
  );
}
