import base64

from tests.conftest import auth, new_hook


async def capture(client, hook, body=b"{}", path="", **kwargs) -> str:
    response = await client.post(f"/h/{hook['id']}{path}", content=body, **kwargs)
    assert response.status_code == 200
    return response.json()["id"]


async def test_list_is_newest_first_without_bodies(client):
    hook = await new_hook(client)
    first = await capture(client, hook, path="/one")
    second = await capture(client, hook, path="/two")
    response = await client.get(f"/api/hooks/{hook['id']}/requests", headers=auth(hook))
    assert response.status_code == 200
    items = response.json()["items"]
    assert [i["id"] for i in items] == [second, first]
    assert items[0]["path"] == "/two"
    assert "body_base64" not in items[0] and "headers" not in items[0]


async def test_list_returns_304_while_nothing_changed(client):
    hook = await new_hook(client)
    await capture(client, hook)
    url = f"/api/hooks/{hook['id']}/requests"
    first = await client.get(url, headers=auth(hook))
    etag = first.headers["etag"]
    same = await client.get(url, headers={**auth(hook), "If-None-Match": etag})
    assert same.status_code == 304
    await capture(client, hook)
    changed = await client.get(url, headers={**auth(hook), "If-None-Match": etag})
    assert changed.status_code == 200 and len(changed.json()["items"]) == 2


async def test_detail_has_headers_text_and_base64_body(client):
    hook = await new_hook(client)
    rid = await capture(client, hook, body=b'{"ok":true}', headers={"X-Test": "1"})
    response = await client.get(f"/api/hooks/{hook['id']}/requests/{rid}", headers=auth(hook))
    detail = response.json()
    assert detail["text"] == '{"ok":true}'
    assert base64.b64decode(detail["body_base64"]) == b'{"ok":true}'
    assert ["x-test", "1"] in detail["headers"]


async def test_binary_detail_has_null_text(client):
    hook = await new_hook(client)
    rid = await capture(client, hook, body=b"\xff\xfe\x00")
    detail = (
        await client.get(f"/api/hooks/{hook['id']}/requests/{rid}", headers=auth(hook))
    ).json()
    assert detail["text"] is None
    assert base64.b64decode(detail["body_base64"]) == b"\xff\xfe\x00"


async def test_requests_of_another_hook_are_not_reachable(client):
    hook = await new_hook(client)
    other = await new_hook(client)
    rid = await capture(client, other)
    url = f"/api/hooks/{hook['id']}/requests/{rid}"
    assert (await client.get(url, headers=auth(hook))).status_code == 404
    assert (await client.delete(url, headers=auth(hook))).status_code == 404
    assert (await client.get(url, headers=auth(other))).status_code == 401


async def test_delete_one_and_clear_all(client):
    hook = await new_hook(client)
    keep = await capture(client, hook)
    drop = await capture(client, hook)
    base = f"/api/hooks/{hook['id']}/requests"
    assert (await client.delete(f"{base}/{drop}", headers=auth(hook))).status_code == 204
    assert [i["id"] for i in (await client.get(base, headers=auth(hook))).json()["items"]] == [keep]
    assert (await client.delete(base, headers=auth(hook))).status_code == 204
    assert (await client.get(base, headers=auth(hook))).json()["items"] == []
