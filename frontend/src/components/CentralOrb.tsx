import { ConnectionState, VoicePhase } from "../types/tiger";

interface CentralOrbProps {
  connectionState: ConnectionState;
  voicePhase: VoicePhase;
  emergencyStopped: boolean;
}

export function CentralOrb({
  connectionState,
  voicePhase,
  emergencyStopped,
}: CentralOrbProps) {
  const accentColor =
    emergencyStopped || voicePhase === "halted"
      ? "#FF9D00"
      : voicePhase === "listening" || voicePhase === "speaking"
        ? "#00D9FF"
        : voicePhase === "thinking"
          ? "#FF9D00"
          : connectionState === "error"
            ? "#FF9D00"
            : "#00D9FF";

  const statusText = emergencyStopped
    ? "EMERGENCY HALT"
    : voicePhase === "listening"
      ? "LISTENING..."
      : voicePhase === "thinking"
        ? "THINKING..."
        : voicePhase === "speaking"
          ? "SPEAKING..."
          : connectionState === "connected"
            ? "CORE ONLINE"
            : connectionState === "connecting"
              ? "INITIALIZING"
              : "BACKEND OFFLINE";

  return (
    <div className="flex flex-col items-center justify-center py-4 select-none">
      <div className="relative h-56 w-56 flex items-center justify-center">
        {/* Outer ambient halo */}
        <div
          className="absolute inset-2 rounded-full blur-2xl transition-colors duration-500"
          style={{
            background:
              accentColor === "#FF9D00"
                ? "radial-gradient(circle, rgba(255,157,0,0.24) 0%, rgba(8,12,20,0) 70%)"
                : "radial-gradient(circle, rgba(0,217,255,0.24) 0%, rgba(8,12,20,0) 70%)",
          }}
        />

        {/* Outer rotating segmented HUD ring */}
        <svg
          viewBox="0 0 220 220"
          className="absolute inset-0 h-full w-full animate-spin-slow"
          aria-hidden="true"
        >
          <circle
            cx="110"
            cy="110"
            r="102"
            fill="none"
            stroke={accentColor}
            strokeOpacity="0.32"
            strokeWidth="1.5"
            strokeDasharray="18 10 6 10"
          />
          <circle
            cx="110"
            cy="110"
            r="92"
            fill="none"
            stroke="#FF9D00"
            strokeOpacity="0.28"
            strokeWidth="1"
            strokeDasharray="4 14"
          />
        </svg>

        {/* Inner counter-rotating arc ring */}
        <svg
          viewBox="0 0 220 220"
          className="absolute inset-0 h-full w-full animate-spin-reverse-slow"
          aria-hidden="true"
        >
          <circle
            cx="110"
            cy="110"
            r="76"
            fill="none"
            stroke={accentColor}
            strokeOpacity="0.55"
            strokeWidth="2"
            strokeDasharray="44 26 14 26"
          />
        </svg>

        {/* Pulsing central core */}
        <div
          className="relative h-32 w-32 rounded-full flex items-center justify-center border animate-orb-pulse transition-all duration-300"
          style={{
            borderColor: `${accentColor}88`,
            background:
              accentColor === "#FF9D00"
                ? "radial-gradient(circle at 35% 35%, rgba(255,157,0,0.35), rgba(17,24,39,0.95) 72%)"
                : "radial-gradient(circle at 35% 35%, rgba(0,217,255,0.32), rgba(17,24,39,0.95) 72%)",
            boxShadow:
              accentColor === "#FF9D00"
                ? "0 0 36px rgba(255,157,0,0.35), inset 0 0 22px rgba(255,157,0,0.22)"
                : "0 0 36px rgba(0,217,255,0.3), inset 0 0 22px rgba(0,217,255,0.2)",
          }}
        >
          <div className="text-center px-2">
            <div className="text-xs font-bold tracking-[0.22em] text-[#F8FAFC]">
              TIGER
            </div>
            <div
              className="mt-0.5 text-[10px] font-mono tracking-[0.16em]"
              style={{ color: accentColor }}
            >
              {statusText}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
