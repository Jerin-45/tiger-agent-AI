import { FormEvent, useCallback, useEffect, useState } from "react";

type MemoryCategory =
  | "preference"
  | "client"
  | "project"
  | "task"
  | "execution_result";

interface MemoryItem {
  id: number;
  category: MemoryCategory;
  title: string;
  content: string;
  tags: string;
  status: string;
  created_at: string;
  updated_at: string;
  redacted_fields?: string[];
}

interface ConversationRow {
  id: number;
  session_id: string;
  role: string;
  content: string;
  model?: string | null;
  created_at: string;
}

interface MemoryPageProps {
  onLogEvent: (
    source: string,
    message: string,
    level?: "info" | "warn" | "error"
  ) => void;
}

const CATEGORY_LABELS: Record<MemoryCategory, string> = {
  preference: "Preference",
  client: "Client",
  project: "Project",
  task: "Pending Task",
  execution_result: "Execution Result",
};

async function getApiConfig() {
  if (window.tigerAPI) {
    return window.tigerAPI.getApiConfig();
  }
  return { baseUrl: "http://127.0.0.1:8765", apiToken: "" };
}

export function MemoryPage({ onLogEvent }: MemoryPageProps) {
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [conversations, setConversations] = useState<ConversationRow[]>([]);
  const [activeTab, setActiveTab] = useState<
    "all" | MemoryCategory | "conversations"
  >("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Add form state
  const [newCategory, setNewCategory] = useState<MemoryCategory>("preference");
  const [newTitle, setNewTitle] = useState("");
  const [newContent, setNewContent] = useState("");
  const [newTags, setNewTags] = useState("");
  const [newStatus, setNewStatus] = useState("active");

  // Edit state
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editContent, setEditContent] = useState("");
  const [editTags, setEditTags] = useState("");
  const [editStatus, setEditStatus] = useState("active");

  const loadMemories = useCallback(async () => {
    setError(null);
    try {
      const cfg = await getApiConfig();
      const params = new URLSearchParams();
      if (activeTab !== "all" && activeTab !== "conversations") {
        params.set("category", activeTab);
      }
      if (searchQuery.trim()) {
        params.set("q", searchQuery.trim());
      }
      const res = await fetch(
        `${cfg.baseUrl}/api/memory/items?${params.toString()}`,
        { headers: { "X-API-Token": cfg.apiToken } }
      );
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const data = (await res.json()) as {
        items: MemoryItem[];
        conversations: ConversationRow[];
      };
      setItems(data.items);
      setConversations(data.conversations);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load memory");
    }
  }, [activeTab, searchQuery]);

  useEffect(() => {
    void loadMemories();
  }, [loadMemories]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!newTitle.trim() || !newContent.trim()) {
      return;
    }
    setError(null);
    setNotice(null);
    try {
      const cfg = await getApiConfig();
      const res = await fetch(`${cfg.baseUrl}/api/memory/items`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Token": cfg.apiToken,
        },
        body: JSON.stringify({
          category: newCategory,
          title: newTitle.trim(),
          content: newContent.trim(),
          tags: newTags.trim(),
          status: newCategory === "task" ? "pending" : newStatus,
        }),
      });
      const data = (await res.json()) as {
        item?: MemoryItem;
        detail?: string;
      };
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      if (data.item?.redacted_fields && data.item.redacted_fields.length > 0) {
        setNotice(
          `Sensitive credentials (${data.item.redacted_fields.join(", ")}) were automatically redacted and never stored.`
        );
      }
      setNewTitle("");
      setNewContent("");
      setNewTags("");
      onLogEvent("MEMORY", `Saved ${newCategory} memory`, "info");
      void loadMemories();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save memory");
    }
  };

  const startEdit = (item: MemoryItem) => {
    setEditingId(item.id);
    setEditTitle(item.title);
    setEditContent(item.content);
    setEditTags(item.tags);
    setEditStatus(item.status);
  };

  const handleSaveEdit = async (id: number) => {
    setError(null);
    try {
      const cfg = await getApiConfig();
      const res = await fetch(`${cfg.baseUrl}/api/memory/items/${id}`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          "X-API-Token": cfg.apiToken,
        },
        body: JSON.stringify({
          title: editTitle,
          content: editContent,
          tags: editTags,
          status: editStatus,
        }),
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      setEditingId(null);
      onLogEvent("MEMORY", `Updated memory #${id}`, "info");
      void loadMemories();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update memory");
    }
  };

  const handleDelete = async (id: number) => {
    setError(null);
    try {
      const cfg = await getApiConfig();
      const res = await fetch(`${cfg.baseUrl}/api/memory/items/${id}`, {
        method: "DELETE",
        headers: { "X-API-Token": cfg.apiToken },
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      onLogEvent("MEMORY", `Deleted memory #${id}`, "info");
      void loadMemories();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete memory");
    }
  };

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      {/* Header & Search */}
      <div className="rounded-2xl bg-[#111827]/90 border border-[#00D9FF]/25 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold tracking-wide text-[#F8FAFC]">
              Persistent Personal Memory (SQLite)
            </h2>
            <p className="text-xs text-[#F8FAFC]/60">
              Preferences, clients, projects, pending tasks, execution results,
              and conversation history. Passwords &amp; API keys are never stored.
            </p>
          </div>
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search memories & conversations..."
            className="w-72 bg-[#080C14] border border-[#00D9FF]/30 focus:border-[#00D9FF] rounded-xl px-3.5 py-2 text-xs text-[#F8FAFC] placeholder-[#F8FAFC]/40 outline-none"
          />
        </div>

        {/* Filter Tabs */}
        <div className="flex flex-wrap gap-2">
          {(
            [
              ["all", "All Memories"],
              ["preference", "Preferences"],
              ["client", "Clients"],
              ["project", "Projects"],
              ["task", "Pending Tasks"],
              ["execution_result", "Execution Results"],
              ["conversations", "Conversations"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setActiveTab(id)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium border cursor-pointer transition-colors ${
                activeTab === id
                  ? "bg-[#00D9FF]/15 text-[#00D9FF] border-[#00D9FF]/45"
                  : "bg-[#080C14] text-[#F8FAFC]/70 border-[#00D9FF]/15 hover:text-[#F8FAFC]"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {notice && (
          <div className="rounded-xl border border-[#FF9D00]/40 bg-[#FF9D00]/10 px-4 py-2.5 text-xs text-[#FF9D00]">
            {notice}
          </div>
        )}
        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300">
            {error}
          </div>
        )}
      </div>

      {/* Add Memory Form */}
      <form
        onSubmit={(e) => void handleCreate(e)}
        className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3"
      >
        <div className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
          Store New Memory
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <select
            value={newCategory}
            onChange={(e) => setNewCategory(e.target.value as MemoryCategory)}
            className="bg-[#080C14] border border-[#00D9FF]/25 rounded-xl px-3 py-2 text-xs text-[#F8FAFC] outline-none"
          >
            <option value="preference">User Preference</option>
            <option value="client">Client Information</option>
            <option value="project">Project Details</option>
            <option value="task">Pending Task</option>
            <option value="execution_result">Execution Result</option>
          </select>
          <input
            type="text"
            value={newTitle}
            onChange={(e) => setNewTitle(e.target.value)}
            placeholder="Title (e.g., Preferred Language, Acme Client)"
            className="bg-[#080C14] border border-[#00D9FF]/25 rounded-xl px-3 py-2 text-xs text-[#F8FAFC] outline-none"
          />
          <input
            type="text"
            value={newTags}
            onChange={(e) => setNewTags(e.target.value)}
            placeholder="Tags (comma separated)"
            className="bg-[#080C14] border border-[#00D9FF]/25 rounded-xl px-3 py-2 text-xs text-[#F8FAFC] outline-none"
          />
        </div>
        <div className="flex flex-col sm:flex-row gap-3">
          <input
            type="text"
            value={newContent}
            onChange={(e) => setNewContent(e.target.value)}
            placeholder="Details to remember (never enter passwords or API keys)..."
            className="flex-1 bg-[#080C14] border border-[#00D9FF]/25 rounded-xl px-3 py-2 text-xs text-[#F8FAFC] outline-none"
          />
          <button
            type="submit"
            disabled={!newTitle.trim() || !newContent.trim()}
            className="px-5 py-2 rounded-xl bg-[#00D9FF] text-[#080C14] font-semibold text-xs cursor-pointer disabled:opacity-40"
          >
            Save Memory
          </button>
        </div>
      </form>

      {/* Memory Items or Conversations */}
      {activeTab === "conversations" ? (
        <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-2.5">
          <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
            Stored Conversation History ({conversations.length})
          </h3>
          {conversations.length === 0 ? (
            <p className="text-xs text-[#F8FAFC]/50 py-4 text-center">
              No matching conversation messages found.
            </p>
          ) : (
            conversations.map((msg) => (
              <div
                key={msg.id}
                className="rounded-xl bg-[#080C14]/85 border border-[#00D9FF]/12 p-3 text-xs space-y-1"
              >
                <div className="flex justify-between font-mono text-[10px] text-[#F8FAFC]/50">
                  <span className="text-[#00D9FF]">
                    {msg.role.toUpperCase()} ({msg.session_id})
                  </span>
                  <span>{msg.created_at}</span>
                </div>
                <p className="text-[#F8FAFC]/85 whitespace-pre-wrap">
                  {msg.content}
                </p>
              </div>
            ))
          )}
        </div>
      ) : (
        <div className="space-y-3">
          {items.length === 0 ? (
            <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-6 text-center text-xs text-[#F8FAFC]/55">
              No stored memories match your filter.
            </div>
          ) : (
            items.map((item) => (
              <div
                key={item.id}
                className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-4 space-y-2.5"
              >
                {editingId === item.id ? (
                  <div className="space-y-2.5">
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                      <input
                        type="text"
                        value={editTitle}
                        onChange={(e) => setEditTitle(e.target.value)}
                        className="bg-[#080C14] border border-[#00D9FF]/30 rounded-lg px-3 py-1.5 text-xs text-[#F8FAFC]"
                      />
                      <input
                        type="text"
                        value={editTags}
                        onChange={(e) => setEditTags(e.target.value)}
                        placeholder="Tags"
                        className="bg-[#080C14] border border-[#00D9FF]/30 rounded-lg px-3 py-1.5 text-xs text-[#F8FAFC]"
                      />
                      <select
                        value={editStatus}
                        onChange={(e) => setEditStatus(e.target.value)}
                        className="bg-[#080C14] border border-[#00D9FF]/30 rounded-lg px-3 py-1.5 text-xs text-[#F8FAFC]"
                      >
                        <option value="active">active</option>
                        <option value="pending">pending</option>
                        <option value="completed">completed</option>
                      </select>
                    </div>
                    <textarea
                      value={editContent}
                      onChange={(e) => setEditContent(e.target.value)}
                      rows={3}
                      className="w-full bg-[#080C14] border border-[#00D9FF]/30 rounded-lg px-3 py-2 text-xs text-[#F8FAFC]"
                    />
                    <div className="flex justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="px-3 py-1.5 rounded-lg text-xs bg-[#080C14] border border-[#F8FAFC]/20 text-[#F8FAFC]/75 cursor-pointer"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleSaveEdit(item.id)}
                        className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#00D9FF] text-[#080C14] cursor-pointer"
                      >
                        Save Changes
                      </button>
                    </div>
                  </div>
                ) : (
                  <>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="px-2 py-0.5 rounded text-[10px] font-mono uppercase bg-[#00D9FF]/12 text-[#00D9FF] border border-[#00D9FF]/30">
                          {CATEGORY_LABELS[item.category]}
                        </span>
                        <h4 className="text-sm font-semibold text-[#F8FAFC]">
                          {item.title}
                        </h4>
                        <span className="text-[10px] font-mono text-[#FF9D00]">
                          [{item.status}]
                        </span>
                      </div>

                      <div className="flex items-center gap-2">
                        <span className="text-[10px] font-mono text-[#F8FAFC]/40">
                          {item.updated_at}
                        </span>
                        <button
                          type="button"
                          onClick={() => startEdit(item)}
                          className="px-2.5 py-1 rounded-lg text-[11px] bg-[#080C14] border border-[#00D9FF]/30 text-[#00D9FF] cursor-pointer"
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDelete(item.id)}
                          className="px-2.5 py-1 rounded-lg text-[11px] bg-[#080C14] border border-rose-500/35 text-rose-300 cursor-pointer"
                        >
                          Delete
                        </button>
                      </div>
                    </div>
                    <p className="text-xs text-[#F8FAFC]/80 whitespace-pre-wrap">
                      {item.content}
                    </p>
                    {item.tags && (
                      <div className="text-[10px] font-mono text-[#F8FAFC]/45">
                        Tags: {item.tags}
                      </div>
                    )}
                  </>
                )}
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
