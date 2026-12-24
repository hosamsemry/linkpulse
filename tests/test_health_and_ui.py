from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.main import create_app


@pytest.mark.asyncio
async def test_health_and_ready_endpoints(client: AsyncClient) -> None:
    health_res = await client.get("/health")
    assert health_res.status_code == 200
    assert health_res.json() == {
        "status": "ok",
        "version": "test-sha",
        "environment": "test",
    }

    ready_res = await client.get("/ready")
    assert ready_res.status_code == 200
    body = ready_res.json()
    assert body["status"] == "ready"
    assert body["database"] == "ok"
    assert body["cache"]["status"] == "ok"


@pytest.mark.asyncio
async def test_ui_homepage_and_logo_render(client: AsyncClient) -> None:
    res = await client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]
    assert "LinkPulse" in res.text
    assert "/favicon.svg" in res.text

    for path in ("/favicon.svg", "/logo.svg"):
        logo_res = await client.get(path)
        assert logo_res.status_code == 200
        assert "image/svg+xml" in logo_res.headers["content-type"]
        assert "<svg" in logo_res.text


@pytest.mark.asyncio
async def test_ui_hides_footer_links_in_production(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            app_env="production",
            database_url=f"sqlite+aiosqlite:///{tmp_path / 'prod_ui.db'}",
        )
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac,
    ):
        res = await ac.get("/")
        assert res.status_code == 200
        assert 'href="/docs"' not in res.text
        assert 'href="/health"' not in res.text
        assert 'href="/ready"' not in res.text
        assert 'href="/metrics"' not in res.text


def test_async_database_url_normalization() -> None:
    settings = Settings(
        database_url="postgres://user:pass@ep-cool.neon.tech/neondb?sslmode=require&channel_binding=require"
    )
    assert (
        settings.async_database_url
        == "postgresql+asyncpg://user:pass@ep-cool.neon.tech/neondb?ssl=require"
    )
