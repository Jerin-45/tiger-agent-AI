/// <reference types="vite/client" />

export interface TigerApiConfig {
  baseUrl: string;
  apiToken: string;
}

export interface SystemStats {
  cpuPercent: number;
  cpuCores: number;
  cpuModel: string;
  ramUsedGb: number;
  ramTotalGb: number;
  ramPercent: number;
  platform: string;
}

export interface StartupSettings {
  openAtLogin: boolean;
  userDataPath: string;
}

declare global {
  interface Window {
    tigerAPI?: {
      getApiConfig: () => Promise<TigerApiConfig>;
      getSystemStats: () => Promise<SystemStats>;
      getStartupSettings: () => Promise<StartupSettings>;
      setStartupEnabled: (enabled: boolean) => Promise<{ openAtLogin: boolean }>;
    };
  }
}
