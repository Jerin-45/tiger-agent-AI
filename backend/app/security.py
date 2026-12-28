"""Local API request protection for TIGER AI."""

from __future__ import annotations

import secrets
from fastapi import Header, HTTPException, Request, status

from app.config import settings

LOCAL_CLIENT_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}


def verify_local_request(
    request: Request,
    x_api_token: str | None = Header(default=None, alias="X-API-Token"),
) -> None:
    """Ensure requests originate locally and carry the valid API token."""
    client_host = request.client.host if request.client else None
    if client_host not in LOCAL_CLIENT_HOSTS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: non-local client",
        )

    if not x_api_token or not secrets.compare_digest(x_api_token, settings.api_token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized: invalid or missing API token",
        )
