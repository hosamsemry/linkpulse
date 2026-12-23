from fastapi import APIRouter, Request, Response, status
from sqlalchemy import text

from app.cache import CacheBackend
from app.config import Settings
from app.db import DbSession

router = APIRouter(tags=["health"])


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
        await db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    cache: CacheBackend = request.app.state.cache
    cache_ok = await cache.ping()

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
