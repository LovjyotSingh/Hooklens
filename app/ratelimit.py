"""Sliding-window rate limits stored in Postgres (serverless instances share no memory).

A transaction-scoped advisory lock on (scope, key) serializes concurrent hits for the same
key, so the limit is exact rather than "roughly N". The caller commits.
"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def hit(session: AsyncSession, scope: str, key: str, limit: int, window_s: int) -> int | None:
    """Record one hit. Returns None when allowed, else the seconds to wait (>= 1)."""
    params = {"scope": scope, "key": key, "window": window_s}
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:lock, 0))"), {"lock": f"{scope}:{key}"}
    )
    # Rows older than the window are spent: dropping them keeps the table at most `limit` per key.
    await session.execute(
        text(
            "DELETE FROM rate_events WHERE scope = :scope AND key = :key "
            "AND created_at <= clock_timestamp() - make_interval(secs => :window)"
        ),
        params,
    )
    count, retry = (
        await session.execute(
            text(
                "SELECT count(*), ceil(extract(epoch FROM min(created_at) "
                "+ make_interval(secs => :window) - clock_timestamp())) "
                "FROM rate_events WHERE scope = :scope AND key = :key "
                "AND created_at > clock_timestamp() - make_interval(secs => :window)"
            ),
            params,
        )
    ).one()
    if count >= limit:
        return max(1, int(retry or 1))
    await session.execute(
        text("INSERT INTO rate_events (scope, key) VALUES (:scope, :key)"),
        {"scope": scope, "key": key},
    )
    return None
