from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import update

from app.models import Link


@pytest.mark.asyncio
async def test_redirect_cache_hit_miss_and_analytics(client: AsyncClient) -> None:
    await client.post(
        "/api/links",
        json={"url": "https://example.com/docs", "custom_code": "docs-1"},
    )

    first = await client.get(
        "/docs-1",
        headers={"referer": "https://github.com/hosamsemry", "user-agent": "pytest-agent"},
        follow_redirects=False,
    )
    assert first.status_code == 302
    assert first.headers["location"] == "https://example.com/docs"
    assert first.headers["x-cache"] == "MISS"

    second = await client.get(
        "/docs-1",
        headers={"referer": "https://github.com/hosamsemry"},
        follow_redirects=False,
    )
    assert second.status_code == 302
    assert second.headers["x-cache"] == "HIT"

    stats_res = await client.get("/api/links/docs-1/stats")
    assert stats_res.status_code == 200
    stats = stats_res.json()
    assert stats["total_clicks"] == 2
    assert stats["clicks_last_24h"] == 2
    assert stats["top_referrers"][0] == {"referrer": "https://github.com/hosamsemry", "count": 2}
    assert len(stats["recent_clicks"]) == 2


@pytest.mark.asyncio
async def test_delete_evicts_cache(client: AsyncClient) -> None:
    reg = await client.post(
        "/api/auth/register",
        json={"email": "cache-owner@example.com", "password": "strongpassword123"},
    )
    assert reg.status_code == 201

    await client.post(
        "/api/links",
        json={"url": "https://example.com/evict", "custom_code": "evict-me"},
    )

    # Populate cache
    warm = await client.get("/evict-me", follow_redirects=False)
    assert warm.status_code == 302

    # Delete and ensure cached entry is evicted
    del_res = await client.delete("/api/links/evict-me")
    assert del_res.status_code == 204

    after_del = await client.get("/evict-me", follow_redirects=False)
    assert after_del.status_code == 404


@pytest.mark.asyncio
async def test_expired_link_returns_410(client: AsyncClient) -> None:
    await client.post(
        "/api/links",
        json={
            "url": "https://example.com/old",
            "custom_code": "old-link",
            "expires_in_hours": 1,
        },
    )

    # Backdate expiration directly via the app's session factory
    app = client._transport.app  # type: ignore[attr-defined]
    async with app.state.session_factory() as session:
        await session.execute(
            update(Link)
            .where(Link.code == "old-link")
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=5))
        )
        await session.commit()

    res = await client.get("/old-link", follow_redirects=False)
    assert res.status_code == 410
