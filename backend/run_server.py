"""Packaged backend entrypoint for PyInstaller."""

from __future__ import annotations

import uvicorn

from app.config import settings
from app.main import app


def main() -> None:
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
