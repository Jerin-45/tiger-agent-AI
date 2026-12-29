import { NavPage } from "../types/tiger";
import { TigerLogo } from "./TigerLogo";

interface SidebarItem {
  id: NavPage;
  label: string;
  implemented: boolean;
  icon: string;
}

const NAV_ITEMS: SidebarItem[] = [
  { id: "Dashboard", label: "Dashboard", implemented: true, icon: "◈" },
  { id: "AI Chat", label: "AI Chat", implemented: true, icon: "◎" },
  { id: "Email", label: "Email", implemented: true, icon: "✉" },
  {
    id: "Computer Control",
    label: "Computer Control",
    implemented: true,
    icon: "⌘",
  },
  { id: "Freelancing", label: "Freelancing", implemented: true, icon: "◇" },
  { id: "Meta Ads", label: "Meta Ads", implemented: true, icon: "△" },
  { id: "Developer", label: "Developer", implemented: true, icon: "</>" },
  { id: "Memory", label: "Memory", implemented: true, icon: "▣" },
  { id: "Settings", label: "Settings", implemented: true, icon: "⚙" },
];

interface SidebarProps {
  activePage: NavPage;
  onSelectPage: (page: NavPage) => void;
}

export function Sidebar({ activePage, onSelectPage }: SidebarProps) {
  return (
    <aside className="w-64 shrink-0 bg-[#111827]/90 border-r border-[#00D9FF]/20 flex flex-col justify-between backdrop-blur-md">
      <div>
        <div className="px-5 py-5 border-b border-[#00D9FF]/15">
          <TigerLogo />
        </div>

        <nav className="p-3 space-y-1" aria-label="Primary Navigation">
          <div className="px-3 pb-1.5 text-[10px] font-semibold uppercase tracking-[0.2em] text-[#F8FAFC]/40">
            Navigation
          </div>
          {NAV_ITEMS.map((item) => {
            const isActive = activePage === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectPage(item.id)}
                className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl text-sm font-medium transition-all duration-200 cursor-pointer border ${
                  isActive
                    ? "bg-[#00D9FF]/12 text-[#00D9FF] border-[#00D9FF]/45 shadow-[0_0_16px_rgba(0,217,255,0.14)]"
                    : "bg-transparent text-[#F8FAFC]/75 border-transparent hover:bg-[#080C14]/60 hover:text-[#F8FAFC] hover:border-[#00D9FF]/20"
                }`}
              >
                <span className="flex items-center gap-3">
                  <span
                    className={`w-5 text-center text-xs font-mono ${
                      isActive ? "text-[#00D9FF]" : "text-[#FF9D00]/80"
                    }`}
                  >
                    {item.icon}
                  </span>
                  <span>{item.label}</span>
                </span>
                {!item.implemented && (
                  <span className="text-[9px] uppercase tracking-wider px-1.5 py-0.5 rounded bg-[#FF9D00]/10 text-[#FF9D00] border border-[#FF9D00]/30">
                    Soon
                  </span>
                )}
              </button>
            );
          })}
        </nav>
      </div>

      <div className="p-4 border-t border-[#00D9FF]/15">
        <div className="rounded-xl bg-[#080C14]/80 border border-[#00D9FF]/15 p-3 text-xs space-y-1">
          <div className="flex items-center justify-between">
            <span className="text-[#F8FAFC]/60">Core Mode</span>
            <span className="text-[#00D9FF] font-mono">LOCALHOST</span>
          </div>
          <p className="text-[11px] text-[#F8FAFC]/45">
            Modules marked <span className="text-[#FF9D00]">Soon</span> are not
            implemented yet.
          </p>
        </div>
      </div>
    </aside>
  );
}
