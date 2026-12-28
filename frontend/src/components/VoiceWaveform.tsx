import { VoicePhase } from "../types/tiger";

interface VoiceWaveformProps {
  levels: number[];
  voicePhase: VoicePhase;
  micError: string | null;
}

export function VoiceWaveform({
  levels,
  voicePhase,
  micError,
}: VoiceWaveformProps) {
  const isActive = voicePhase === "listening" || voicePhase === "speaking";

  const statusLabel = micError
    ? micError
    : voicePhase === "listening"
      ? "Listening (Faster Whisper)"
      : voicePhase === "thinking"
        ? "Thinking..."
        : voicePhase === "speaking"
          ? "Speaking (TTS)"
          : voicePhase === "halted"
            ? "Halted"
            : "Mic Standby • Push-to-Talk Ready";

  return (
    <div className="rounded-2xl bg-[#111827]/80 border border-[#00D9FF]/20 px-4 py-3">
      <div className="flex items-center justify-between mb-2">
        <span className="text-[11px] font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
          Voice Waveform
        </span>
        <span className="text-[11px] font-mono text-[#F8FAFC]/65">
          {statusLabel}
        </span>
      </div>

      <div
        className="h-12 flex items-center justify-center gap-1.5 px-2 rounded-xl bg-[#080C14]/80 border border-[#00D9FF]/10"
        aria-label="Voice audio waveform"
      >
        {levels.map((level, index) => {
          const clamped = Math.max(8, Math.min(100, level));
          return (
            <div
              key={index}
              className="w-1.5 rounded-full transition-all duration-100"
              style={{
                height: `${clamped}%`,
                backgroundColor: isActive
                  ? voicePhase === "speaking"
                    ? index % 2 === 0
                      ? "#00D9FF"
                      : "#FF9D00"
                    : index % 3 === 0
                      ? "#FF9D00"
                      : "#00D9FF"
                  : voicePhase === "thinking"
                    ? "rgba(255, 157, 0, 0.4)"
                    : "rgba(0, 217, 255, 0.25)",
                boxShadow: isActive
                  ? "0 0 8px rgba(0, 217, 255, 0.45)"
                  : "none",
              }}
            />
          );
        })}
      </div>
    </div>
  );
}
