"""The public capture endpoint: /h/<hook id>[/any/path], any method."""

import re

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.db import SessionDep, SettingsDep
from app.models import CapturedRequest
from app.security import client_ip, filter_headers

router = APIRouter(tags=["capture"])

METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
_HOOK_ID = re.compile(r"[a-z0-9]{12}")
_CORS = {"Access-Control-Allow-Origin": "*"}

# Keep the newest requests of a hook until either the count or the byte budget is exceeded.
_TRIM = text(
    """
    DELETE FROM requests WHERE id IN (
        SELECT id FROM (
            SELECT id,
                   row_number() OVER w AS position,
                   sum(body_size) OVER w AS running_bytes
            FROM requests WHERE hook_id = :hook_id
            WINDOW w AS (ORDER BY received_at DESC, id DESC)
        ) ranked
        WHERE position > :max_requests OR running_bytes > :max_bytes
    )
    """
)


async def read_capped(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"Body over {limit} bytes")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"Body over {limit} bytes")
    return bytes(body)


@router.api_route("/h/{hook_id}", methods=METHODS, include_in_schema=False)
@router.api_route("/h/{hook_id}/{rest:path}", methods=METHODS, include_in_schema=False)
async def capture(
    hook_id: str, request: Request, session: SessionDep, settings: SettingsDep, rest: str = ""
) -> Response:
    if request.method == "OPTIONS" and "access-control-request-method" in request.headers:
        return Response(
            status_code=status.HTTP_204_NO_CONTENT,
            headers={
                **_CORS,
                "Access-Control-Allow-Methods": ", ".join(METHODS),
                "Access-Control-Allow-Headers": request.headers.get(
                    "access-control-request-headers", "*"
                ),
                "Access-Control-Max-Age": "600",
            },
        )
    if not _HOOK_ID.fullmatch(hook_id):
        return JSONResponse({"detail": "Hook not found or expired"}, 404, headers=_CORS)

    body = await read_capped(request, settings.max_body_bytes)

    # Row lock: captures for one hook run one at a time, so the per-minute limit is exact.
    found = await session.execute(
        text("SELECT id FROM hooks WHERE id = :id AND expires_at > now() FOR UPDATE"),
        {"id": hook_id},
    )
    if found.first() is None:
        return JSONResponse({"detail": "Hook not found or expired"}, 404, headers=_CORS)

    recent, retry = (
        await session.execute(
            text(
                "SELECT count(*), ceil(extract(epoch FROM min(received_at) "
                "+ interval '60 seconds' - clock_timestamp())) FROM requests "
                "WHERE hook_id = :id AND received_at > clock_timestamp() - interval '60 seconds'"
            ),
            {"id": hook_id},
        )
    ).one()
    if recent >= settings.captures_per_minute:
        await session.rollback()
        wait = str(max(1, int(retry or 1)))
        return JSONResponse(
            {"detail": "Too many requests for this hook. Slow down."},
            429,
            headers={**_CORS, "Retry-After": wait},
        )

    captured = CapturedRequest(
        hook_id=hook_id,
        method=request.method,
        path="/" + rest,
        query=request.url.query,
        headers=filter_headers(request.headers.raw),
        body=body,
        body_size=len(body),
        content_type=request.headers.get("content-type"),
        ip=client_ip(request, settings.trust_proxy_headers)[:45],
    )
    session.add(captured)
    await session.flush()
    await session.execute(
        _TRIM,
        {
            "hook_id": hook_id,
            "max_requests": settings.max_requests_per_hook,
            "max_bytes": settings.max_bytes_per_hook,
        },
    )
    await session.execute(
        text("UPDATE hooks SET last_request_at = clock_timestamp() WHERE id = :id"), {"id": hook_id}
    )
    await session.commit()

    if request.method == "HEAD":
        return Response(status_code=200, headers=_CORS)
    return JSONResponse({"ok": True, "id": str(captured.id)}, headers=_CORS)
