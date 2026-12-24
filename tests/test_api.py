import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_create_and_list_links(client: AsyncClient) -> None:
    create_res = await client.post(
        "/api/links",
        json={"url": "https://fastapi.tiangolo.com/"},
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert len(created["code"]) == 7
    assert created["short_url"] == f"http://test/{created['code']}"
    assert created["target_url"] == "https://fastapi.tiangolo.com/"
    assert created["total_clicks"] == 0

    list_res = await client.get("/api/links")
    assert list_res.status_code == 200
    items = list_res.json()
    assert len(items) == 1
    assert items[0]["code"] == created["code"]


@pytest.mark.asyncio
async def test_custom_code_and_conflict(client: AsyncClient) -> None:
    first = await client.post(
        "/api/links",
        json={"url": "https://example.com/a", "custom_code": "my-demo"},
    )
    assert first.status_code == 201
    assert first.json()["code"] == "my-demo"

    duplicate = await client.post(
        "/api/links",
        json={"url": "https://example.com/b", "custom_code": "my-demo"},
    )
    assert duplicate.status_code == 409


@pytest.mark.asyncio
async def test_reserved_code_and_invalid_url_rejected(client: AsyncClient) -> None:
    reserved = await client.post(
        "/api/links",
        json={"url": "https://example.com", "custom_code": "health"},
    )
    assert reserved.status_code == 422

    invalid = await client.post(
        "/api/links",
        json={"url": "not-a-valid-url"},
    )
    assert invalid.status_code == 422


@pytest.mark.asyncio
async def test_delete_link(client: AsyncClient) -> None:
    reg = await client.post(
        "/api/auth/register",
        json={"email": "owner@example.com", "password": "strongpassword123"},
    )
    assert reg.status_code == 201

    await client.post(
        "/api/links",
        json={"url": "https://example.com/temp", "custom_code": "temp-link"},
    )

    del_res = await client.delete("/api/links/temp-link")
    assert del_res.status_code == 204

    stats_res = await client.get("/api/links/temp-link/stats")
    assert stats_res.status_code == 404
