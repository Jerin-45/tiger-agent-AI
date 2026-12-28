import { NavPage } from "../types/tiger";

interface ModulePlaceholderProps {
  page: Exclude<NavPage, "Dashboard" | "Settings">;
  description: string;
  plannedCapabilities: string[];
}

export function ModulePlaceholder({
  page,
  description,
  plannedCapabilities,
}: ModulePlaceholderProps) {
  return (
    <div className="max-w-3xl mx-auto py-6">
      <div className="rounded-2xl bg-[#111827]/90 border border-[#00D9FF]/25 p-6 space-y-5 shadow-[0_0_30px_rgba(0,217,255,0.06)]">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-bold tracking-wide text-[#F8FAFC]">
              {page}
            </h2>
            <p className="text-sm text-[#F8FAFC]/65 mt-1">{description}</p>
          </div>
          <span className="px-3 py-1 rounded-full text-xs font-mono uppercase tracking-wider bg-[#FF9D00]/15 text-[#FF9D00] border border-[#FF9D00]/40">
            Not Implemented
          </span>
        </div>

        <div className="rounded-xl bg-[#080C14]/85 border border-[#00D9FF]/15 p-4 space-y-2.5">
          <div className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
            Planned Module Scope
          </div>
          <ul className="space-y-2 text-sm text-[#F8FAFC]/75">
            {plannedCapabilities.map((item) => (
              <li key={item} className="flex items-center gap-2.5">
                <span className="h-1.5 w-1.5 rounded-full bg-[#FF9D00]" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>

        <p className="text-xs text-[#F8FAFC]/50">
          This module is intentionally stubbed in the current core release. No
          background automation or external API calls are active here.
        </p>
      </div>
    </div>
  );
}
