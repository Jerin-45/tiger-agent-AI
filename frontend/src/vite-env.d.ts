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

declare global {
  interface Window {
    tigerAPI?: {
      getApiConfig: () => Promise<TigerApiConfig>;
      getSystemStats: () => Promise<SystemStats>;
    };
  }
}
