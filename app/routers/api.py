from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError

from app.auth import CurrentUser, OptionalUser
from app.cache import CacheBackend
from app.config import Settings
from app.db import DbSession
from app.metrics import LINKS_CREATED_TOTAL, LINKS_DELETED_TOTAL, RATE_LIMITED_TOTAL
from app.models import ClickEvent, Link
from app.rate_limit import RateLimiter
from app.schemas import (
    ClickEventResponse,
    LinkCreate,
    LinkResponse,
    LinkStatsResponse,
    ReferrerStat,
)
from app.services import extract_client_ip, generate_short_code, validate_target_url

router = APIRouter(prefix="/api", tags=["links"])


async def _enforce_write_rate_limit(request: Request, action: str) -> None:
    settings: Settings = request.app.state.settings
    if not settings.rate_limit_enabled:
        return

    limiter: RateLimiter = request.app.state.rate_limiter
    client_ip = extract_client_ip(request) or "unknown"
    allowed, retry_after = await limiter.check(
        key=f"{action}:{client_ip}",
        limit=settings.rate_limit_write_max,
        window_seconds=settings.rate_limit_window_seconds,
    )
    if not allowed:
        RATE_LIMITED_TOTAL.labels(action=action).inc()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )


def _to_link_response(link: Link, base_url: str, total_clicks: int = 0) -> LinkResponse:
    return LinkResponse(
        code=link.code,
        short_url=f"{base_url.rstrip('/')}/{link.code}",
        target_url=link.target_url,
        created_at=link.created_at,
        expires_at=link.expires_at,
        is_active=link.is_active,
        is_personal=link.user_id is not None,
        total_clicks=total_clicks,
    )


@router.post("/links", response_model=LinkResponse, status_code=status.HTTP_201_CREATED)
async def create_link(
    payload: LinkCreate,
    request: Request,
    db: DbSession,
    current_user: OptionalUser,
) -> LinkResponse:
    await _enforce_write_rate_limit(request, action="create_link")
    settings: Settings = request.app.state.settings
    try:
        validate_target_url(
            str(payload.url),
            settings.base_url,
            allow_private_urls=settings.allow_private_urls,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    expires_at = (
        datetime.now(UTC) + timedelta(hours=payload.expires_in_hours)
        if payload.expires_in_hours is not None
        else None
    )

    attempts = 1 if payload.custom_code else 5
    for _ in range(attempts):
        code = payload.custom_code or generate_short_code()
        link = Link(
            code=code,
            target_url=str(payload.url),
            user_id=current_user.id if current_user else None,
            expires_at=expires_at,
        )
        db.add(link)
        try:
            await db.commit()
            await db.refresh(link)
            LINKS_CREATED_TOTAL.labels(type="custom" if payload.custom_code else "auto").inc()
            return _to_link_response(link, settings.base_url, total_clicks=0)
        except IntegrityError as exc:
            await db.rollback()
            if payload.custom_code:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Short code '{payload.custom_code}' is already in use.",
                ) from exc

    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Could not generate a unique short code. Please retry.",
    )


@router.get("/links", response_model=list[LinkResponse])
async def list_links(
    request: Request,
    response: Response,
    db: DbSession,
    current_user: OptionalUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[LinkResponse]:
    response.headers["Cache-Control"] = "no-store"
    settings: Settings = request.app.state.settings
    owner_filter = Link.user_id == current_user.id if current_user else Link.user_id.is_(None)
    stmt = (
        select(Link, func.count(ClickEvent.id).label("total_clicks"))
        .outerjoin(ClickEvent, ClickEvent.link_id == Link.id)
        .where(Link.is_active.is_(True), owner_filter)
        .group_by(Link.id)
        .order_by(desc(Link.created_at), desc(Link.id))
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()
    return [_to_link_response(link, settings.base_url, total_clicks) for link, total_clicks in rows]


@router.get("/links/{code}/stats", response_model=LinkStatsResponse)
async def get_link_stats(
    code: str,
    request: Request,
    response: Response,
    db: DbSession,
    current_user: OptionalUser,
) -> LinkStatsResponse:
    response.headers["Cache-Control"] = "no-store"
    settings: Settings = request.app.state.settings
    link = await db.scalar(select(Link).where(Link.code == code))
    if link is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found.")

    if link.user_id is not None:
        if current_user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Sign in to view analytics for this private link.",
            )
        if link.user_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to view analytics for this link.",
            )

    total_clicks = (
        await db.scalar(select(func.count(ClickEvent.id)).where(ClickEvent.link_id == link.id)) or 0
    )

    since_24h = datetime.now(UTC) - timedelta(hours=24)
    clicks_last_24h = (
        await db.scalar(
            select(func.count(ClickEvent.id)).where(
                ClickEvent.link_id == link.id,
                ClickEvent.clicked_at >= since_24h,
            )
        )
        or 0
    )

    referrer_expr = func.coalesce(ClickEvent.referrer, "Direct")
    referrer_rows = (
        await db.execute(
            select(referrer_expr.label("referrer"), func.count(ClickEvent.id).label("count"))
            .where(ClickEvent.link_id == link.id)
            .group_by(referrer_expr)
            .order_by(desc("count"))
            .limit(5)
        )
    ).all()

    recent_events = (
        await db.scalars(
            select(ClickEvent)
            .where(ClickEvent.link_id == link.id)
            .order_by(desc(ClickEvent.clicked_at), desc(ClickEvent.id))
            .limit(10)
        )
    ).all()

    return LinkStatsResponse(
        link=_to_link_response(link, settings.base_url, total_clicks=total_clicks),
        total_clicks=total_clicks,
        clicks_last_24h=clicks_last_24h,
        top_referrers=[
            ReferrerStat(referrer=row.referrer, count=row.count) for row in referrer_rows
        ],
        recent_clicks=[
            ClickEventResponse(
                clicked_at=event.clicked_at,
                referrer=event.referrer,
                user_agent=event.user_agent,
            )
            for event in recent_events
        ],
    )


@router.delete("/links/{code}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_link(
    code: str,
    request: Request,
    db: DbSession,
    current_user: CurrentUser,
) -> None:
    await _enforce_write_rate_limit(request, action="delete_link")
    link = await db.scalar(select(Link).where(Link.code == code))
    if link is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found.")

    if link.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only delete links created by your account.",
        )

    await db.delete(link)
    await db.commit()
    LINKS_DELETED_TOTAL.inc()

    cache: CacheBackend = request.app.state.cache
    await cache.delete(f"link:{code}")
