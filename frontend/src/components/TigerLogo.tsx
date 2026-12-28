export function TigerLogo({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-3 select-none">
      <div className="relative h-10 w-10 shrink-0 flex items-center justify-center">
        <div className="absolute inset-0 rounded-xl bg-[#00D9FF]/10 border border-[#00D9FF]/40 shadow-[0_0_18px_rgba(0,217,255,0.22)]" />
        <svg
          viewBox="0 0 40 40"
          className="h-7 w-7 relative z-10"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          aria-hidden="true"
        >
          <polygon
            points="20,3 34,11 34,29 20,37 6,29 6,11"
            stroke="#00D9FF"
            strokeWidth="1.6"
            fill="rgba(0,217,255,0.06)"
          />
          <path
            d="M12 15L20 11L28 15L25 26L20 30L15 26L12 15Z"
            stroke="#FF9D00"
            strokeWidth="1.5"
            fill="rgba(255,157,0,0.08)"
          />
          <circle cx="16.5" cy="18.5" r="1.4" fill="#00D9FF" />
          <circle cx="23.5" cy="18.5" r="1.4" fill="#00D9FF" />
          <path
            d="M17.5 23.5L20 25L22.5 23.5"
            stroke="#FF9D00"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </div>
      {!compact && (
        <div className="leading-tight">
          <div className="flex items-center gap-1.5">
            <span className="text-base font-bold tracking-[0.18em] text-[#F8FAFC]">
              TIGER
            </span>
            <span className="text-base font-bold tracking-[0.18em] text-[#00D9FF]">
              AI
            </span>
          </div>
          <p className="text-[10px] uppercase tracking-[0.2em] text-[#FF9D00]/90 font-medium">
            Desktop Core v0.1
          </p>
        </div>
      )}
    </div>
  );
}
