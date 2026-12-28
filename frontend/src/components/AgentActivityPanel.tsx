import { ActivityEvent } from "../types/tiger";

interface AgentActivityPanelProps {
  events: ActivityEvent[];
  emergencyStopped: boolean;
}

export function AgentActivityPanel({
  events,
  emergencyStopped,
}: AgentActivityPanelProps) {
  return (
    <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-4 flex flex-col h-full min-h-[230px]">
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
            Agent Activity
          </h3>
          <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-[#FF9D00]/10 text-[#FF9D00] border border-[#FF9D00]/30">
            Agent Runtime Not Implemented
          </span>
        </div>
        <span
          className={`text-[10px] font-mono ${
            emergencyStopped ? "text-[#FF9D00]" : "text-[#F8FAFC]/50"
          }`}
        >
          {emergencyStopped ? "HALTED" : "IDLE"}
        </span>
      </div>

      <div className="flex-1 overflow-y-auto space-y-2 pr-1 max-h-52">
        {events.length === 0 ? (
          <div className="text-xs text-[#F8FAFC]/50 py-6 text-center">
            No local events recorded yet.
          </div>
        ) : (
          events.map((ev) => {
            const levelColor =
              ev.level === "error"
                ? "text-rose-400 border-rose-500/30 bg-rose-500/10"
                : ev.level === "warn"
                  ? "text-[#FF9D00] border-[#FF9D00]/30 bg-[#FF9D00]/10"
                  : "text-[#00D9FF] border-[#00D9FF]/25 bg-[#00D9FF]/5";
            return (
              <div
                key={ev.id}
                className="rounded-xl bg-[#080C14]/85 border border-[#00D9FF]/12 px-3 py-2 text-xs flex items-start justify-between gap-3"
              >
                <div className="space-y-0.5 min-w-0">
                  <div className="flex items-center gap-2">
                    <span
                      className={`text-[10px] font-mono px-1.5 py-0.2 rounded border ${levelColor}`}
                    >
                      {ev.source}
                    </span>
                    <span className="text-[10px] font-mono text-[#F8FAFC]/40">
                      {ev.timestamp}
                    </span>
                  </div>
                  <p className="text-[#F8FAFC]/85 break-words">{ev.message}</p>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
