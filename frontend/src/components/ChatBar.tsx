import { FormEvent, useState } from "react";
import { VoicePhase } from "../types/tiger";

interface ChatBarProps {
  micEnabled: boolean;
  voicePhase: VoicePhase;
  voiceRepliesEnabled: boolean;
  ttsMuted: boolean;
  ttsVolume: number;
  emergencyStopped: boolean;
  onToggleMic: () => void;
  onStartPushToTalk: () => void;
  onStopPushToTalk: () => void;
  onStopSpeaking: () => void;
  onToggleVoiceReplies: () => void;
  onToggleMute: () => void;
  onChangeVolume: (vol: number) => void;
  onSendMessage: (message: string) => void;
}

export function ChatBar({
  micEnabled,
  voicePhase,
  voiceRepliesEnabled,
  ttsMuted,
  ttsVolume,
  emergencyStopped,
  onToggleMic,
  onStartPushToTalk,
  onStopPushToTalk,
  onStopSpeaking,
  onToggleVoiceReplies,
  onToggleMute,
  onChangeVolume,
  onSendMessage,
}: ChatBarProps) {
  const [input, setInput] = useState("");
  const isListening = voicePhase === "listening";
  const isThinking = voicePhase === "thinking";
  const isSpeaking = voicePhase === "speaking";

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || emergencyStopped || isThinking) {
      return;
    }
    onSendMessage(trimmed);
    setInput("");
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="rounded-2xl bg-[#111827]/90 border border-[#00D9FF]/25 p-2.5 flex flex-wrap items-center gap-2 shadow-[0_0_24px_rgba(0,217,255,0.08)]"
    >
      {/* Microphone On/Off Toggle */}
      <button
        type="button"
        onClick={onToggleMic}
        disabled={emergencyStopped || isThinking}
        title={
          micEnabled
            ? "Microphone ON (click to turn OFF & transcribe)"
            : "Microphone OFF (click to turn ON)"
        }
        aria-label={micEnabled ? "Turn Microphone Off" : "Turn Microphone On"}
        className={`h-10 w-10 shrink-0 rounded-xl flex items-center justify-center border transition-all cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
          micEnabled || isListening
            ? "bg-[#FF9D00]/20 border-[#FF9D00] text-[#FF9D00] shadow-[0_0_16px_rgba(255,157,0,0.35)]"
            : "bg-[#080C14] border-[#00D9FF]/30 text-[#00D9FF] hover:border-[#00D9FF] hover:bg-[#00D9FF]/10"
        }`}
      >
        <svg
          viewBox="0 0 24 24"
          className="h-5 w-5"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <rect x="9" y="2" width="6" height="12" rx="3" />
          <path d="M5 10a7 7 0 0 0 14 0" />
          <line x1="12" y1="17" x2="12" y2="22" />
          <line x1="8" y1="22" x2="16" y2="22" />
        </svg>
      </button>

      {/* Push-to-Talk Button */}
      <button
        type="button"
        onMouseDown={onStartPushToTalk}
        onMouseUp={onStopPushToTalk}
        onMouseLeave={() => {
          if (isListening && !micEnabled) {
            onStopPushToTalk();
          }
        }}
        onTouchStart={onStartPushToTalk}
        onTouchEnd={onStopPushToTalk}
        disabled={emergencyStopped || isThinking}
        className={`px-3 py-2.5 rounded-xl text-xs font-semibold border transition-all select-none cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
          isListening && !micEnabled
            ? "bg-[#FF9D00] text-[#080C14] border-[#FF9D00] shadow-[0_0_16px_rgba(255,157,0,0.45)]"
            : "bg-[#080C14] text-[#00D9FF] border-[#00D9FF]/30 hover:bg-[#00D9FF]/10"
        }`}
      >
        {isListening && !micEnabled ? "Release to Send" : "Hold to Talk"}
      </button>

      {/* Voice Replies Toggle & Volume/Mute */}
      <button
        type="button"
        onClick={onToggleVoiceReplies}
        title={
          voiceRepliesEnabled
            ? "Voice responses ON"
            : "Voice responses OFF (text only)"
        }
        className={`px-2.5 py-2.5 rounded-xl text-[11px] font-mono border transition-all cursor-pointer ${
          voiceRepliesEnabled
            ? "bg-[#00D9FF]/12 text-[#00D9FF] border-[#00D9FF]/35"
            : "bg-[#080C14] text-[#F8FAFC]/50 border-[#00D9FF]/15"
        }`}
      >
        {voiceRepliesEnabled ? "TTS ON" : "TTS OFF"}
      </button>

      <button
        type="button"
        onClick={onToggleMute}
        title={ttsMuted ? "Unmute Voice Output" : "Mute Voice Output"}
        className={`px-2.5 py-2.5 rounded-xl text-[11px] font-mono border transition-all cursor-pointer ${
          ttsMuted
            ? "bg-[#FF9D00]/15 text-[#FF9D00] border-[#FF9D00]/40"
            : "bg-[#080C14] text-[#F8FAFC]/75 border-[#00D9FF]/20 hover:border-[#00D9FF]/45"
        }`}
      >
        {ttsMuted ? "MUTED" : "VOL"}
      </button>

      <input
        type="range"
        min={0}
        max={1}
        step={0.05}
        value={ttsMuted ? 0 : ttsVolume}
        onChange={(e) => onChangeVolume(Number(e.target.value))}
        aria-label="Voice Output Volume"
        title={`Volume: ${Math.round((ttsMuted ? 0 : ttsVolume) * 100)}%`}
        className="w-16 accent-[#00D9FF] cursor-pointer hidden sm:block"
      />

      <input
        type="text"
        value={input}
        onChange={(e) => setInput(e.target.value)}
        disabled={emergencyStopped || isThinking}
        placeholder={
          emergencyStopped
            ? "Emergency Stop active — resume core to send commands"
            : isListening
              ? "Listening... speak in English or தமிழ்"
              : isThinking
                ? "TIGER AI is thinking..."
                : "Ask TIGER AI in English or தமிழ் (or type 'stop speaking')..."
        }
        className="flex-1 min-w-[200px] bg-[#080C14]/80 border border-[#00D9FF]/15 focus:border-[#00D9FF]/60 rounded-xl px-4 py-2.5 text-sm text-[#F8FAFC] placeholder-[#F8FAFC]/40 outline-none transition-colors disabled:opacity-50"
      />

      {isSpeaking && (
        <button
          type="button"
          onClick={onStopSpeaking}
          className="px-4 py-2.5 rounded-xl bg-[#FF9D00] hover:bg-[#ffb033] text-[#080C14] font-semibold text-xs uppercase tracking-wider transition-all cursor-pointer shadow-[0_0_16px_rgba(255,157,0,0.35)]"
        >
          Stop Speaking
        </button>
      )}

      <button
        type="submit"
        disabled={emergencyStopped || isThinking || input.trim().length === 0}
        className="px-5 py-2.5 rounded-xl bg-[#00D9FF] hover:bg-[#33e1ff] text-[#080C14] font-semibold text-sm transition-all cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed shadow-[0_0_16px_rgba(0,217,255,0.28)]"
      >
        {isThinking ? "Thinking..." : "Send"}
      </button>
    </form>
  );
}
