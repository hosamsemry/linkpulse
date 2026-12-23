from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.cache import build_cache
from app.config import Settings
from app.db import create_engine_and_sessionmaker
from app.routers import api, health, redirect, ui


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI) -> AsyncGenerator[None, None]:
        engine, session_factory = create_engine_and_sessionmaker(app_settings.async_database_url)
        cache = build_cache(app_settings)

        fastapi_app.state.settings = app_settings
        fastapi_app.state.engine = engine
        fastapi_app.state.session_factory = session_factory
        fastapi_app.state.cache = cache

        try:
            yield
        finally:
            await cache.close()
            await engine.dispose()

    fastapi_app = FastAPI(
        title=app_settings.app_name,
        version=app_settings.app_version,
        lifespan=lifespan,
    )

    fastapi_app.include_router(health.router)
    fastapi_app.include_router(api.router)
    fastapi_app.include_router(ui.router)
    # Redirect router matches /{code} and must stay registered last
    fastapi_app.include_router(redirect.router)

    return fastapi_app


app = create_app()
