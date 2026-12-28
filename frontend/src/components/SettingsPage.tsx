import { useEffect, useState } from "react";
import {
  AssistantStatusResponse,
  ChatLanguage,
  ConnectionState,
  HealthResponse,
  VoiceStatusResponse,
} from "../types/tiger";

interface SettingsPageProps {
  connectionState: ConnectionState;
  health: HealthResponse | null;
  assistantStatus: AssistantStatusResponse | null;
  voiceStatus: VoiceStatusResponse | null;
  selectedModel: string;
  selectedLanguage: ChatLanguage;
  voiceRepliesEnabled: boolean;
  errorMessage: string | null;
  onChangeModel: (model: string) => void;
  onChangeLanguage: (language: ChatLanguage) => void;
  onToggleVoiceReplies: () => void;
  onRefreshBackend: () => void;
}

export function SettingsPage({
  connectionState,
  health,
  assistantStatus,
  voiceStatus,
  selectedModel,
  selectedLanguage,
  voiceRepliesEnabled,
  errorMessage,
  onChangeModel,
  onChangeLanguage,
  onToggleVoiceReplies,
  onRefreshBackend,
}: SettingsPageProps) {
  const gemini = assistantStatus?.gemini;
  const supportedModels = gemini?.supported_models ?? [
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
  ];
  const wakeword = voiceStatus?.wakeword;
  const [openAtLogin, setOpenAtLogin] = useState(false);
  const [userDataPath, setUserDataPath] = useState("");

  useEffect(() => {
    if (!window.tigerAPI?.getStartupSettings) return;
    void window.tigerAPI.getStartupSettings().then((s) => {
      setOpenAtLogin(s.openAtLogin);
      setUserDataPath(s.userDataPath);
    });
  }, []);

  const handleToggleStartup = async () => {
    if (!window.tigerAPI?.setStartupEnabled) return;
    const res = await window.tigerAPI.setStartupEnabled(!openAtLogin);
    setOpenAtLogin(res.openAtLogin);
  };

  return (
    <div className="max-w-3xl mx-auto py-4 space-y-5">
      <div className="rounded-2xl bg-[#111827]/90 border border-[#00D9FF]/25 p-6 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-lg font-bold tracking-wide text-[#F8FAFC]">
              Local Backend & Database
            </h2>
            <p className="text-xs text-[#F8FAFC]/60 mt-0.5">
              Verified live connection to FastAPI + SQLite on localhost
            </p>
          </div>
          <button
            type="button"
            onClick={onRefreshBackend}
            className="px-4 py-2 rounded-xl bg-[#00D9FF]/15 hover:bg-[#00D9FF]/25 text-[#00D9FF] border border-[#00D9FF]/40 text-xs font-semibold transition-colors cursor-pointer"
          >
            Test Connection
          </button>
        </div>

        <div className="rounded-xl bg-[#080C14]/85 border border-[#00D9FF]/15 p-4 space-y-2.5 text-sm">
          <div className="flex justify-between">
            <span className="text-[#F8FAFC]/60">Connection State</span>
            <span
              className={`font-mono ${
                connectionState === "connected"
                  ? "text-[#00D9FF]"
                  : connectionState === "connecting"
                    ? "text-[#FF9D00]"
                    : "text-rose-400"
              }`}
            >
              {connectionState.toUpperCase()}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-[#F8FAFC]/60">Endpoint</span>
            <span className="font-mono text-[#F8FAFC]">
              {health ? `http://${health.host}:${health.port}` : "127.0.0.1:8765"}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-[#F8FAFC]/60">SQLite Database</span>
            <span className="font-mono text-[#00D9FF]">
              {health ? health.database : "unknown"}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-[#F8FAFC]/60">Core Version</span>
            <span className="font-mono text-[#F8FAFC]">
              {health ? health.version : "0.1.0"}
            </span>
          </div>
        </div>

        {errorMessage && (
          <div className="rounded-xl border border-rose-500/35 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300">
            {errorMessage}
          </div>
        )}
      </div>

      <div className="rounded-2xl bg-[#111827]/90 border border-[#00D9FF]/25 p-6 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold tracking-wide text-[#F8FAFC]">
              Google Gemini API Configuration
            </h2>
            <p className="text-xs text-[#F8FAFC]/60 mt-0.5">
              Official <span className="font-mono">google-genai</span> SDK
              running strictly in the Python backend
            </p>
          </div>
          <span
            className={`px-3 py-1 rounded-full text-xs font-mono uppercase tracking-wider border ${
              gemini?.configured
                ? "bg-[#00D9FF]/15 text-[#00D9FF] border-[#00D9FF]/40"
                : "bg-[#FF9D00]/15 text-[#FF9D00] border-[#FF9D00]/40"
            }`}
          >
            {gemini?.configured ? "API Key Ready" : "Missing API Key"}
          </span>
        </div>

        <div className="rounded-xl bg-[#080C14]/85 border border-[#00D9FF]/15 p-4 space-y-3 text-sm">
          <div className="flex items-center justify-between gap-4">
            <label
              htmlFor="settings-model"
              className="text-[#F8FAFC]/70 text-xs font-medium"
            >
              Gemini Model
            </label>
            <select
              id="settings-model"
              value={selectedModel}
              onChange={(e) => onChangeModel(e.target.value)}
              className="bg-[#111827] border border-[#00D9FF]/30 rounded-lg px-3 py-1.5 text-xs font-mono text-[#F8FAFC] outline-none focus:border-[#00D9FF]"
            >
              {supportedModels.map((modelName) => (
                <option key={modelName} value={modelName}>
                  {modelName}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center justify-between gap-4">
            <label
              htmlFor="settings-language"
              className="text-[#F8FAFC]/70 text-xs font-medium"
            >
              Assistant & Voice Language
            </label>
            <select
              id="settings-language"
              value={selectedLanguage}
              onChange={(e) =>
                onChangeLanguage(e.target.value as ChatLanguage)
              }
              className="bg-[#111827] border border-[#00D9FF]/30 rounded-lg px-3 py-1.5 text-xs font-mono text-[#F8FAFC] outline-none focus:border-[#00D9FF]"
            >
              <option value="auto">Auto (English / தமிழ்)</option>
              <option value="en">English</option>
              <option value="ta">தமிழ் (Tamil)</option>
            </select>
          </div>
        </div>
      </div>

      {/* Windows Desktop & Startup Settings */}
      <div className="rounded-2xl bg-[#111827]/90 border border-[#00D9FF]/25 p-6 space-y-3">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold tracking-wide text-[#F8FAFC]">
              Windows Desktop &amp; Data Isolation
            </h2>
            <p className="text-xs text-[#F8FAFC]/60 mt-0.5">
              System tray, auto-start on Windows login, and external AppData storage
            </p>
          </div>
          {window.tigerAPI?.setStartupEnabled && (
            <button
              type="button"
              onClick={() => void handleToggleStartup()}
              className={`px-3 py-1.5 rounded-lg text-xs font-mono border cursor-pointer ${
                openAtLogin
                  ? "bg-[#00D9FF]/15 text-[#00D9FF] border-[#00D9FF]/40"
                  : "bg-[#080C14] text-[#F8FAFC]/60 border-[#00D9FF]/20"
              }`}
            >
              Start with Windows: {openAtLogin ? "ON" : "OFF"}
            </button>
          )}
        </div>
        {userDataPath && (
          <div className="rounded-xl bg-[#080C14]/85 border border-[#00D9FF]/15 p-3 text-xs font-mono text-[#F8FAFC]/75">
            Local Secrets (.env) &amp; SQLite Data: {userDataPath}
          </div>
        )}
      </div>

      {/* Voice Recognition, TTS & Optional Wake-Word */}
      <div className="rounded-2xl bg-[#111827]/90 border border-[#00D9FF]/25 p-6 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold tracking-wide text-[#F8FAFC]">
              Voice Interaction & Wake-Word
            </h2>
            <p className="text-xs text-[#F8FAFC]/60 mt-0.5">
              Faster Whisper STT, natural neural TTS, and optional OpenWakeWord
            </p>
          </div>
          <button
            type="button"
            onClick={onToggleVoiceReplies}
            className={`px-3 py-1.5 rounded-lg text-xs font-mono border cursor-pointer ${
              voiceRepliesEnabled
                ? "bg-[#00D9FF]/15 text-[#00D9FF] border-[#00D9FF]/40"
                : "bg-[#080C14] text-[#F8FAFC]/60 border-[#00D9FF]/20"
            }`}
          >
            Voice Replies: {voiceRepliesEnabled ? "ON" : "OFF"}
          </button>
        </div>

        <div className="rounded-xl bg-[#080C14]/85 border border-[#00D9FF]/15 p-4 space-y-2.5 text-xs">
          <div className="flex justify-between">
            <span className="text-[#F8FAFC]/60">Speech Recognition (STT)</span>
            <span className="font-mono text-[#00D9FF]">
              {voiceStatus
                ? `${voiceStatus.stt.engine} (${voiceStatus.stt.model})`
                : "faster-whisper"}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-[#F8FAFC]/60">Text-to-Speech (TTS)</span>
            <span className="font-mono text-[#00D9FF]">
              {voiceStatus
                ? `${voiceStatus.tts.engine} (${voiceStatus.tts.voice_en} / ${voiceStatus.tts.voice_ta})`
                : "edge-tts"}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-[#F8FAFC]/60">
              Wake-Word (&ldquo;Hey TIGER&rdquo;)
            </span>
            <span
              className={`font-mono ${
                wakeword?.available ? "text-[#00D9FF]" : "text-[#FF9D00]"
              }`}
            >
              {wakeword?.available
                ? "ACTIVE"
                : "UNAVAILABLE (Push-to-Talk Active)"}
            </span>
          </div>
        </div>

        {wakeword && !wakeword.available && (
          <div className="rounded-xl border border-[#FF9D00]/35 bg-[#FF9D00]/10 p-4 space-y-2 text-xs">
            <div className="font-semibold text-[#FF9D00]">
              Custom &ldquo;Hey TIGER&rdquo; Wake-Word Model Unavailable
            </div>
            <p className="text-[#F8FAFC]/80">{wakeword.reason}</p>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[#00D9FF] pt-1">
              Required Training Steps:
            </div>
            <ol className="list-decimal list-inside space-y-1 text-[#F8FAFC]/75">
              {wakeword.training_steps.map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ol>
          </div>
        )}
      </div>
    </div>
  );
}
