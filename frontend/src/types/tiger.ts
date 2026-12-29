export type NavPage =
  | "Dashboard"
  | "AI Chat"
  | "Email"
  | "Computer Control"
  | "Freelancing"
  | "Meta Ads"
  | "Developer"
  | "Memory"
  | "Settings";

export type ChatLanguage = "auto" | "en" | "ta";

export type VoicePhase =
  | "idle"
  | "listening"
  | "thinking"
  | "speaking"
  | "halted";

export interface GeminiStatus {
  configured: boolean;
  status: "ready" | "missing_api_key";
  default_model: string;
  supported_models: string[];
  languages: ChatLanguage[];
  sdk: string;
}

export interface VoiceStatusResponse {
  stt: {
    engine: string;
    model: string;
    languages: ChatLanguage[];
    ready: boolean;
  };
  tts: {
    engine: string;
    voice_en: string;
    voice_ta: string;
    ready: boolean;
  };
  wakeword: {
    available: boolean;
    wakeword: string;
    openwakeword_installed: boolean;
    model_exists: boolean;
    model_path: string;
    fallback_mode: string;
    reason: string;
    training_steps: string[];
  };
}

export interface HealthResponse {
  status: string;
  app: string;
  version: string;
  database: string;
  gemini_configured?: boolean;
  gemini_model?: string;
  host: string;
  port: number;
}

export interface AssistantStatusResponse {
  name: string;
  version: string;
  state: string;
  database: string;
  gemini: GeminiStatus;
}

export type ConnectionState = "connecting" | "connected" | "error";

export interface ActivityEvent {
  id: string;
  timestamp: string;
  source: string;
  message: string;
  level: "info" | "warn" | "error";
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "error";
  content: string;
  timestamp: string;
  model?: string | null;
  language?: string;
}
