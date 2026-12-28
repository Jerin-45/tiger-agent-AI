import { app, BrowserWindow, ipcMain, session } from "electron";
import { ChildProcess, spawn } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const BACKEND_HOST = "127.0.0.1";
const BACKEND_PORT = process.env.TIGER_PORT || "8765";
const BACKEND_BASE_URL = `http://${BACKEND_HOST}:${BACKEND_PORT}`;
const API_TOKEN =
  process.env.TIGER_API_TOKEN && process.env.TIGER_API_TOKEN.trim().length > 0
    ? process.env.TIGER_API_TOKEN.trim()
    : crypto.randomBytes(32).toString("hex");

let mainWindow: BrowserWindow | null = null;
let backendProcess: ChildProcess | null = null;

interface CpuTimesSnapshot {
  idle: number;
  total: number;
}

function captureCpuSnapshot(): CpuTimesSnapshot {
  const cpus = os.cpus();
  let idle = 0;
  let total = 0;
  for (const cpu of cpus) {
    idle += cpu.times.idle;
    total +=
      cpu.times.user +
      cpu.times.nice +
      cpu.times.sys +
      cpu.times.irq +
      cpu.times.idle;
  }
  return { idle, total };
}

let prevCpuSnapshot: CpuTimesSnapshot = captureCpuSnapshot();

function getSystemStats() {
  const current = captureCpuSnapshot();
  const idleDiff = current.idle - prevCpuSnapshot.idle;
  const totalDiff = current.total - prevCpuSnapshot.total;
  prevCpuSnapshot = current;

  const cpuPercent =
    totalDiff > 0 ? Math.max(0, Math.min(100, ((totalDiff - idleDiff) / totalDiff) * 100)) : 0;

  const cpus = os.cpus();
  const totalMemBytes = os.totalmem();
  const freeMemBytes = os.freemem();
  const usedMemBytes = totalMemBytes - freeMemBytes;
  const ramPercent =
    totalMemBytes > 0 ? (usedMemBytes / totalMemBytes) * 100 : 0;

  return {
    cpuPercent: Number(cpuPercent.toFixed(1)),
    cpuCores: cpus.length,
    cpuModel: cpus[0]?.model?.trim() || "Unknown CPU",
    ramUsedGb: Number((usedMemBytes / 1024 ** 3).toFixed(2)),
    ramTotalGb: Number((totalMemBytes / 1024 ** 3).toFixed(2)),
    ramPercent: Number(ramPercent.toFixed(1)),
    platform: `${os.type()} ${os.release()}`,
  };
}

function resolvePythonExecutable(): string {
  const projectRoot = app.isPackaged
    ? path.dirname(app.getPath("exe"))
    : path.resolve(__dirname, "..");

  const venvPython = path.join(
    projectRoot,
    "backend",
    ".venv",
    "Scripts",
    "python.exe"
  );
  if (fs.existsSync(venvPython)) {
    return venvPython;
  }

  const localAppData = process.env.LOCALAPPDATA || "";
  const userPython = path.join(localAppData, "Python", "bin", "python.exe");
  if (userPython && fs.existsSync(userPython)) {
    return userPython;
  }

  return "python";
}

function startBackend(): void {
  if (backendProcess) {
    return;
  }

  const projectRoot = path.resolve(__dirname, "..");
  const backendDir = path.join(projectRoot, "backend");
  const pythonExe = resolvePythonExecutable();

  backendProcess = spawn(
    pythonExe,
    [
      "-m",
      "uvicorn",
      "app.main:app",
      "--host",
      BACKEND_HOST,
      "--port",
      BACKEND_PORT,
      "--app-dir",
      backendDir,
    ],
    {
      cwd: projectRoot,
      env: {
        ...process.env,
        TIGER_HOST: BACKEND_HOST,
        TIGER_PORT: BACKEND_PORT,
        TIGER_API_TOKEN: API_TOKEN,
      },
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
    }
  );

  backendProcess.stdout?.on("data", (chunk: Buffer) => {
    process.stdout.write(`[backend] ${chunk.toString()}`);
  });

  backendProcess.stderr?.on("data", (chunk: Buffer) => {
    process.stderr.write(`[backend] ${chunk.toString()}`);
  });

  backendProcess.on("exit", (code) => {
    console.log(`[backend] exited with code ${code}`);
    backendProcess = null;
  });
}

function stopBackend(): void {
  if (backendProcess && !backendProcess.killed) {
    backendProcess.kill();
    backendProcess = null;
  }
}

async function waitForBackend(timeoutMs = 15000): Promise<boolean> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const response = await fetch(`${BACKEND_BASE_URL}/api/health`, {
        headers: { "X-API-Token": API_TOKEN },
      });
      if (response.ok) {
        return true;
      }
    } catch {
      // Backend still starting
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  return false;
}

function createMainWindow(): void {
  mainWindow = new BrowserWindow({
    width: 1240,
    height: 800,
    minWidth: 960,
    minHeight: 640,
    title: "TIGER AI",
    backgroundColor: "#080C14",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
      allowRunningInsecureContent: false,
    },
  });

  mainWindow.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  mainWindow.webContents.on("will-navigate", (event, url) => {
    const devUrl = process.env.VITE_DEV_SERVER_URL || "http://127.0.0.1:5173";
    if (!url.startsWith(devUrl) && !url.startsWith("file://")) {
      event.preventDefault();
    }
  });

  const isDev = process.env.TIGER_DEV === "1";
  if (isDev) {
    const devUrl = process.env.VITE_DEV_SERVER_URL || "http://127.0.0.1:5173";
    void mainWindow.loadURL(devUrl);
  } else {
    void mainWindow.loadFile(path.join(__dirname, "../dist/index.html"));
  }

  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

app.whenReady().then(async () => {
  session.defaultSession.setPermissionRequestHandler(
    (_wc, permission, callback) => {
      callback(permission === "media");
    }
  );

  ipcMain.handle("tiger:get-api-config", () => ({
    baseUrl: BACKEND_BASE_URL,
    apiToken: API_TOKEN,
  }));

  ipcMain.handle("tiger:get-system-stats", () => getSystemStats());

  startBackend();
  await waitForBackend();
  createMainWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createMainWindow();
    }
  });
});

app.on("window-all-closed", () => {
  stopBackend();
  if (process.platform !== "darwin") {
    app.quit();
  }
});

app.on("will-quit", () => {
  stopBackend();
});
