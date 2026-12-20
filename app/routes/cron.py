import hmac
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, status
from sqlalchemy import text

from app.db import SessionDep, SettingsDep

router = APIRouter(prefix="/api/cron", tags=["cron"], include_in_schema=False)


@router.get("/cleanup")
async def cleanup(
    session: SessionDep,
    settings: SettingsDep,
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, int]:
    """Daily Vercel cron: purge expired hooks (requests cascade) and spent rate-limit rows."""
    if not settings.cron_secret:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "CRON_SECRET is not configured")
    expected = f"Bearer {settings.cron_secret}".encode()
    if not hmac.compare_digest(expected, (authorization or "").encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unauthorized")
    hooks = await session.execute(text("DELETE FROM hooks WHERE expires_at <= now()"))
    events = await session.execute(
        text("DELETE FROM rate_events WHERE created_at < now() - interval '1 hour'")
    )
    await session.commit()
    return {"deleted_hooks": hooks.rowcount, "deleted_rate_events": events.rowcount}
