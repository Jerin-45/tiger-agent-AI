# TIGER AI

A Windows desktop AI assistant built with Python, FastAPI, React, TypeScript, Electron, Tailwind CSS, and SQLite.

## Project Structure

```text
tiger/
├── .env.example          # Environment configuration template
├── .gitignore
├── package.json          # Root scripts for frontend, Electron, and dev runner
├── vite.config.ts        # Vite + React + Tailwind CSS configuration
├── backend/
│   ├── .venv/            # Python virtual environment
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py       # FastAPI entrypoint (localhost-bound)
│   │   ├── config.py     # Settings loader (.env + defaults)
│   │   ├── database.py   # SQLite initialization & health check
│   │   ├── security.py   # Localhost & X-API-Token verification
│   │   └── routes/
│   │       ├── health.py
│   │       └── assistant.py
│   └── tests/
│       └── test_api.py
├── electron/
│   ├── main.ts           # Secure Electron main process & backend launcher
│   ├── preload.ts        # Context-isolated preload bridge
│   └── tsconfig.json
└── frontend/
    ├── index.html
    ├── tsconfig.json
    └── src/
        ├── App.tsx
        ├── index.css
        ├── main.tsx
        └── vite-env.d.ts
```

## Security Model

- **Localhost-only binding**: FastAPI binds strictly to `127.0.0.1` (port `8765` by default).
- **Local API protection**: Every `/api/*` endpoint requires a valid `X-API-Token` header and verifies the request originates from localhost. When launched via Electron, a random per-session token is generated automatically and shared with the renderer only through a context-isolated IPC bridge.
- **Hardened Electron window**: `contextIsolation: true`, `nodeIntegration: false`, `sandbox: true`, `webSecurity: true`, and navigation/popup restrictions.

## Prerequisites

- **Python** 3.12+ (tested with Python 3.15.0)
- **Node.js** 20+ and **npm** (tested with Node v26.12.1, npm 11.20.0)

## Setup

1. Create and activate the Python virtual environment and install backend dependencies:
   ```powershell
   python -m venv backend\.venv
   backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
   ```
2. Install Node.js, React, Tailwind CSS, and Electron dependencies:
   ```powershell
   npm install
   ```
3. (Optional) Copy `.env.example` to `.env` to customize ports or tokens:
   ```powershell
   Copy-Item .env.example .env
   ```

## Running the Application

Run in development mode (starts Vite, builds Electron main/preload, spawns FastAPI backend, and opens **TIGER AI**):

```powershell
npm run dev
```

Or build and launch the production desktop app:

```powershell
npm start
```

## Running Tests

Run the backend API tests:

```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests
```
