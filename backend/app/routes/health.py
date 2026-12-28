"""Health check route."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.config import settings
from app.database import check_db_health
from app.security import verify_local_request
from app.services.gemini_service import get_gemini_status

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", dependencies=[Depends(verify_local_request)])
def health_check() -> dict[str, str | int | bool]:
    """Return backend, SQLite, and Gemini readiness status."""
    db_info = check_db_health()
    gemini_info = get_gemini_status()
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.version,
        "database": db_info["status"],
        "gemini_configured": bool(gemini_info["configured"]),
        "gemini_model": str(gemini_info["default_model"]),
        "host": settings.host,
        "port": settings.port,
    }
