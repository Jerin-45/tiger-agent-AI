import { SystemStats } from "../vite-env";

interface SystemMonitorProps {
  stats: SystemStats | null;
  electronAvailable: boolean;
}

export function SystemMonitor({
  stats,
  electronAvailable,
}: SystemMonitorProps) {
  return (
    <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-4 space-y-4">
      <div className="flex items-center justify-between">
        <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
          System Telemetry
        </h3>
        <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-[#00D9FF]/10 text-[#00D9FF] border border-[#00D9FF]/30">
          {electronAvailable ? "LIVE OS" : "ELECTRON REQUIRED"}
        </span>
      </div>

      {!electronAvailable || !stats ? (
        <div className="rounded-xl bg-[#080C14]/80 border border-[#FF9D00]/25 p-3 text-xs text-[#F8FAFC]/70">
          Live CPU and RAM telemetry is provided by the Electron desktop host.
          Launch via Electron to view real hardware metrics.
        </div>
      ) : (
        <div className="space-y-4">
          {/* CPU Usage */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-xs">
              <span className="text-[#F8FAFC]/80 font-medium">
                CPU Utilization ({stats.cpuCores} cores)
              </span>
              <span className="font-mono text-[#00D9FF] font-semibold">
                {stats.cpuPercent.toFixed(1)}%
              </span>
            </div>
            <div className="h-2 rounded-full bg-[#080C14] border border-[#00D9FF]/15 overflow-hidden">
              <div
                className="h-full rounded-full transition-all duration-500"
                style={{
                  width: `${Math.min(100, Math.max(2, stats.cpuPercent))}%`,
                  background:
                    stats.cpuPercent > 80
                      ? "linear-gradient(90deg, #FF9D00, #ef4444)"
                      : "linear-gradient(90deg, #00D9FF, #38bdf8)",
                }}
              />
            </div>
            <p className="text-[11px] text-[#F8FAFC]/45 truncate">
              {stats.cpuModel}
            </p>
          </div>

          {/* RAM Usage */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-xs">
              <span className="text-[#F8FAFC]/80 font-medium">
                Memory (RAM)
              </span>
              <span className="font-mono text-[#FF9D00] font-semibold">
                {stats.ramUsedGb} / {stats.ramTotalGb} GB ({stats.ramPercent}%)
              </span>
            </div>
            <div className="h-2 rounded-full bg-[#080C14] border border-[#FF9D00]/15 overflow-hidden">
              <div
                className="h-full rounded-full transition-all duration-500"
                style={{
                  width: `${Math.min(100, Math.max(2, stats.ramPercent))}%`,
                  background: "linear-gradient(90deg, #FF9D00, #fbbf24)",
                }}
              />
            </div>
            <p className="text-[11px] text-[#F8FAFC]/45">
              OS: {stats.platform}
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
