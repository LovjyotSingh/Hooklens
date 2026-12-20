import json

from tests.conftest import new_hook, sql


async def stored(hook_id: str) -> list[tuple]:
    return await sql(
        "SELECT method, path, query, headers, body, body_size, content_type, ip FROM requests "
        "WHERE hook_id = :id ORDER BY received_at",
        id=hook_id,
    )


async def test_json_post_is_stored_with_path_query_headers_and_ip(client):
    hook = await new_hook(client)
    response = await client.post(
        f"/h/{hook['id']}/github/events?delivery=1&x=a%20b",
        json={"action": "opened"},
        headers={"X-GitHub-Event": "pull_request"},
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.headers["access-control-allow-origin"] == "*"

    [(method, path, query, headers, body, size, ctype, ip)] = await stored(hook["id"])
    assert method == "POST"
    assert path == "/github/events"
    assert query == "delivery=1&x=a%20b"
    assert ["x-github-event", "pull_request"] in headers
    assert json.loads(body) == {"action": "opened"}
    assert size == len(body)
    assert ctype == "application/json"
    assert ip == "203.0.113.7"


async def test_unknown_or_malformed_hook_is_404(client):
    assert (await client.post("/h/aaaaaaaaaaaa", content=b"x")).status_code == 404
    assert (await client.post("/h/NOT-AN-ID", content=b"x")).status_code == 404


async def test_body_over_limit_is_413_and_not_stored(client, configure):
    configure(max_body_bytes=100)
    hook = await new_hook(client)
    assert (await client.post(f"/h/{hook['id']}", content=b"a" * 100)).status_code == 200
    assert (await client.post(f"/h/{hook['id']}", content=b"a" * 101)).status_code == 413

    async def chunks():
        for _ in range(3):
            yield b"b" * 40

    # No Content-Length (chunked upload): the cap is enforced while streaming.
    assert (await client.post(f"/h/{hook['id']}", content=chunks())).status_code == 413
    assert len(await stored(hook["id"])) == 1


async def test_captures_are_rate_limited_per_hook(client, configure):
    configure(captures_per_minute=3)
    hook = await new_hook(client)
    for _ in range(3):
        assert (await client.post(f"/h/{hook['id']}", content=b"x")).status_code == 200
    limited = await client.post(f"/h/{hook['id']}", content=b"x")
    assert limited.status_code == 429
    assert 1 <= int(limited.headers["retry-after"]) <= 60
    assert len(await stored(hook["id"])) == 3


async def test_only_the_latest_requests_are_kept(client, configure):
    configure(max_requests_per_hook=3)
    hook = await new_hook(client)
    for i in range(5):
        await client.post(f"/h/{hook['id']}", content=str(i).encode())
    assert [row[4] for row in await stored(hook["id"])] == [b"2", b"3", b"4"]


async def test_stored_bytes_per_hook_are_capped(client, configure):
    configure(max_bytes_per_hook=250)
    hook = await new_hook(client)
    for i in range(3):
        await client.post(f"/h/{hook['id']}", content=str(i).encode() * 100)
    assert [row[4][:1] for row in await stored(hook["id"])] == [b"1", b"2"]


async def test_binary_body_is_stored_byte_exact(client):
    hook = await new_hook(client)
    payload = bytes(range(256)) + b"\x1f\x8b\x08\x00"
    await client.post(
        f"/h/{hook['id']}", content=payload, headers={"Content-Type": "application/octet-stream"}
    )
    assert (await stored(hook["id"]))[0][4] == payload


async def test_repeated_headers_are_kept_in_order(client):
    hook = await new_hook(client)
    await client.post(f"/h/{hook['id']}", headers=[("X-Test", "one"), ("X-Test", "two")])
    headers = (await stored(hook["id"]))[0][3]
    assert [v for k, v in headers if k == "x-test"] == ["one", "two"]


async def test_empty_post_head_and_get_are_captured(client):
    hook = await new_hook(client)
    assert (await client.post(f"/h/{hook['id']}")).status_code == 200
    head = await client.head(f"/h/{hook['id']}")
    assert head.status_code == 200 and head.content == b""
    assert (await client.get(f"/h/{hook['id']}/ping")).status_code == 200
    assert [(r[0], r[5]) for r in await stored(hook["id"])] == [
        ("POST", 0),
        ("HEAD", 0),
        ("GET", 0),
    ]


async def test_cors_preflight_is_answered_but_not_stored(client):
    hook = await new_hook(client)
    response = await client.options(
        f"/h/{hook['id']}",
        headers={
            "Origin": "https://example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-signature",
        },
    )
    assert response.status_code == 204
    assert response.headers["access-control-allow-origin"] == "*"
    assert response.headers["access-control-allow-headers"] == "content-type,x-signature"
    assert await stored(hook["id"]) == []
    plain_options = await client.options(f"/h/{hook['id']}")
    assert plain_options.status_code == 200
    assert len(await stored(hook["id"])) == 1


async def test_long_query_string_is_stored(client):
    hook = await new_hook(client)
    query = "q=" + "z" * 2000
    await client.get(f"/h/{hook['id']}?{query}")
    assert (await stored(hook["id"]))[0][2] == query


async def test_platform_headers_are_not_stored(client):
    hook = await new_hook(client)
    await client.post(
        f"/h/{hook['id']}", headers={"x-vercel-oidc-token": "secret", "x-forwarded-for": "1.1.1.1"}
    )
    names = [k for k, _ in (await stored(hook["id"]))[0][3]]
    assert "x-vercel-oidc-token" not in names and "x-forwarded-for" not in names


async def test_rate_limit_holds_when_byte_trimming_removes_rows(client, configure):
    configure(captures_per_minute=3, max_bytes_per_hook=150)
    hook = await new_hook(client)
    for _ in range(3):
        assert (await client.post(f"/h/{hook['id']}", content=b"z" * 100)).status_code == 200
    assert len(await stored(hook["id"])) == 1
    assert (await client.post(f"/h/{hook['id']}", content=b"z" * 100)).status_code == 429


async def test_deleting_requests_does_not_reset_the_rate_limit(client, configure):
    configure(captures_per_minute=2)
    hook = await new_hook(client)
    for _ in range(2):
        await client.post(f"/h/{hook['id']}", content=b"x")
    await client.delete(
        f"/api/hooks/{hook['id']}/requests", headers={"Authorization": f"Bearer {hook['token']}"}
    )
    assert (await client.post(f"/h/{hook['id']}", content=b"x")).status_code == 429
