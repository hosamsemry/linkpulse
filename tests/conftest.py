import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.config import Settings
from app.db import Base
from app.main import create_app


@pytest.fixture
async def client(tmp_path: Path) -> AsyncIterator[AsyncClient]:
    db_url = os.getenv("TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    redis_url = os.getenv("TEST_REDIS_URL") or None

    settings = Settings(
        app_env="test",
        app_version="test-sha",
        base_url="http://test",
        database_url=db_url,
        redis_url=redis_url,
        cache_ttl_seconds=60,
        ip_hash_salt="test-salt",
    )
    app = create_app(settings)

    async with app.router.lifespan_context(app):
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            # Clean tables between tests when reusing a shared Postgres DB in CI
            await conn.execute(text("DELETE FROM click_events"))
            await conn.execute(text("DELETE FROM links"))
            await conn.execute(text("DELETE FROM users"))

        if redis_url:
            await app.state.cache._client.flushdb()

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as async_client:
            yield async_client
