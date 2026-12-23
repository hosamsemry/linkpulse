import pytest
from httpx import AsyncClient

from app.config import Settings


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
async def test_ui_homepage_renders(client: AsyncClient) -> None:
    res = await client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]
    assert "LinkPulse" in res.text


def test_async_database_url_normalization() -> None:
    settings = Settings(
        database_url="postgres://user:pass@ep-cool.neon.tech/neondb?sslmode=require&channel_binding=require"
    )
    assert (
        settings.async_database_url
        == "postgresql+asyncpg://user:pass@ep-cool.neon.tech/neondb?ssl=require"
    )
