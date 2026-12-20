from app.db import _sessionmaker
from app.ratelimit import hit
from tests.conftest import TEST_DATABASE_URL, sql


async def test_hit_allows_up_to_the_limit_then_reports_wait(client):
    async with _sessionmaker(TEST_DATABASE_URL)() as session:
        assert await hit(session, "t", "k", 2, 60) is None
        assert await hit(session, "t", "k", 2, 60) is None
        wait = await hit(session, "t", "k", 2, 60)
        await session.commit()
    assert wait is not None and 1 <= wait <= 60


async def test_hit_drops_expired_rows_for_its_key(client):
    await sql(
        "INSERT INTO rate_events (scope, key, created_at) VALUES ('t', 'k', now() - interval '2 hours')"
    )
    await sql(
        "INSERT INTO rate_events (scope, key, created_at) VALUES ('t', 'other', now() - interval '2 hours')"
    )
    async with _sessionmaker(TEST_DATABASE_URL)() as session:
        assert await hit(session, "t", "k", 5, 60) is None
        await session.commit()
    rows = await sql("SELECT key FROM rate_events WHERE scope = 't' ORDER BY key")
    assert [r[0] for r in rows] == ["k", "other"]
