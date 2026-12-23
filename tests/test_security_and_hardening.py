from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.db import Base
from app.main import create_app


@pytest.mark.asyncio
async def test_security_headers_present(client: AsyncClient) -> None:
    res = await client.get("/health")
    assert res.status_code == 200
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "geolocation=()" in res.headers["permissions-policy"]


@pytest.mark.asyncio
async def test_blocks_self_redirect_and_private_urls(client: AsyncClient) -> None:
    blocked_urls = [
        "http://test/some-code",
        "http://localhost:8000/admin",
        "http://127.0.0.1/secret",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
    ]
    for url in blocked_urls:
        res = await client.post("/api/links", json={"url": url})
        assert res.status_code == 422, f"Expected 422 for {url}, got {res.status_code}"


@pytest.mark.asyncio
async def test_write_rate_limiting_returns_429_and_retry_after(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        base_url="http://test",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'rl.db'}",
        rate_limit_enabled=True,
        rate_limit_write_max=2,
        rate_limit_window_seconds=60,
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            r1 = await ac.post("/api/links", json={"url": "https://example.com/1"})
            r2 = await ac.post("/api/links", json={"url": "https://example.com/2"})
            r3 = await ac.post("/api/links", json={"url": "https://example.com/3"})

            assert r1.status_code == 201
            assert r2.status_code == 201
            assert r3.status_code == 429
            assert int(r3.headers["retry-after"]) >= 1

            metrics = (await ac.get("/metrics")).text
            assert 'linkpulse_rate_limited_total{action="create_link"}' in metrics


@pytest.mark.asyncio
async def test_unhandled_500_returns_json_with_request_id(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'err.db'}",
        enable_debug_endpoints=True,
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            res = await ac.post(
                "/api/debug/error",
                headers={"X-Request-ID": "incident-req-99"},
            )
            assert res.status_code == 500
            assert res.headers["x-request-id"] == "incident-req-99"
            body = res.json()
            assert body == {
                "detail": "Internal server error",
                "request_id": "incident-req-99",
            }
