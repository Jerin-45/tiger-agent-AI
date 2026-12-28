import { useCallback, useEffect, useState } from "react";

interface FileEntry {
  name: string;
  rel_path: string;
  type: "dir" | "file";
  size: number;
}

interface GitStatusData {
  branch: string;
  remotes: string;
  status: string;
  diff: string;
  recent_commits: string[];
}

interface DeveloperPageProps {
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

export function DeveloperPage({ onLogEvent }: DeveloperPageProps) {
  const [tab, setTab] = useState<"workspace" | "git" | "web" | "tools">("workspace");
  const [currentDir, setCurrentDir] = useState(".");
  const [entries, setEntries] = useState<FileEntry[]>([]);
  const [selectedFile, setSelectedFile] = useState("README.md");
  const [explanation, setExplanation] = useState("");
  const [changeInstruction, setChangeInstruction] = useState("");
  const [proposal, setProposal] = useState<{
    proposal_id: string;
    rel_path: string;
    diff: string;
  } | null>(null);

  const [gitInfo, setGitInfo] = useState<GitStatusData | null>(null);
  const [commitMsg, setCommitMsg] = useState("");
  const [siteUrl, setSiteUrl] = useState("http://127.0.0.1:5173");
  const [promptGoal, setPromptGoal] = useState("");
  const [errorInput, setErrorInput] = useState("");
  const [outputPanel, setOutputPanel] = useState<string>("");
  const [error, setError] = useState<string | null>(null);

  const apiGet = useCallback(async (path: string) => {
    const cfg = await getApiConfig();
    const res = await fetch(`${cfg.baseUrl}${path}`, {
      headers: { "X-API-Token": cfg.apiToken },
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    return data;
  }, []);

  const apiPost = useCallback(
    async (path: string, body: Record<string, unknown> = {}) => {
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
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      return data;
    },
    []
  );

  const loadFiles = useCallback(
    async (dirPath: string) => {
      try {
        const data = (await apiGet(
          `/api/developer/files?path=${encodeURIComponent(dirPath)}`
        )) as { entries: FileEntry[] };
        setEntries(data.entries);
        setCurrentDir(dirPath);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to list files");
      }
    },
    [apiGet]
  );

  const loadGit = useCallback(async () => {
    try {
      const data = (await apiGet("/api/developer/git/status")) as GitStatusData;
      setGitInfo(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to read Git status");
    }
  }, [apiGet]);

  useEffect(() => {
    void loadFiles(".");
    void loadGit();
  }, [loadFiles, loadGit]);

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      {/* Header & IDE Launchers */}
      <div className="rounded-2xl bg-[#111827]/90 border border-[#00D9FF]/25 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold tracking-wide text-[#F8FAFC]">
              Developer Assistant
            </h2>
            <p className="text-xs text-[#F8FAFC]/60">
              Antigravity &amp; VS Code integration, code analysis, Git review,
              website testing/security, and approval-gated Vercel deploys
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() =>
                void apiPost("/api/developer/ide/open", {
                  ide: "antigravity",
                  path: currentDir,
                })
                  .then((d) => {
                    setOutputPanel(JSON.stringify(d, null, 2));
                    onLogEvent("DEV", "Opened workspace in Antigravity", "info");
                  })
                  .catch((e) => setError(e.message))
              }
              className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#00D9FF] text-[#080C14] cursor-pointer"
            >
              Open in Antigravity
            </button>
            <button
              type="button"
              onClick={() =>
                void apiPost("/api/developer/ide/open", {
                  ide: "vscode",
                  path: currentDir,
                })
                  .then((d) => {
                    setOutputPanel(JSON.stringify(d, null, 2));
                    onLogEvent("DEV", "Opened workspace in VS Code", "info");
                  })
                  .catch((e) => setError(e.message))
              }
              className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#080C14] border border-[#00D9FF]/40 text-[#00D9FF] cursor-pointer"
            >
              Open in VS Code
            </button>
          </div>
        </div>

        <div className="flex flex-wrap gap-2">
          {(
            [
              ["workspace", "Files & Code Changes"],
              ["git", "Git & GitHub"],
              ["web", "Website Test, Security & Vercel"],
              ["tools", "Prompt & Error Analyzer"],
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

        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs text-rose-300">
            {error}
          </div>
        )}
      </div>

      {/* Workspace Tab */}
      {tab === "workspace" && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <div className="lg:col-span-5 rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
                Project Folder ({currentDir})
              </h3>
              {currentDir !== "." && (
                <button
                  type="button"
                  onClick={() => void loadFiles(".")}
                  className="text-xs text-[#FF9D00] cursor-pointer"
                >
                  Root
                </button>
              )}
            </div>
            <div className="space-y-1 max-h-64 overflow-y-auto">
              {entries.map((entry) => (
                <button
                  key={entry.rel_path}
                  type="button"
                  onClick={() => {
                    if (entry.type === "dir") {
                      void loadFiles(entry.rel_path);
                    } else {
                      setSelectedFile(entry.rel_path);
                    }
                  }}
                  className={`w-full text-left px-3 py-1.5 rounded-lg text-xs font-mono flex justify-between cursor-pointer ${
                    selectedFile === entry.rel_path
                      ? "bg-[#00D9FF]/15 text-[#00D9FF]"
                      : "bg-[#080C14] text-[#F8FAFC]/80 hover:bg-[#080C14]/60"
                  }`}
                >
                  <span>
                    {entry.type === "dir" ? "📁 " : "📄 "}
                    {entry.name}
                  </span>
                </button>
              ))}
            </div>
          </div>

          <div className="lg:col-span-7 rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-mono text-[#00D9FF]">
                Selected: {selectedFile}
              </span>
              <button
                type="button"
                onClick={() =>
                  void apiGet(
                    `/api/developer/explain?path=${encodeURIComponent(selectedFile)}`
                  )
                    .then((d) => setExplanation(d.explanation))
                    .catch((e) => setError(e.message))
                }
                className="px-3 py-1 rounded-lg bg-[#00D9FF]/15 text-[#00D9FF] border border-[#00D9FF]/35 text-xs cursor-pointer"
              >
                Explain Code
              </button>
            </div>

            {explanation && (
              <pre className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-3 text-xs text-[#F8FAFC]/85 whitespace-pre-wrap max-h-40 overflow-auto">
                {explanation}
              </pre>
            )}

            <div className="flex gap-2">
              <input
                value={changeInstruction}
                onChange={(e) => setChangeInstruction(e.target.value)}
                placeholder="Propose code modification instruction..."
                className="flex-1 bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
              />
              <button
                type="button"
                onClick={() =>
                  void apiPost("/api/developer/files/propose", {
                    rel_path: selectedFile,
                    instruction: changeInstruction,
                  })
                    .then((d) => setProposal(d))
                    .catch((e) => setError(e.message))
                }
                className="px-3 py-1.5 rounded-lg bg-[#00D9FF] text-[#080C14] text-xs font-semibold cursor-pointer"
              >
                Propose Diff
              </button>
            </div>

            {proposal && (
              <div className="space-y-2">
                <pre className="rounded-xl bg-[#080C14] border border-[#FF9D00]/35 p-3 text-[11px] font-mono text-[#FF9D00] max-h-44 overflow-auto">
                  {proposal.diff}
                </pre>
                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setProposal(null)}
                    className="px-3 py-1 rounded-lg text-xs bg-[#080C14] border border-[#F8FAFC]/20 cursor-pointer"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      void apiPost("/api/developer/files/apply", {
                        proposal_id: proposal.proposal_id,
                        confirmed: true,
                      })
                        .then((d) => {
                          setOutputPanel(JSON.stringify(d, null, 2));
                          setProposal(null);
                          onLogEvent("DEV", `Applied code change to ${proposal.rel_path}`, "info");
                        })
                        .catch((e) => setError(e.message))
                    }
                    className="px-3 py-1 rounded-lg text-xs font-semibold bg-[#FF9D00] text-[#080C14] cursor-pointer"
                  >
                    Approve &amp; Overwrite File
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Git & GitHub Tab */}
      {tab === "git" && gitInfo && (
        <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
              Git Status &amp; Diff Review (Branch: {gitInfo.branch})
            </h3>
            <button
              type="button"
              onClick={() => void loadGit()}
              className="px-3 py-1 rounded-lg text-xs bg-[#080C14] border border-[#00D9FF]/30 text-[#00D9FF] cursor-pointer"
            >
              Refresh Git
            </button>
          </div>
          <pre className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-3 text-xs font-mono text-[#F8FAFC]/80 max-h-40 overflow-auto">
            {`Remotes:\n${gitInfo.remotes || "(none)"}\n\nStatus:\n${gitInfo.status || "(clean)"}\n\nRecent Commits:\n${gitInfo.recent_commits.join("\n")}`}
          </pre>
          <div className="flex flex-wrap gap-2">
            <input
              value={commitMsg}
              onChange={(e) => setCommitMsg(e.target.value)}
              placeholder="Commit message..."
              className="flex-1 bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
            />
            <button
              type="button"
              disabled={!commitMsg.trim()}
              onClick={() =>
                void apiPost("/api/developer/git/commit", {
                  message: commitMsg,
                  confirmed: true,
                })
                  .then((d) => {
                    setOutputPanel(JSON.stringify(d, null, 2));
                    setCommitMsg("");
                    void loadGit();
                  })
                  .catch((e) => setError(e.message))
              }
              className="px-3 py-1.5 rounded-lg bg-[#FF9D00] text-[#080C14] text-xs font-semibold cursor-pointer disabled:opacity-40"
            >
              Approve &amp; Commit
            </button>
            <button
              type="button"
              onClick={() =>
                void apiPost("/api/developer/git/push", {
                  remote: "origin",
                  branch: gitInfo.branch || "main",
                  confirmed: true,
                })
                  .then((d) => setOutputPanel(JSON.stringify(d, null, 2)))
                  .catch((e) => setError(e.message))
              }
              className="px-3 py-1.5 rounded-lg bg-[#FF9D00]/20 border border-[#FF9D00] text-[#FF9D00] text-xs font-semibold cursor-pointer"
            >
              Approve &amp; Push to GitHub
            </button>
          </div>
        </div>
      )}

      {/* Website Test, Security & Vercel Tab */}
      {tab === "web" && (
        <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
            Website Testing, Security Review &amp; Vercel Deployment
          </h3>
          <div className="flex flex-wrap gap-2">
            <input
              value={siteUrl}
              onChange={(e) => setSiteUrl(e.target.value)}
              className="flex-1 bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
            />
            <button
              type="button"
              onClick={() =>
                void apiPost("/api/developer/website/test", { url: siteUrl })
                  .then((d) => setOutputPanel(JSON.stringify(d, null, 2)))
                  .catch((e) => setError(e.message))
              }
              className="px-3 py-1.5 rounded-lg bg-[#00D9FF] text-[#080C14] text-xs font-semibold cursor-pointer"
            >
              Test Website
            </button>
            <button
              type="button"
              onClick={() =>
                void apiPost("/api/developer/website/security", { url: siteUrl })
                  .then((d) => setOutputPanel(JSON.stringify(d, null, 2)))
                  .catch((e) => setError(e.message))
              }
              className="px-3 py-1.5 rounded-lg bg-[#00D9FF]/15 text-[#00D9FF] border border-[#00D9FF]/40 text-xs font-semibold cursor-pointer"
            >
              Security Review
            </button>
            <button
              type="button"
              onClick={() =>
                void apiPost("/api/developer/deploy/vercel", {
                  confirmed: true,
                  production: true,
                })
                  .then((d) => setOutputPanel(JSON.stringify(d, null, 2)))
                  .catch((e) => setError(e.message))
              }
              className="px-3 py-1.5 rounded-lg bg-[#FF9D00] text-[#080C14] text-xs font-semibold cursor-pointer"
            >
              Approve &amp; Deploy to Vercel
            </button>
          </div>
        </div>
      )}

      {/* Prompt & Error Tools Tab */}
      {tab === "tools" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
              Development Prompt Generator
            </h3>
            <input
              value={promptGoal}
              onChange={(e) => setPromptGoal(e.target.value)}
              placeholder="Feature or refactor goal..."
              className="w-full bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
            />
            <button
              type="button"
              onClick={() =>
                void apiPost("/api/developer/prompt", {
                  goal: promptGoal,
                  context_files: [selectedFile],
                })
                  .then((d) => setOutputPanel(d.prompt))
                  .catch((e) => setError(e.message))
              }
              className="px-3 py-1.5 rounded-lg bg-[#00D9FF] text-[#080C14] text-xs font-semibold cursor-pointer"
            >
              Generate Prompt
            </button>
          </div>

          <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#FF9D00]">
              Error Analysis
            </h3>
            <textarea
              value={errorInput}
              onChange={(e) => setErrorInput(e.target.value)}
              rows={3}
              placeholder="Paste stack trace or error message..."
              className="w-full bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-2 text-xs"
            />
            <button
              type="button"
              onClick={() =>
                void apiPost("/api/developer/error-analysis", {
                  error_text: errorInput,
                  rel_path: selectedFile,
                })
                  .then((d) => setOutputPanel(d.analysis))
                  .catch((e) => setError(e.message))
              }
              className="px-3 py-1.5 rounded-lg bg-[#FF9D00] text-[#080C14] text-xs font-semibold cursor-pointer"
            >
              Analyze Error
            </button>
          </div>
        </div>
      )}

      {/* Execution Progress & Verification Output */}
      {outputPanel && (
        <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-2">
          <div className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
            Execution Progress &amp; Verification
          </div>
          <pre className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-3.5 text-xs font-mono text-[#F8FAFC]/85 whitespace-pre-wrap max-h-60 overflow-auto">
            {outputPanel}
          </pre>
        </div>
      )}
    </div>
  );
}
