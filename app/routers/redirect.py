from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app.cache import CacheBackend
from app.config import Settings
from app.db import DbSession
from app.models import Link
from app.services import hash_ip, is_expired, record_click

router = APIRouter(tags=["redirect"])


def _extract_client_ip(request: Request) -> str | None:
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    if request.client:
        return request.client.host
    return None


@router.get("/{code}")
async def redirect_to_target(
    code: str,
    request: Request,
    background_tasks: BackgroundTasks,
    db: DbSession,
) -> RedirectResponse:
    settings: Settings = request.app.state.settings
    cache: CacheBackend = request.app.state.cache
    cache_key = f"link:{code}"

    cached = await cache.get(cache_key)
    cache_status = "HIT"

    if cached is not None:
        link_id = int(cached["id"])
        target_url = str(cached["target_url"])
        expires_at = datetime.fromisoformat(cached["expires_at"]) if cached["expires_at"] else None
    else:
        cache_status = "MISS"
        link = await db.scalar(select(Link).where(Link.code == code, Link.is_active.is_(True)))
        if link is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Short link not found.",
            )
        link_id = link.id
        target_url = link.target_url
        expires_at = link.expires_at
        await cache.set(
            cache_key,
            {
                "id": link_id,
                "target_url": target_url,
                "expires_at": expires_at.isoformat() if expires_at else None,
            },
            ttl_seconds=settings.cache_ttl_seconds,
        )

    if is_expired(expires_at):
        await cache.delete(cache_key)
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Short link has expired.")

    background_tasks.add_task(
        record_click,
        request.app.state.session_factory,
        link_id,
        request.headers.get("referer"),
        request.headers.get("user-agent"),
        hash_ip(_extract_client_ip(request), settings.ip_hash_salt),
    )

    response = RedirectResponse(url=target_url, status_code=status.HTTP_302_FOUND)
    response.headers["X-Cache"] = cache_status
    return response
