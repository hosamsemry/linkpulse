from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth import (
    CurrentUser,
    clear_auth_cookie,
    create_access_token,
    hash_password,
    set_auth_cookie,
    verify_password,
)
from app.config import Settings
from app.db import DbSession
from app.metrics import AUTH_EVENTS_TOTAL, RATE_LIMITED_TOTAL
from app.models import User
from app.rate_limit import RateLimiter
from app.schemas import AuthCredentials, AuthResponse, UserResponse
from app.services import extract_client_ip

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _to_user_response(user: User) -> UserResponse:
    return UserResponse(id=user.id, email=user.email, created_at=user.created_at)


async def _enforce_auth_rate_limit(request: Request, action: str) -> None:
    settings: Settings = request.app.state.settings
    if not settings.rate_limit_enabled:
        return

    limiter: RateLimiter = request.app.state.rate_limiter
    client_ip = extract_client_ip(request) or "unknown"
    allowed, retry_after = await limiter.check(
        key=f"{action}:{client_ip}",
        limit=settings.rate_limit_auth_max,
        window_seconds=settings.rate_limit_window_seconds,
    )
    if not allowed:
        RATE_LIMITED_TOTAL.labels(action=action).inc()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication attempts. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: AuthCredentials,
    request: Request,
    response: Response,
    db: DbSession,
) -> AuthResponse:
    await _enforce_auth_rate_limit(request, action="auth_register")
    settings: Settings = request.app.state.settings
    normalized_email = str(payload.email).strip().lower()

    user = User(email=normalized_email, password_hash=hash_password(payload.password))
    db.add(user)
    try:
        await db.commit()
        await db.refresh(user)
    except IntegrityError as exc:
        await db.rollback()
        AUTH_EVENTS_TOTAL.labels(action="register", outcome="conflict").inc()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from exc

    token = create_access_token(user, settings)
    set_auth_cookie(response, token, settings)
    AUTH_EVENTS_TOTAL.labels(action="register", outcome="ok").inc()
    return AuthResponse(user=_to_user_response(user), access_token=token)


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: AuthCredentials,
    request: Request,
    response: Response,
    db: DbSession,
) -> AuthResponse:
    await _enforce_auth_rate_limit(request, action="auth_login")
    settings: Settings = request.app.state.settings
    normalized_email = str(payload.email).strip().lower()

    user = await db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not verify_password(payload.password, user.password_hash):
        AUTH_EVENTS_TOTAL.labels(action="login", outcome="invalid").inc()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    token = create_access_token(user, settings)
    set_auth_cookie(response, token, settings)
    AUTH_EVENTS_TOTAL.labels(action="login", outcome="ok").inc()
    return AuthResponse(user=_to_user_response(user), access_token=token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response) -> None:
    settings: Settings = request.app.state.settings
    clear_auth_cookie(response, settings)
    AUTH_EVENTS_TOTAL.labels(action="logout", outcome="ok").inc()


@router.get("/me", response_model=UserResponse)
async def me(response: Response, current_user: CurrentUser) -> UserResponse:
    response.headers["Cache-Control"] = "no-store"
    return _to_user_response(current_user)
