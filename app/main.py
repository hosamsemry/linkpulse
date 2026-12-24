from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.cache import build_cache
from app.config import Settings
from app.db import create_engine_and_sessionmaker
from app.logging_config import RequestLoggingMiddleware, configure_logging, get_request_id
from app.metrics import setup_metrics
from app.observability import debug_router, init_sentry
from app.rate_limit import build_rate_limiter
from app.routers import api, auth, health, redirect, ui

logger = structlog.get_logger("app.lifecycle")


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or Settings()
    configure_logging(app_settings.log_level, app_settings.log_format)
    sentry_enabled = init_sentry(app_settings)

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI) -> AsyncGenerator[None, None]:
        engine, session_factory = create_engine_and_sessionmaker(app_settings.async_database_url)
        cache = build_cache(app_settings)
        rate_limiter = build_rate_limiter(app_settings)

        fastapi_app.state.settings = app_settings
        fastapi_app.state.engine = engine
        fastapi_app.state.session_factory = session_factory
        fastapi_app.state.cache = cache
        fastapi_app.state.rate_limiter = rate_limiter

        logger.info(
            "app_startup",
            env=app_settings.app_env,
            version=app_settings.app_version,
            cache_backend=cache.backend_name,
            rate_limit_enabled=app_settings.rate_limit_enabled,
            sentry_enabled=sentry_enabled,
        )
        if (
            app_settings.app_env == "production"
            and app_settings.jwt_secret_key == "linkpulse-dev-jwt-secret-change-in-production"
        ):
            logger.warning("jwt_secret_key_using_default_in_production")

        try:
            yield
        finally:
            logger.info("app_shutdown")
            await rate_limiter.close()
            await cache.close()
            await engine.dispose()

    fastapi_app = FastAPI(
        title=app_settings.app_name,
        version=app_settings.app_version,
        lifespan=lifespan,
    )

    @fastapi_app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None) or get_request_id()
        logger.exception("unhandled_exception", request_id=request_id, exc_info=exc)
        headers = {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "strict-origin-when-cross-origin",
        }
        if request_id:
            headers["X-Request-ID"] = request_id
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            headers=headers,
            content={
                "detail": "Internal server error",
                "request_id": request_id,
            },
        )

    fastapi_app.add_middleware(RequestLoggingMiddleware)
    setup_metrics(fastapi_app)

    fastapi_app.include_router(health.router)
    fastapi_app.include_router(auth.router)
    fastapi_app.include_router(api.router)
    if app_settings.enable_debug_endpoints:
        fastapi_app.include_router(debug_router)
    fastapi_app.include_router(ui.router)
    # Redirect router matches /{code} and must stay registered last
    fastapi_app.include_router(redirect.router)

    return fastapi_app


app = create_app()
