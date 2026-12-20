import httpx

from app.main import app
from app.replay import ReplayEnv, get_replay_env
from tests.conftest import auth, new_hook


def use_env(handler, mapping=None):
    seen: list[httpx.Request] = []

    async def resolve(host: str, port: int) -> list[str]:
        return (mapping or {"api.example.com": ["93.184.215.14"]})[host]

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    env = ReplayEnv(resolver=resolve, transport=httpx.MockTransport(record))
    app.dependency_overrides[get_replay_env] = lambda: env
    return seen


async def captured(client, hook) -> str:
    response = await client.post(
        f"/h/{hook['id']}/events",
        content=b'{"n":1}',
        headers={
            "Content-Type": "application/json",
            "X-Signature": "abc",
            "Proxy-Authorization": "Basic eDp5",
        },
    )
    return response.json()["id"]


async def test_replay_is_pinned_to_the_checked_ip_with_original_host_and_sni(client):
    seen = use_env(lambda r: httpx.Response(201, json={"got": True}, headers={"X-Reply": "1"}))
    hook = await new_hook(client)
    rid = await captured(client, hook)
    response = await client.post(
        f"/api/hooks/{hook['id']}/requests/{rid}/replay",
        json={"url": "https://api.example.com/in?x=1"},
        headers=auth(hook),
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == 201
    assert ["x-reply", "1"] in result["headers"]
    assert '"got"' in result["body_preview"] and result["truncated"] is False

    [sent] = seen
    assert sent.method == "POST"
    assert sent.url.host == "93.184.215.14"
    assert str(sent.url) == "https://93.184.215.14/in?x=1"  # httpx omits the default 443
    assert sent.headers["host"] == "api.example.com"
    assert sent.extensions["sni_hostname"] == "api.example.com"
    assert sent.headers["x-signature"] == "abc"
    assert sent.headers["x-hooklens-replay"] == rid
    assert "proxy-authorization" not in sent.headers
    assert sent.content == b'{"n":1}'


async def test_redirects_are_reported_not_followed(client):
    seen = use_env(lambda r: httpx.Response(302, headers={"Location": "http://169.254.169.254/"}))
    hook = await new_hook(client)
    rid = await captured(client, hook)
    response = await client.post(
        f"/api/hooks/{hook['id']}/requests/{rid}/replay",
        json={"url": "http://api.example.com/"},
        headers=auth(hook),
    )
    assert response.json()["status"] == 302
    assert len(seen) == 1


async def test_large_responses_are_truncated(client, configure):
    configure(replay_preview_bytes=10)
    use_env(lambda r: httpx.Response(200, content=b"x" * 50))
    hook = await new_hook(client)
    rid = await captured(client, hook)
    result = (
        await client.post(
            f"/api/hooks/{hook['id']}/requests/{rid}/replay",
            json={"url": "http://api.example.com/"},
            headers=auth(hook),
        )
    ).json()
    assert result["body_preview"] == "x" * 10 and result["truncated"] is True


async def test_blocked_target_is_400_and_nothing_is_sent(client):
    seen = use_env(
        lambda r: httpx.Response(200), mapping={"metadata.internal": ["169.254.169.254"]}
    )
    hook = await new_hook(client)
    rid = await captured(client, hook)
    response = await client.post(
        f"/api/hooks/{hook['id']}/requests/{rid}/replay",
        json={"url": "http://metadata.internal/latest/"},
        headers=auth(hook),
    )
    assert response.status_code == 400
    assert "169.254.169.254" in response.json()["detail"]
    assert seen == []


async def test_unreachable_target_is_502(client):
    def fail(request):
        raise httpx.ConnectError("refused", request=request)

    use_env(fail)
    hook = await new_hook(client)
    rid = await captured(client, hook)
    response = await client.post(
        f"/api/hooks/{hook['id']}/requests/{rid}/replay",
        json={"url": "http://api.example.com/"},
        headers=auth(hook),
    )
    assert response.status_code == 502


async def test_replays_are_rate_limited_per_hook(client, configure):
    configure(replays_per_minute=2)
    use_env(lambda r: httpx.Response(204))
    hook = await new_hook(client)
    rid = await captured(client, hook)
    url = f"/api/hooks/{hook['id']}/requests/{rid}/replay"
    for _ in range(2):
        assert (
            await client.post(url, json={"url": "http://api.example.com/"}, headers=auth(hook))
        ).status_code == 200
    limited = await client.post(url, json={"url": "http://api.example.com/"}, headers=auth(hook))
    assert limited.status_code == 429 and "retry-after" in limited.headers


async def test_replay_needs_the_hook_token(client):
    use_env(lambda r: httpx.Response(200))
    hook = await new_hook(client)
    rid = await captured(client, hook)
    response = await client.post(
        f"/api/hooks/{hook['id']}/requests/{rid}/replay", json={"url": "http://api.example.com/"}
    )
    assert response.status_code == 401
