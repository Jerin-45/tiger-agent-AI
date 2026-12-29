import { useCallback, useEffect, useRef, useState } from "react";
import { AgentActivityPanel } from "./components/AgentActivityPanel";
import { CentralOrb } from "./components/CentralOrb";
import { ChatBar } from "./components/ChatBar";
import { ComputerControlPage } from "./components/ComputerControlPage";
import { DeveloperPage } from "./components/DeveloperPage";
import { EmailPage } from "./components/EmailPage";
import { FreelancingPage } from "./components/FreelancingPage";
import { MemoryPage } from "./components/MemoryPage";
import { MetaAdsPage } from "./components/MetaAdsPage";
import { OrchestratorPanel } from "./components/OrchestratorPanel";
import { SettingsPage } from "./components/SettingsPage";
import { Sidebar } from "./components/Sidebar";
import { SystemMonitor } from "./components/SystemMonitor";
import { VoiceWaveform } from "./components/VoiceWaveform";
import {
  ActivityEvent,
  AssistantStatusResponse,
  ChatLanguage,
  ChatMessage,
  ConnectionState,
  HealthResponse,
  NavPage,
  VoicePhase,
  VoiceStatusResponse,
} from "./types/tiger";
import { SystemStats } from "./vite-env";

const IDLE_WAVEFORM = [
  16, 22, 18, 26, 20, 32, 24, 38, 28, 44, 30, 48, 30, 44, 28, 38, 24, 32, 20,
  26, 18, 22, 16,
];

const STOP_SPEAKING_COMMANDS = new Set([
  "stop speaking",
  "stop talking",
  "stop",
  "be quiet",
  "silence",
  "நிறுத்து",
  "போதும்",
]);

function nowTimeLabel(): string {
  return new Date().toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

async function getLocalApiConfig() {
  if (window.tigerAPI) {
    return window.tigerAPI.getApiConfig();
  }
  return {
    baseUrl: "http://127.0.0.1:8765",
    apiToken: "",
  };
}

export default function App() {
  const [activePage, setActivePage] = useState<NavPage>("Dashboard");
  const [connectionState, setConnectionState] =
    useState<ConnectionState>("connecting");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [assistantStatus, setAssistantStatus] =
    useState<AssistantStatusResponse | null>(null);
  const [voiceStatus, setVoiceStatus] = useState<VoiceStatusResponse | null>(
    null
  );
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [selectedModel, setSelectedModel] = useState<string>(
    "gemini-3.5-flash-lite"
  );
  const [selectedLanguage, setSelectedLanguage] =
    useState<ChatLanguage>("auto");
  const [voiceRepliesEnabled, setVoiceRepliesEnabled] = useState<boolean>(true);
  const [startupGreetingEnabled, setStartupGreetingEnabled] = useState<boolean>(
    () => localStorage.getItem("tiger_startup_greeting") !== "false"
  );
  const [ttsMuted, setTtsMuted] = useState<boolean>(
    () => localStorage.getItem("tiger_tts_muted") === "true"
  );
  const [ttsVolume, setTtsVolume] = useState<number>(() => {
    const saved = Number(localStorage.getItem("tiger_tts_volume"));
    return Number.isFinite(saved) && saved >= 0 && saved <= 1 ? saved : 1.0;
  });
  const [ttsError, setTtsError] = useState<string | null>(null);

  const [systemStats, setSystemStats] = useState<SystemStats | null>(null);
  const [emergencyStopped, setEmergencyStopped] = useState(false);

  const [micEnabled, setMicEnabled] = useState(false);
  const [voicePhase, setVoicePhase] = useState<VoicePhase>("idle");
  const [micError, setMicError] = useState<string | null>(null);
  const [waveformLevels, setWaveformLevels] = useState<number[]>(IDLE_WAVEFORM);

  const [events, setEvents] = useState<ActivityEvent[]>([]);
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);

  const audioCtxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const recordedChunksRef = useRef<Blob[]>([]);
  const rafRef = useRef<number | null>(null);
  const speakingTimerRef = useRef<number | null>(null);
  const ttsAudioCtxRef = useRef<AudioContext | null>(null);
  const ttsRafRef = useRef<number | null>(null);
  const ttsAudioRef = useRef<HTMLAudioElement | null>(null);
  const ttsUrlRef = useRef<string | null>(null);
  const speechQueueRef = useRef<Array<{ text: string; language: ChatLanguage }>>([]);
  const isProcessingQueueRef = useRef<boolean>(false);
  const greetingPlayedRef = useRef<boolean>(false);
  const chatAbortRef = useRef<AbortController | null>(null);
  const handleSendMessageRef = useRef<
    ((text: string, speakReply?: boolean) => Promise<void>) | null
  >(null);
  const chatEndRef = useRef<HTMLDivElement | null>(null);

  const pushEvent = useCallback(
    (source: string, message: string, level: ActivityEvent["level"] = "info") => {
      setEvents((prev) => [
        {
          id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          timestamp: nowTimeLabel(),
          source,
          message,
          level,
        },
        ...prev.slice(0, 29),
      ]);
    },
    []
  );

  const stopCurrentAudio = useCallback(() => {
    if (ttsRafRef.current !== null) {
      cancelAnimationFrame(ttsRafRef.current);
      ttsRafRef.current = null;
    }
    if (speakingTimerRef.current !== null) {
      window.clearInterval(speakingTimerRef.current);
      speakingTimerRef.current = null;
    }
    if (ttsAudioRef.current) {
      ttsAudioRef.current.onended = null;
      ttsAudioRef.current.onerror = null;
      ttsAudioRef.current.pause();
      ttsAudioRef.current.src = "";
      ttsAudioRef.current = null;
    }
    if (ttsAudioCtxRef.current) {
      void ttsAudioCtxRef.current.close();
      ttsAudioCtxRef.current = null;
    }
    if (ttsUrlRef.current) {
      URL.revokeObjectURL(ttsUrlRef.current);
      ttsUrlRef.current = null;
    }
    setWaveformLevels(IDLE_WAVEFORM);
  }, []);

  const stopSpeaking = useCallback(
    (logEvent = true) => {
      speechQueueRef.current = [];
      isProcessingQueueRef.current = false;
      stopCurrentAudio();
      setVoicePhase((prev) => (prev === "speaking" ? "idle" : prev));
      if (logEvent) {
        pushEvent("VOICE", "Speech playback stopped", "info");
      }
    },
    [pushEvent, stopCurrentAudio]
  );

  const cleanupMicStream = useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) {
        track.stop();
      }
      streamRef.current = null;
    }
    if (audioCtxRef.current) {
      void audioCtxRef.current.close();
      audioCtxRef.current = null;
    }
    setMicEnabled(false);
    setWaveformLevels(IDLE_WAVEFORM);
  }, []);

  useEffect(() => {
    if (ttsAudioRef.current) {
      ttsAudioRef.current.volume = ttsMuted ? 0 : ttsVolume;
    }
  }, [ttsMuted, ttsVolume]);

  const playSingleSpeechItem = useCallback(
    async (text: string, language: ChatLanguage): Promise<void> => {
      const cleaned = text.trim();
      if (!cleaned || emergencyStopped) {
        return;
      }

      stopCurrentAudio();
      setTtsError(null);
      setVoicePhase("speaking");

      const config = await getLocalApiConfig();
      const response = await fetch(`${config.baseUrl}/api/voice/speak`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Token": config.apiToken,
        },
        body: JSON.stringify({ text: cleaned, language }),
      });

      if (!response.ok) {
        let detail = `TTS returned HTTP ${response.status}`;
        try {
          const errJson = (await response.json()) as { detail?: string };
          if (errJson.detail) detail = errJson.detail;
        } catch {
          // Keep status fallback
        }
        throw new Error(detail);
      }

      const engineUsed = response.headers.get("X-TTS-Engine") || "edge-tts";
      const contentType = response.headers.get("Content-Type") || "audio/mpeg";
      const rawBuf = await response.arrayBuffer();
      const audioBlob = new Blob([rawBuf], { type: contentType });
      const audioUrl = URL.createObjectURL(audioBlob);
      ttsUrlRef.current = audioUrl;

      const audio = new Audio(audioUrl);
      audio.volume = ttsMuted ? 0 : ttsVolume;
      ttsAudioRef.current = audio;

      // Sync waveform & orb with real audio playback via Web Audio AnalyserNode
      try {
        const audioCtx = new AudioContext();
        const source = audioCtx.createMediaElementSource(audio);
        const analyser = audioCtx.createAnalyser();
        analyser.fftSize = 64;
        source.connect(analyser);
        analyser.connect(audioCtx.destination);
        ttsAudioCtxRef.current = audioCtx;
        const bins = new Uint8Array(analyser.frequencyBinCount);
        const tick = () => {
          if (!ttsAudioRef.current || ttsAudioRef.current.paused) return;
          analyser.getByteFrequencyData(bins);
          setWaveformLevels(
            IDLE_WAVEFORM.map((_, idx) =>
              Math.max(10, Math.round(((bins[idx % bins.length] ?? 0) / 255) * 100))
            )
          );
          ttsRafRef.current = requestAnimationFrame(tick);
        };
        audio.onplay = () => {
          if (audioCtx.state === "suspended") {
            void audioCtx.resume();
          }
          tick();
        };
      } catch {
        speakingTimerRef.current = window.setInterval(() => {
          setWaveformLevels(
            IDLE_WAVEFORM.map((base, idx) =>
              Math.min(95, Math.max(18, base + ((idx * 17 + Date.now()) % 45)))
            )
          );
        }, 120);
      }

      await new Promise<void>((resolve, reject) => {
        audio.onended = () => {
          stopCurrentAudio();
          resolve();
        };
        audio.onerror = () => {
          stopCurrentAudio();
          reject(new Error("Audio element failed to decode or play media."));
        };
        audio
          .play()
          .then(() => {
            pushEvent("TTS", `Speaking via ${engineUsed}`, "info");
          })
          .catch((playErr) => {
            stopCurrentAudio();
            reject(
              playErr instanceof Error
                ? playErr
                : new Error("Audio playback was blocked.")
            );
          });
      });
    },
    [emergencyStopped, pushEvent, stopCurrentAudio, ttsMuted, ttsVolume]
  );

  const speakResponse = useCallback(
    async (text: string, language: ChatLanguage) => {
      const cleaned = text.trim();
      if (!cleaned || emergencyStopped) {
        return;
      }
      speechQueueRef.current.push({ text: cleaned, language });
      if (isProcessingQueueRef.current) {
        return;
      }

      isProcessingQueueRef.current = true;
      try {
        while (speechQueueRef.current.length > 0 && !emergencyStopped) {
          const next = speechQueueRef.current.shift();
          if (!next) break;
          try {
            await playSingleSpeechItem(next.text, next.language);
          } catch (err) {
            const msg =
              err instanceof Error ? err.message : "Voice playback failed";
            setTtsError(msg);
            pushEvent("TTS", msg, "error");
          }
        }
      } finally {
        isProcessingQueueRef.current = false;
        setVoicePhase((prev) => (prev === "speaking" ? "idle" : prev));
      }
    },
    [emergencyStopped, playSingleSpeechItem, pushEvent]
  );

  const loadHistory = useCallback(async () => {
    try {
      const config = await getLocalApiConfig();
      const response = await fetch(
        `${config.baseUrl}/api/assistant/history?session_id=default&limit=50`,
        {
          headers: { "X-API-Token": config.apiToken },
        }
      );
      if (!response.ok) {
        return;
      }
      const data = (await response.json()) as {
        messages: Array<{
          id: number;
          role: "user" | "assistant";
          content: string;
          model?: string | null;
          language?: string;
          created_at: string;
        }>;
      };
      setChatMessages(
        data.messages.map((m) => ({
          id: String(m.id),
          role: m.role,
          content: m.content,
          model: m.model,
          language: m.language,
          timestamp: m.created_at,
        }))
      );
    } catch {
      // Handled by backend health check
    }
  }, []);

  const checkBackend = useCallback(async () => {
    setConnectionState("connecting");
    setErrorMessage(null);

    try {
      const config = await getLocalApiConfig();
      const headers = { "X-API-Token": config.apiToken };
      const [healthRes, statusRes, voiceRes] = await Promise.all([
        fetch(`${config.baseUrl}/api/health`, { headers }),
        fetch(`${config.baseUrl}/api/assistant/status`, { headers }),
        fetch(`${config.baseUrl}/api/voice/status`, { headers }),
      ]);

      if (!healthRes.ok) {
        throw new Error(`Health API returned HTTP ${healthRes.status}`);
      }
      if (!statusRes.ok) {
        throw new Error(`Status API returned HTTP ${statusRes.status}`);
      }

      const healthData = (await healthRes.json()) as HealthResponse;
      const statusData = (await statusRes.json()) as AssistantStatusResponse;
      const voiceData = voiceRes.ok
        ? ((await voiceRes.json()) as VoiceStatusResponse)
        : null;

      setHealth(healthData);
      setAssistantStatus(statusData);
      setVoiceStatus(voiceData);
      if (statusData.gemini?.default_model) {
        setSelectedModel(statusData.gemini.default_model);
      }
      setConnectionState("connected");
      pushEvent(
        "BACKEND",
        `Connected (${healthData.host}:${healthData.port}) • Gemini: ${
          statusData.gemini?.configured ? "ready" : "missing API key"
        } • STT: ${voiceData?.stt.engine ?? "faster-whisper"}`,
        statusData.gemini?.configured ? "info" : "warn"
      );
      void loadHistory();
      if (
        !greetingPlayedRef.current &&
        startupGreetingEnabled &&
        voiceRepliesEnabled
      ) {
        greetingPlayedRef.current = true;
        void speakResponse(
          "Hello Jerin. TIGER is online. All systems are ready. How can I assist you today?",
          "en"
        );
      }
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Failed to reach local backend";
      setErrorMessage(message);
      setConnectionState("error");
      pushEvent("BACKEND", message, "error");
    }
  }, [loadHistory, pushEvent]);

  useEffect(() => {
    void checkBackend();
  }, [checkBackend]);

  useEffect(() => {
    if (!window.tigerAPI?.getSystemStats) {
      return;
    }

    let cancelled = false;
    const pollStats = async () => {
      try {
        const stats = await window.tigerAPI!.getSystemStats();
        if (!cancelled) {
          setSystemStats(stats);
        }
      } catch {
        // Ignore transient IPC read errors
      }
    };

    void pollStats();
    const intervalId = window.setInterval(() => {
      void pollStats();
    }, 1500);

    return () => {
      cancelled = true;
      window.clearInterval(intervalId);
    };
  }, []);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chatMessages, activePage]);

  useEffect(() => {
    return () => {
      cleanupMicStream();
      stopSpeaking(false);
      chatAbortRef.current?.abort();
    };
  }, [cleanupMicStream, stopSpeaking]);

  const transcribeRecordedAudio = useCallback(
    async (audioBlob: Blob) => {
      if (audioBlob.size === 0) {
        setVoicePhase("idle");
        return;
      }

      setVoicePhase("thinking");
      pushEvent("STT", "Transcribing speech with Faster Whisper...", "info");

      try {
        const config = await getLocalApiConfig();
        const formData = new FormData();
        formData.append("file", audioBlob, "recording.webm");
        formData.append("language", selectedLanguage);

        const response = await fetch(`${config.baseUrl}/api/voice/transcribe`, {
          method: "POST",
          headers: { "X-API-Token": config.apiToken },
          body: formData,
        });

        if (!response.ok) {
          let detail = `STT returned HTTP ${response.status}`;
          try {
            const errData = (await response.json()) as { detail?: string };
            if (errData.detail) {
              detail = errData.detail;
            }
          } catch {
            // Keep HTTP status fallback
          }
          throw new Error(detail);
        }

        const result = (await response.json()) as {
          text: string;
          language: string;
        };
        const transcript = result.text.trim();
        if (!transcript) {
          pushEvent("STT", "No speech detected in recording", "warn");
          setVoicePhase("idle");
          return;
        }

        pushEvent(
          "STT",
          `Recognized (${result.language}): "${transcript}"`,
          "info"
        );

        if (STOP_SPEAKING_COMMANDS.has(transcript.toLowerCase())) {
          stopSpeaking(true);
          setVoicePhase("idle");
          return;
        }

        if (handleSendMessageRef.current) {
          await handleSendMessageRef.current(transcript, true);
        } else {
          setVoicePhase("idle");
        }
      } catch (err) {
        const msg =
          err instanceof Error ? err.message : "Speech recognition failed";
        pushEvent("STT", msg, "error");
        setVoicePhase("idle");
      }
    },
    [pushEvent, selectedLanguage, stopSpeaking]
  );

  const startRecording = useCallback(
    async (continuousMode: boolean) => {
      if (emergencyStopped || voicePhase === "thinking") {
        return;
      }

      stopSpeaking(false);
      setMicError(null);

      if (!navigator.mediaDevices?.getUserMedia) {
        const msg = "Microphone API unavailable";
        setMicError(msg);
        pushEvent("AUDIO", msg, "warn");
        return;
      }

      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const audioCtx = new AudioContext();
        const source = audioCtx.createMediaStreamSource(stream);
        const analyser = audioCtx.createAnalyser();
        analyser.fftSize = 64;
        source.connect(analyser);

        const recorder = new MediaRecorder(stream);
        recordedChunksRef.current = [];
        recorder.ondataavailable = (ev) => {
          if (ev.data.size > 0) {
            recordedChunksRef.current.push(ev.data);
          }
        };
        recorder.onstop = () => {
          const chunks = recordedChunksRef.current;
          recordedChunksRef.current = [];
          const blob = new Blob(chunks, {
            type: recorder.mimeType || "audio/webm",
          });
          cleanupMicStream();
          void transcribeRecordedAudio(blob);
        };

        streamRef.current = stream;
        audioCtxRef.current = audioCtx;
        mediaRecorderRef.current = recorder;
        recorder.start();

        setMicEnabled(continuousMode);
        setVoicePhase("listening");
        pushEvent(
          "AUDIO",
          continuousMode
            ? "Microphone ON — speak now, click mic again to send"
            : "Push-to-Talk active — release to send",
          "info"
        );

        const dataArray = new Uint8Array(analyser.frequencyBinCount);
        const updateLevels = () => {
          analyser.getByteFrequencyData(dataArray);
          const bars = IDLE_WAVEFORM.map((_, idx) => {
            const bin = dataArray[idx % dataArray.length] ?? 0;
            return Math.max(10, Math.round((bin / 255) * 100));
          });
          setWaveformLevels(bars);
          rafRef.current = requestAnimationFrame(updateLevels);
        };
        updateLevels();
      } catch (err) {
        const msg =
          err instanceof Error ? err.message : "Microphone permission denied";
        setMicError("Mic unavailable");
        pushEvent("AUDIO", `Microphone error: ${msg}`, "warn");
        cleanupMicStream();
        setVoicePhase("idle");
      }
    },
    [
      cleanupMicStream,
      emergencyStopped,
      pushEvent,
      stopSpeaking,
      transcribeRecordedAudio,
      voicePhase,
    ]
  );

  const stopRecording = useCallback(() => {
    const recorder = mediaRecorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      recorder.stop();
      mediaRecorderRef.current = null;
    } else {
      cleanupMicStream();
      setVoicePhase("idle");
    }
  }, [cleanupMicStream]);

  const handleToggleMic = () => {
    if (voicePhase === "listening") {
      stopRecording();
    } else {
      void startRecording(true);
    }
  };

  const handleStartPushToTalk = () => {
    if (voicePhase !== "listening") {
      void startRecording(false);
    }
  };

  const handleStopPushToTalk = () => {
    if (voicePhase === "listening" && !micEnabled) {
      stopRecording();
    }
  };

  const handleEmergencyStop = () => {
    const nextHalted = !emergencyStopped;
    if (nextHalted) {
      if (
        mediaRecorderRef.current &&
        mediaRecorderRef.current.state !== "inactive"
      ) {
        mediaRecorderRef.current.onstop = null;
        mediaRecorderRef.current.stop();
        mediaRecorderRef.current = null;
      }
      cleanupMicStream();
      stopSpeaking(false);
      if (chatAbortRef.current) {
        chatAbortRef.current.abort();
        chatAbortRef.current = null;
      }
      setEmergencyStopped(true);
      setVoicePhase("halted");
      pushEvent(
        "SAFETY",
        "Emergency Stop activated — microphone, speech, and computer control halted",
        "warn"
      );
    } else {
      setEmergencyStopped(false);
      setVoicePhase("idle");
      pushEvent("SAFETY", "Emergency Stop cleared — core ready", "info");
    }

    void (async () => {
      try {
        const cfg = await getLocalApiConfig();
        await fetch(`${cfg.baseUrl}/api/control/emergency-stop`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-API-Token": cfg.apiToken,
          },
          body: JSON.stringify({ halted: nextHalted }),
        });
      } catch {
        // Ignore if backend is offline
      }
    })();
  };

  const handleClearHistory = async () => {
    try {
      const config = await getLocalApiConfig();
      const response = await fetch(
        `${config.baseUrl}/api/assistant/history?session_id=default`,
        {
          method: "DELETE",
          headers: { "X-API-Token": config.apiToken },
        }
      );
      if (response.ok) {
        setChatMessages([]);
        pushEvent("CHAT", "Cleared conversation history from SQLite", "info");
      }
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Failed to clear chat history";
      pushEvent("CHAT", msg, "error");
    }
  };

  const handleSendMessage = async (text: string, speakReply = false) => {
    if (emergencyStopped || voicePhase === "thinking") {
      return;
    }

    if (STOP_SPEAKING_COMMANDS.has(text.trim().toLowerCase())) {
      stopSpeaking(true);
      return;
    }

    setActivePage("AI Chat");
    const timestamp = nowTimeLabel();
    const userMsgId = `u-${Date.now()}`;
    const assistantMsgId = `a-${Date.now() + 1}`;

    setChatMessages((prev) => [
      ...prev,
      {
        id: userMsgId,
        role: "user",
        content: text,
        timestamp,
        language: selectedLanguage,
      },
      {
        id: assistantMsgId,
        role: "assistant",
        content: "",
        timestamp,
        model: selectedModel,
        language: selectedLanguage,
      },
    ]);

    setVoicePhase("thinking");

    // Intent detection -> Tool selection -> Permission -> Execution -> Verification
    try {
      const config = await getLocalApiConfig();
      const cmdRes = await fetch(`${config.baseUrl}/api/control/command`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Token": config.apiToken,
        },
        body: JSON.stringify({ prompt: text }),
      });

      if (cmdRes.ok) {
        const cmdData = (await cmdRes.json()) as {
          handled_as_action: boolean;
          status: string;
          verified?: boolean;
          message?: string;
        };

        if (cmdData.handled_as_action) {
          const replyText = cmdData.message || "Computer control action processed.";
          const isErr = cmdData.status === "error" || cmdData.status === "permission_denied";
          setChatMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsgId
                ? { ...m, role: isErr ? "error" : "assistant", content: replyText }
                : m
            )
          );
          pushEvent("CONTROL", replyText, isErr ? "error" : "info");
          if (speakReply || voiceRepliesEnabled) {
            await speakResponse(replyText, selectedLanguage);
          } else {
            setVoicePhase("idle");
          }
          return;
        }
      }
    } catch {
      // Fall through to Gemini chat if control router is unreachable
    }

    pushEvent("GEMINI", `Streaming reply (${selectedModel})...`, "info");

    const controller = new AbortController();
    chatAbortRef.current = controller;
    let accumulatedReply = "";

    try {
      const config = await getLocalApiConfig();
      const response = await fetch(
        `${config.baseUrl}/api/assistant/chat/stream`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-API-Token": config.apiToken,
          },
          body: JSON.stringify({
            message: text,
            session_id: "default",
            model: selectedModel,
            language: selectedLanguage,
          }),
          signal: controller.signal,
        }
      );

      if (!response.ok) {
        let detail = `HTTP ${response.status}`;
        try {
          const errJson = (await response.json()) as { detail?: string };
          if (errJson.detail) {
            detail = errJson.detail;
          }
        } catch {
          // Keep HTTP status fallback
        }
        throw new Error(detail);
      }

      const reader = response.body?.getReader();
      if (!reader) {
        throw new Error("Streaming response body is unavailable");
      }

      const decoder = new TextDecoder("utf-8");
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) {
          break;
        }
        buffer += decoder.decode(value, { stream: true });
        const sseEvents = buffer.split("\n\n");
        buffer = sseEvents.pop() ?? "";

        for (const rawEvent of sseEvents) {
          const line = rawEvent
            .split("\n")
            .find((l) => l.startsWith("data: "));
          if (!line) {
            continue;
          }
          const payload = JSON.parse(line.slice(6)) as {
            type: "chunk" | "done" | "error";
            text?: string;
            detail?: string;
          };

          if (payload.type === "chunk" && payload.text) {
            accumulatedReply += payload.text;
            setChatMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? { ...m, content: m.content + payload.text }
                  : m
              )
            );
          } else if (payload.type === "error") {
            throw new Error(payload.detail || "Gemini streaming error");
          }
        }
      }

      pushEvent("GEMINI", "Response stream completed", "info");
      if ((speakReply || voiceRepliesEnabled) && accumulatedReply.trim()) {
        await speakResponse(accumulatedReply, selectedLanguage);
      } else {
        setVoicePhase("idle");
      }
    } catch (err) {
      const isAbort = err instanceof Error && err.name === "AbortError";
      const message = isAbort
        ? "Stream aborted by Emergency Stop."
        : err instanceof Error
          ? err.message
          : "Failed to communicate with Gemini backend";

      setChatMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsgId
            ? {
                ...m,
                role: "error",
                content: m.content
                  ? `${m.content}\n\n[Error: ${message}]`
                  : message,
              }
            : m
        )
      );
      pushEvent("GEMINI", message, isAbort ? "warn" : "error");
      setVoicePhase(emergencyStopped ? "halted" : "idle");
    } finally {
      chatAbortRef.current = null;
    }
  };

  handleSendMessageRef.current = handleSendMessage;

  const geminiConfigured = Boolean(assistantStatus?.gemini?.configured);
  const supportedModels = assistantStatus?.gemini?.supported_models ?? [
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
  ];

  return (
    <div className="h-screen w-screen overflow-hidden bg-[#080C14] text-[#F8FAFC] flex">
      <Sidebar activePage={activePage} onSelectPage={setActivePage} />

      <div className="flex-1 flex flex-col min-w-0">
        {/* Top HUD Header */}
        <header className="h-16 shrink-0 border-b border-[#00D9FF]/20 bg-[#111827]/70 backdrop-blur-md px-6 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <span className="h-2 w-2 rounded-full bg-[#00D9FF] shadow-[0_0_10px_#00D9FF]" />
            <h1 className="text-sm font-semibold uppercase tracking-[0.2em] text-[#F8FAFC] truncate">
              {activePage}
            </h1>
          </div>

          <div className="flex items-center gap-3">
            {/* Voice Phase Indicator */}
            <div className="px-3 py-1.5 rounded-full text-xs font-mono border border-[#00D9FF]/25 bg-[#080C14]/80 text-[#00D9FF] hidden md:flex items-center gap-2">
              <span className="uppercase">{voicePhase}</span>
            </div>

            {/* Gemini Status Pill */}
            <div
              className={`px-3 py-1.5 rounded-full text-xs font-mono border hidden sm:flex items-center gap-2 ${
                geminiConfigured
                  ? "bg-[#00D9FF]/10 text-[#00D9FF] border-[#00D9FF]/35"
                  : "bg-[#FF9D00]/10 text-[#FF9D00] border-[#FF9D00]/35"
              }`}
            >
              <span>
                {geminiConfigured ? `Gemini: ${selectedModel}` : "Gemini: No Key"}
              </span>
            </div>

            {/* Backend Connection Pill */}
            <div
              className={`px-3 py-1.5 rounded-full text-xs font-mono border flex items-center gap-2 ${
                connectionState === "connected"
                  ? "bg-[#00D9FF]/10 text-[#00D9FF] border-[#00D9FF]/35"
                  : connectionState === "connecting"
                    ? "bg-[#FF9D00]/10 text-[#FF9D00] border-[#FF9D00]/35"
                    : "bg-rose-500/15 text-rose-300 border-rose-500/35"
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  connectionState === "connected"
                    ? "bg-[#00D9FF]"
                    : connectionState === "connecting"
                      ? "bg-[#FF9D00]"
                      : "bg-rose-400"
                }`}
              />
              <span>
                {connectionState === "connected"
                  ? "API 127.0.0.1:8765"
                  : connectionState === "connecting"
                    ? "API Connecting"
                    : "API Offline"}
              </span>
            </div>

            {/* Emergency Stop Button */}
            <button
              type="button"
              onClick={handleEmergencyStop}
              className={`px-4 py-1.5 rounded-xl text-xs font-bold uppercase tracking-wider border transition-all cursor-pointer ${
                emergencyStopped
                  ? "bg-[#FF9D00] text-[#080C14] border-[#FF9D00] shadow-[0_0_20px_rgba(255,157,0,0.45)]"
                  : "bg-[#FF9D00]/15 text-[#FF9D00] border-[#FF9D00]/50 hover:bg-[#FF9D00]/25"
              }`}
            >
              {emergencyStopped ? "Resume Core" : "Emergency Stop"}
            </button>
          </div>
        </header>

        {/* Main Content Area */}
        <main className="flex-1 overflow-y-auto p-6 space-y-5">
          {activePage === "Dashboard" && (
            <div className="max-w-6xl mx-auto space-y-5">
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
                {/* Left: Central Orb + Waveform */}
                <div className="lg:col-span-6 rounded-2xl bg-[#111827]/75 border border-[#00D9FF]/20 p-5 flex flex-col justify-between shadow-[0_0_32px_rgba(0,217,255,0.06)]">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
                      Neural Core HUD
                    </span>
                    <span className="text-[11px] font-mono text-[#F8FAFC]/55">
                      Wake-Word:{" "}
                      <span className="text-[#FF9D00]">
                        {voiceStatus?.wakeword.available
                          ? "Hey TIGER"
                          : "Push-to-Talk"}
                      </span>
                    </span>
                  </div>

                  <CentralOrb
                    connectionState={connectionState}
                    voicePhase={voicePhase}
                    emergencyStopped={emergencyStopped}
                  />

                  <VoiceWaveform
                    levels={waveformLevels}
                    voicePhase={voicePhase}
                    micError={micError}
                  />
                </div>

                {/* Right: Live Telemetry + Agent Activity */}
                <div className="lg:col-span-6 flex flex-col gap-5">
                  <SystemMonitor
                    stats={systemStats}
                    electronAvailable={Boolean(window.tigerAPI?.getSystemStats)}
                  />
                  <AgentActivityPanel
                    events={events}
                    emergencyStopped={emergencyStopped}
                  />
                </div>
              </div>

              <OrchestratorPanel
                emergencyStopped={emergencyStopped}
                onLogEvent={pushEvent}
              />
            </div>
          )}

          {activePage === "AI Chat" && (
            <div className="max-w-4xl mx-auto space-y-4">
              <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-lg font-bold tracking-wide text-[#F8FAFC]">
                      TIGER AI Chat & Voice
                    </h2>
                    <p className="text-xs text-[#F8FAFC]/60">
                      Faster Whisper STT • Google Gemini • Natural Voice
                      Responses (English & தமிழ்)
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      aria-label="Gemini Model"
                      value={selectedModel}
                      onChange={(e) => setSelectedModel(e.target.value)}
                      className="bg-[#080C14] border border-[#00D9FF]/30 rounded-lg px-2.5 py-1.5 text-xs font-mono text-[#F8FAFC] outline-none focus:border-[#00D9FF]"
                    >
                      {supportedModels.map((modelName) => (
                        <option key={modelName} value={modelName}>
                          {modelName}
                        </option>
                      ))}
                    </select>

                    <select
                      aria-label="Chat Language"
                      value={selectedLanguage}
                      onChange={(e) =>
                        setSelectedLanguage(e.target.value as ChatLanguage)
                      }
                      className="bg-[#080C14] border border-[#00D9FF]/30 rounded-lg px-2.5 py-1.5 text-xs font-mono text-[#F8FAFC] outline-none focus:border-[#00D9FF]"
                    >
                      <option value="auto">Auto (EN / தமிழ்)</option>
                      <option value="en">English</option>
                      <option value="ta">தமிழ் (Tamil)</option>
                    </select>

                    <button
                      type="button"
                      onClick={() => void handleClearHistory()}
                      disabled={
                        voicePhase === "thinking" || chatMessages.length === 0
                      }
                      className="px-3 py-1.5 rounded-lg text-xs font-medium bg-[#080C14] border border-[#FF9D00]/40 text-[#FF9D00] hover:bg-[#FF9D00]/15 disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed transition-colors"
                    >
                      Clear History
                    </button>
                  </div>
                </div>

                {!geminiConfigured && connectionState === "connected" && (
                  <div className="rounded-xl border border-[#FF9D00]/40 bg-[#FF9D00]/10 px-4 py-3 text-xs text-[#FF9D00]">
                    <strong>GEMINI_API_KEY</strong> is not set in{" "}
                    <span className="font-mono">.env</span>. Add your key in the
                    backend <span className="font-mono">.env</span> file and
                    restart the backend to enable Gemini responses.
                  </div>
                )}

                <div className="min-h-[340px] max-h-[460px] overflow-y-auto rounded-xl bg-[#080C14]/85 border border-[#00D9FF]/15 p-4 space-y-3">
                  {chatMessages.length === 0 ? (
                    <div className="h-64 flex flex-col items-center justify-center gap-3 text-sm text-[#F8FAFC]/55 text-center px-6">
                      <p>
                        Hold <strong>Hold to Talk</strong>, toggle the mic, or
                        type below in English or தமிழ்.
                      </p>
                      <div className="flex flex-wrap gap-2 justify-center">
                        <button
                          type="button"
                          disabled={
                            emergencyStopped || voicePhase === "thinking"
                          }
                          onClick={() =>
                            void handleSendMessage(
                              "Introduce yourself as my personal AI assistant.",
                              voiceRepliesEnabled
                            )
                          }
                          className="px-3 py-1.5 rounded-lg text-xs bg-[#00D9FF]/10 border border-[#00D9FF]/35 text-[#00D9FF] hover:bg-[#00D9FF]/20 cursor-pointer"
                        >
                          Introduce yourself (EN)
                        </button>
                        <button
                          type="button"
                          disabled={
                            emergencyStopped || voicePhase === "thinking"
                          }
                          onClick={() =>
                            void handleSendMessage(
                              "உங்களை என் தனிப்பட்ட AI உதவியாளராக அறிமுகப்படுத்துங்கள்.",
                              voiceRepliesEnabled
                            )
                          }
                          className="px-3 py-1.5 rounded-lg text-xs bg-[#FF9D00]/10 border border-[#FF9D00]/35 text-[#FF9D00] hover:bg-[#FF9D00]/20 cursor-pointer"
                        >
                          அறிமுகம் செய் (தமிழ்)
                        </button>
                      </div>
                    </div>
                  ) : (
                    chatMessages.map((msg) => (
                      <div
                        key={msg.id}
                        className={`flex ${
                          msg.role === "user" ? "justify-end" : "justify-start"
                        }`}
                      >
                        <div
                          className={`max-w-[82%] rounded-xl px-4 py-2.5 text-sm border whitespace-pre-wrap ${
                            msg.role === "user"
                              ? "bg-[#00D9FF]/15 border-[#00D9FF]/40 text-[#F8FAFC]"
                              : msg.role === "error"
                                ? "bg-rose-500/10 border-rose-500/40 text-rose-200"
                                : "bg-[#111827] border-[#00D9FF]/25 text-[#F8FAFC]/90"
                          }`}
                        >
                          <div className="text-[10px] font-mono text-[#F8FAFC]/45 mb-1">
                            {msg.role === "user"
                              ? "YOU"
                              : msg.role === "error"
                                ? "ERROR"
                                : `TIGER AI${msg.model ? ` (${msg.model})` : ""}`}{" "}
                            • {msg.timestamp}
                          </div>
                          <p>
                            {msg.content ||
                              (msg.role === "assistant" &&
                              voicePhase === "thinking"
                                ? "..."
                                : "")}
                          </p>
                        </div>
                      </div>
                    ))
                  )}
                  <div ref={chatEndRef} />
                </div>
              </div>
            </div>
          )}

          {activePage === "Computer Control" && (
            <ComputerControlPage
              emergencyStopped={emergencyStopped}
              onLogEvent={pushEvent}
            />
          )}

          {activePage === "Freelancing" && (
            <FreelancingPage onLogEvent={pushEvent} />
          )}

          {activePage === "Meta Ads" && <MetaAdsPage onLogEvent={pushEvent} />}

          {activePage === "Developer" && <DeveloperPage onLogEvent={pushEvent} />}

          {activePage === "Email" && (
            <EmailPage
              onLogEvent={pushEvent}
              onSpeakText={(txt) => void speakResponse(txt, "en")}
            />
          )}

          {activePage === "Memory" && <MemoryPage onLogEvent={pushEvent} />}

          {activePage === "Settings" && (
            <SettingsPage
              connectionState={connectionState}
              health={health}
              assistantStatus={assistantStatus}
              voiceStatus={voiceStatus}
              selectedModel={selectedModel}
              selectedLanguage={selectedLanguage}
              voiceRepliesEnabled={voiceRepliesEnabled}
              startupGreetingEnabled={startupGreetingEnabled}
              ttsMuted={ttsMuted}
              ttsVolume={ttsVolume}
              ttsError={ttsError}
              errorMessage={errorMessage}
              onChangeModel={setSelectedModel}
              onChangeLanguage={setSelectedLanguage}
              onToggleVoiceReplies={() =>
                setVoiceRepliesEnabled((prev) => !prev)
              }
              onToggleStartupGreeting={() =>
                setStartupGreetingEnabled((prev) => {
                  const next = !prev;
                  localStorage.setItem("tiger_startup_greeting", String(next));
                  return next;
                })
              }
              onToggleMute={() =>
                setTtsMuted((prev) => {
                  const next = !prev;
                  localStorage.setItem("tiger_tts_muted", String(next));
                  return next;
                })
              }
              onChangeVolume={(vol) => {
                setTtsVolume(vol);
                localStorage.setItem("tiger_tts_volume", String(vol));
                if (vol > 0 && ttsMuted) {
                  setTtsMuted(false);
                  localStorage.setItem("tiger_tts_muted", "false");
                }
              }}
              onTestVoice={(lang) => {
                const sample =
                  lang === "ta"
                    ? "வணக்கம் ஜெரின்! நான் டைகர் AI, உங்கள் தனிப்பட்ட உதவியாளர்."
                    : "Hello Jerin. TIGER is online. All systems are ready. How can I assist you today?";
                void speakResponse(sample, lang);
              }}
              onStopSpeaking={() => stopSpeaking(true)}
              onRefreshBackend={() => void checkBackend()}
            />
          )}
        </main>

        {/* Bottom Persistent AI Chat & Voice Bar */}
        <footer className="shrink-0 px-6 pb-5 pt-2 bg-gradient-to-t from-[#080C14] via-[#080C14]/95 to-transparent">
          <div className="max-w-6xl mx-auto">
            <ChatBar
              micEnabled={micEnabled}
              voicePhase={voicePhase}
              voiceRepliesEnabled={voiceRepliesEnabled}
              ttsMuted={ttsMuted}
              ttsVolume={ttsVolume}
              emergencyStopped={emergencyStopped}
              onToggleMic={handleToggleMic}
              onStartPushToTalk={handleStartPushToTalk}
              onStopPushToTalk={handleStopPushToTalk}
              onStopSpeaking={() => stopSpeaking(true)}
              onToggleVoiceReplies={() =>
                setVoiceRepliesEnabled((prev) => !prev)
              }
              onToggleMute={() =>
                setTtsMuted((prev) => {
                  const next = !prev;
                  localStorage.setItem("tiger_tts_muted", String(next));
                  return next;
                })
              }
              onChangeVolume={(vol) => {
                setTtsVolume(vol);
                localStorage.setItem("tiger_tts_volume", String(vol));
                if (vol > 0 && ttsMuted) {
                  setTtsMuted(false);
                  localStorage.setItem("tiger_tts_muted", "false");
                }
              }}
              onSendMessage={(msg) =>
                void handleSendMessage(msg, voiceRepliesEnabled)
              }
            />
          </div>
        </footer>
      </div>
    </div>
  );
}
