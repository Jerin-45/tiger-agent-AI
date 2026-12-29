"""FastAPI entrypoint for TIGER AI local backend."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import init_db
from app.routes import (
    assistant,
    control,
    developer,
    email,
    freelance,
    health,
    memory,
    meta_ads,
    orchestrator,
    screen,
    voice,
)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Initialize SQLite database on startup."""
    init_db()
    yield


app = FastAPI(
    title=f"{settings.app_name} Backend",
    version=settings.version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Token"],
)

app.include_router(health.router)
app.include_router(assistant.router)
app.include_router(voice.router)
app.include_router(control.router)
app.include_router(screen.router)
app.include_router(memory.router)
app.include_router(freelance.router)
app.include_router(meta_ads.router)
app.include_router(developer.router)
app.include_router(orchestrator.router)
app.include_router(email.router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
    )
