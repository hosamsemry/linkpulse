import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_register_login_me_and_logout_flow(client: AsyncClient) -> None:
    # Unauthenticated /me returns 401
    assert (await client.get("/api/auth/me")).status_code == 401

    # Register
    reg = await client.post(
        "/api/auth/register",
        json={"email": "Alice@Example.com", "password": "supersecret123"},
    )
    assert reg.status_code == 201
    body = reg.json()
    assert body["user"]["email"] == "alice@example.com"
    assert body["access_token"]
    assert "linkpulse_session" in reg.cookies

    # Duplicate email returns 409
    dup = await client.post(
        "/api/auth/register",
        json={"email": "alice@example.com", "password": "anotherpassword"},
    )
    assert dup.status_code == 409

    # Authenticated /me via cookie
    me_res = await client.get("/api/auth/me")
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "alice@example.com"

    # Logout clears cookie
    assert (await client.post("/api/auth/logout")).status_code == 204
    assert (await client.get("/api/auth/me")).status_code == 401

    # Invalid password rejected
    bad_login = await client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "wrongpassword"},
    )
    assert bad_login.status_code == 401

    # Valid login + Bearer token works without cookie
    good_login = await client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "supersecret123"},
    )
    assert good_login.status_code == 200
    token = good_login.json()["access_token"]
    client.cookies.clear()

    bearer_me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert bearer_me.status_code == 200
    assert bearer_me.json()["email"] == "alice@example.com"

    # Auth Prometheus metrics recorded
    metrics = (await client.get("/metrics")).text
    assert 'linkpulse_auth_events_total{action="register",outcome="ok"}' in metrics
    assert 'linkpulse_auth_events_total{action="login",outcome="invalid"}' in metrics
    assert 'linkpulse_auth_events_total{action="login",outcome="ok"}' in metrics


@pytest.mark.asyncio
async def test_hybrid_link_ownership_and_isolation(client: AsyncClient) -> None:
    # 1. Anonymous visitor creates a public link
    pub = await client.post(
        "/api/links",
        json={"url": "https://example.com/public", "custom_code": "pub-1"},
    )
    assert pub.status_code == 201
    assert pub.json()["is_personal"] is False

    # Anonymous cannot delete public links
    assert (await client.delete("/api/links/pub-1")).status_code == 401

    # 2. User A registers and creates a private link
    reg_a = await client.post(
        "/api/auth/register",
        json={"email": "usera@example.com", "password": "password1234"},
    )
    token_a = reg_a.json()["access_token"]
    client.cookies.clear()

    priv_a = await client.post(
        "/api/links",
        json={"url": "https://example.com/private-a", "custom_code": "priv-a"},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert priv_a.status_code == 201
    assert priv_a.json()["is_personal"] is True

    # 3. User B registers
    reg_b = await client.post(
        "/api/auth/register",
        json={"email": "userb@example.com", "password": "password1234"},
    )
    token_b = reg_b.json()["access_token"]
    client.cookies.clear()

    # Listing isolation: anonymous sees only pub-1, User A sees only priv-a, User B sees none
    anon_codes = [item["code"] for item in (await client.get("/api/links")).json()]
    assert anon_codes == ["pub-1"]

    user_a_codes = [
        item["code"]
        for item in (
            await client.get("/api/links", headers={"Authorization": f"Bearer {token_a}"})
        ).json()
    ]
    assert user_a_codes == ["priv-a"]

    user_b_codes = [
        item["code"]
        for item in (
            await client.get("/api/links", headers={"Authorization": f"Bearer {token_b}"})
        ).json()
    ]
    assert user_b_codes == []

    # Redirects remain public for everyone
    redir = await client.get("/priv-a", follow_redirects=False)
    assert redir.status_code == 302

    # Private stats: 401 for anonymous, 403 for User B, 200 for User A
    assert (await client.get("/api/links/priv-a/stats")).status_code == 401
    assert (
        await client.get(
            "/api/links/priv-a/stats",
            headers={"Authorization": f"Bearer {token_b}"},
        )
    ).status_code == 403
    assert (
        await client.get(
            "/api/links/priv-a/stats",
            headers={"Authorization": f"Bearer {token_a}"},
        )
    ).status_code == 200

    # Delete ownership: User B cannot delete User A's link or public link; User A can delete priv-a
    assert (
        await client.delete(
            "/api/links/priv-a",
            headers={"Authorization": f"Bearer {token_b}"},
        )
    ).status_code == 403
    assert (
        await client.delete(
            "/api/links/pub-1",
            headers={"Authorization": f"Bearer {token_a}"},
        )
    ).status_code == 403
    assert (
        await client.delete(
            "/api/links/priv-a",
            headers={"Authorization": f"Bearer {token_a}"},
        )
    ).status_code == 204
