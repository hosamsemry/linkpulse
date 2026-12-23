import asyncio

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import text

from app.cache import CacheBackend
from app.config import Settings
from app.db import DbSession

router = APIRouter(tags=["health"])

PROBE_TIMEOUT_SECONDS = 2.0


@router.get("/health")
async def health(request: Request) -> dict[str, str]:
    settings: Settings = request.app.state.settings
    return {
        "status": "ok",
        "version": settings.app_version,
        "environment": settings.app_env,
    }


@router.get("/ready")
async def ready(
    request: Request,
    response: Response,
    db: DbSession,
) -> dict[str, object]:
    db_ok = True
    try:
        await asyncio.wait_for(db.execute(text("SELECT 1")), timeout=PROBE_TIMEOUT_SECONDS)
    except Exception:
        db_ok = False

    cache: CacheBackend = request.app.state.cache
    try:
        cache_ok = await asyncio.wait_for(cache.ping(), timeout=PROBE_TIMEOUT_SECONDS)
    except Exception:
        cache_ok = False

    if not db_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "ready" if db_ok else "degraded",
        "database": "ok" if db_ok else "error",
        "cache": {
            "backend": cache.backend_name,
            "status": "ok" if cache_ok else "degraded",
        },
    }
