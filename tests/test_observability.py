from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.db import Base
from app.main import create_app
from app.observability import init_sentry


@pytest.mark.asyncio
async def test_request_id_generated_and_echoed(client: AsyncClient) -> None:
    auto_res = await client.get("/health")
    assert auto_res.status_code == 200
    assert "x-request-id" in auto_res.headers
    assert len(auto_res.headers["x-request-id"]) > 0

    custom_res = await client.get("/health", headers={"X-Request-ID": "trace-abc-123"})
    assert custom_res.headers["x-request-id"] == "trace-abc-123"


@pytest.mark.asyncio
async def test_metrics_endpoint_exposes_http_and_custom_metrics(client: AsyncClient) -> None:
    await client.post(
        "/api/links",
        json={"url": "https://example.com/metrics", "custom_code": "metric-1"},
    )
    await client.get("/metric-1", follow_redirects=False)
    await client.get("/metric-1", follow_redirects=False)
    await client.get("/missing-metric-code", follow_redirects=False)

    res = await client.get("/metrics")
    assert res.status_code == 200
    body = res.text
    assert "http_requests_total" in body
    assert 'linkpulse_links_created_total{type="custom"}' in body
    assert 'linkpulse_redirects_total{outcome="ok"}' in body
    assert 'linkpulse_redirects_total{outcome="not_found"}' in body
    assert "linkpulse_cache_lookups_total" in body


@pytest.mark.asyncio
async def test_metrics_token_protection(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'metrics_auth.db'}",
        metrics_token="secret-scrape-token",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            unauth = await ac.get("/metrics")
            assert unauth.status_code == 401

            wrong = await ac.get("/metrics", headers={"Authorization": "Bearer wrong"})
            assert wrong.status_code == 401

            ok = await ac.get("/metrics", headers={"Authorization": "Bearer secret-scrape-token"})
            assert ok.status_code == 200


@pytest.mark.asyncio
async def test_debug_error_endpoint_gated_by_setting(
    client: AsyncClient,
    tmp_path: Path,
) -> None:
    # Disabled by default in standard fixture
    disabled_res = await client.post("/api/debug/error")
    assert disabled_res.status_code == 404

    # Enabled explicitly for incident drills
    settings = Settings(
        app_env="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'debug.db'}",
        enable_debug_endpoints=True,
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            res = await ac.post("/api/debug/error")
            assert res.status_code == 500


def test_init_sentry_disabled_without_dsn() -> None:
    assert init_sentry(Settings(sentry_dsn=None)) is False
    assert init_sentry(Settings(sentry_dsn="")) is False


def test_init_sentry_enabled_with_dsn() -> None:
    import sentry_sdk

    try:
        enabled = init_sentry(
            Settings(
                app_env="production",
                app_version="abc1234",
                sentry_dsn="https://public@example.ingest.sentry.io/123",
                sentry_traces_sample_rate=0.1,
            )
        )
        assert enabled is True
    finally:
        sentry_sdk.init(dsn=None)
