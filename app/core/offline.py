"""Connectivity gates for operations that need remote academic APIs."""

import httpx
from fastapi import HTTPException

from app.core.config import settings


def ensure_openalex_available() -> None:
    if not settings.LOCAL_MODE:
        return
    try:
        response = httpx.get(
            f"{settings.OPENALEX_BASE_URL.rstrip('/')}/sources",
            params={"per-page": 1},
            timeout=3.0,
        )
        response.raise_for_status()
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="OpenAlex needs an Internet connection. Local data remains available offline.",
        ) from exc
