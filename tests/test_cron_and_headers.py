from tests.conftest import CRON_SECRET, new_hook, sql


async def test_cleanup_needs_the_cron_secret(client, configure):
    assert (await client.get("/api/cron/cleanup")).status_code == 401
    wrong = await client.get("/api/cron/cleanup", headers={"Authorization": "Bearer nope"})
    assert wrong.status_code == 401
    configure(cron_secret=None)
    unset = await client.get("/api/cron/cleanup", headers={"Authorization": "Bearer "})
    assert unset.status_code == 503


async def test_cleanup_deletes_expired_hooks_and_old_rate_events(client):
    live = await new_hook(client)
    dead = await new_hook(client)
    await client.post(f"/h/{dead['id']}", content=b"x")
    await sql(
        "UPDATE hooks SET expires_at = now() - interval '1 minute' WHERE id = :id", id=dead["id"]
    )
    await sql("UPDATE rate_events SET created_at = now() - interval '2 hours' WHERE id = 1")

    response = await client.get(
        "/api/cron/cleanup", headers={"Authorization": f"Bearer {CRON_SECRET}"}
    )
    assert response.status_code == 200
    assert response.json() == {"deleted_hooks": 1, "deleted_rate_events": 1}
    assert [r[0] for r in await sql("SELECT id FROM hooks")] == [live["id"]]
    assert await sql("SELECT 1 FROM requests") == []


async def test_security_headers_on_api_and_capture_responses(client):
    hook = await new_hook(client)
    for response in (await client.get("/api/health"), await client.post(f"/h/{hook['id']}")):
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["referrer-policy"] == "no-referrer"
        csp = response.headers["content-security-policy"]
        assert "default-src 'self'" in csp and "object-src 'none'" in csp
        assert "frame-ancestors 'self' https://lovjyotsingh.github.io" in csp


async def test_api_docs_get_a_csp_that_lets_swagger_load(client):
    response = await client.get("/api/docs")
    assert response.status_code == 200
    assert "https://cdn.jsdelivr.net" in response.headers["content-security-policy"]


async def test_health_reports_database_state(client):
    response = await client.get("/api/health")
    assert response.json() == {"ok": True, "database": True}
