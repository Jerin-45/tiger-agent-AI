import { contextBridge, ipcRenderer } from "electron";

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

contextBridge.exposeInMainWorld("tigerAPI", {
  getApiConfig: (): Promise<TigerApiConfig> =>
    ipcRenderer.invoke("tiger:get-api-config"),
  getSystemStats: (): Promise<SystemStats> =>
    ipcRenderer.invoke("tiger:get-system-stats"),
});
