import re

from tests.conftest import auth, new_hook, sql


async def test_create_hook_returns_capture_and_dashboard_urls(client):
    hook = await new_hook(client, name="GitHub test")
    assert re.fullmatch(r"[a-z0-9]{12}", hook["id"])
    assert hook["name"] == "GitHub test"
    assert hook["capture_url"] == f"https://hooklens.test/h/{hook['id']}"
    assert hook["dashboard_url"] == f"https://hooklens.test/d/{hook['id']}#t={hook['token']}"
    rows = await sql("SELECT token_hash FROM hooks WHERE id = :id", id=hook["id"])
    assert rows and rows[0][0] != hook["token"]


async def test_hook_expires_after_seven_days(client):
    hook = await new_hook(client)
    rows = await sql(
        "SELECT round(extract(epoch FROM expires_at - created_at)) FROM hooks WHERE id = :id",
        id=hook["id"],
    )
    assert rows[0][0] == 7 * 24 * 3600


async def test_name_longer_than_60_chars_is_rejected(client):
    response = await client.post("/api/hooks", json={"name": "x" * 61})
    assert response.status_code == 422


async def test_get_hook_needs_its_own_token(client):
    hook = await new_hook(client)
    other = await new_hook(client)
    url = f"/api/hooks/{hook['id']}"

    assert (await client.get(url)).status_code == 401
    assert (await client.get(url, headers={"Authorization": "Bearer nope"})).status_code == 401
    assert (await client.get(url, headers=auth(other))).status_code == 401

    ok = await client.get(url, headers=auth(hook))
    assert ok.status_code == 200
    body = ok.json()
    assert body["id"] == hook["id"]
    assert body["request_count"] == 0
    assert "token" not in body


async def test_delete_hook_removes_it_and_its_requests(client):
    hook = await new_hook(client)
    await client.post(f"/h/{hook['id']}", json={"a": 1})
    response = await client.delete(f"/api/hooks/{hook['id']}", headers=auth(hook))
    assert response.status_code == 204
    assert await sql("SELECT 1 FROM hooks WHERE id = :id", id=hook["id"]) == []
    assert await sql("SELECT 1 FROM requests WHERE hook_id = :id", id=hook["id"]) == []
    assert (await client.get(f"/api/hooks/{hook['id']}", headers=auth(hook))).status_code == 404


async def test_hook_creation_is_rate_limited_per_ip(client, configure):
    configure(hooks_per_ip_per_hour=2)
    await new_hook(client)
    await new_hook(client)
    response = await client.post("/api/hooks", json={})
    assert response.status_code == 429
    assert 1 <= int(response.headers["retry-after"]) <= 3600
    keys = await sql("SELECT DISTINCT key FROM rate_events WHERE scope = 'create_hook'")
    assert len(keys) == 1 and "203.0.113.7" not in keys[0][0]


async def test_active_hook_cap_returns_503(client, configure):
    configure(max_active_hooks=1)
    await new_hook(client)
    response = await client.post("/api/hooks", json={})
    assert response.status_code == 503


async def test_expired_hook_is_hidden_and_purged_on_next_create(client):
    hook = await new_hook(client)
    await sql(
        "UPDATE hooks SET expires_at = now() - interval '1 second' WHERE id = :id", id=hook["id"]
    )
    assert (await client.get(f"/api/hooks/{hook['id']}", headers=auth(hook))).status_code == 404
    assert (await client.post(f"/h/{hook['id']}", content=b"x")).status_code == 404
    await new_hook(client)
    assert await sql("SELECT 1 FROM hooks WHERE id = :id", id=hook["id"]) == []


async def test_urls_follow_the_forwarded_host_behind_the_proxy(client, configure):
    configure(public_base_url=None, trust_proxy_headers=True)
    response = await client.post(
        "/api/hooks",
        json={},
        headers={"X-Forwarded-Proto": "https", "X-Forwarded-Host": "hooklens-git-x.vercel.app"},
    )
    assert response.json()["capture_url"].startswith("https://hooklens-git-x.vercel.app/h/")
