import base64
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from sqlalchemy import delete, select

from app.db import SessionDep
from app.models import CapturedRequest
from app.routes.hooks import HookDep
from app.schemas import RequestDetail, RequestList, RequestSummary, VerifyIn, VerifyOut
from app.signatures import verify

router = APIRouter(prefix="/api/hooks/{hook_id}/requests", tags=["requests"])

_SUMMARY_COLUMNS = (
    CapturedRequest.id,
    CapturedRequest.method,
    CapturedRequest.path,
    CapturedRequest.query,
    CapturedRequest.content_type,
    CapturedRequest.body_size,
    CapturedRequest.ip,
    CapturedRequest.received_at,
)


async def load_request(request_id: uuid.UUID, hook: HookDep, session: SessionDep) -> CapturedRequest:
    captured = await session.scalar(
        select(CapturedRequest).where(
            CapturedRequest.id == request_id, CapturedRequest.hook_id == hook.id
        )
    )
    if captured is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found")
    return captured


CapturedDep = Annotated[CapturedRequest, Depends(load_request)]


@router.get("", response_model=RequestList)
async def list_requests(
    hook: HookDep,
    session: SessionDep,
    if_none_match: Annotated[str | None, Header()] = None,
) -> Response | RequestList:
    rows = (
        await session.execute(
            select(*_SUMMARY_COLUMNS)
            .where(CapturedRequest.hook_id == hook.id)
            .order_by(CapturedRequest.received_at.desc(), CapturedRequest.id.desc())
        )
    ).all()
    newest = rows[0].id.hex if rows else "none"
    etag = f'W/"{len(rows)}-{newest}"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if if_none_match == etag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    payload = RequestList(items=[RequestSummary.model_validate(row, from_attributes=True) for row in rows])
    return Response(payload.model_dump_json(), media_type="application/json", headers=headers)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def clear_requests(hook: HookDep, session: SessionDep) -> None:
    await session.execute(delete(CapturedRequest).where(CapturedRequest.hook_id == hook.id))
    await session.commit()


@router.get("/{request_id}")
async def get_request(captured: CapturedDep) -> RequestDetail:
    try:
        text: str | None = captured.body.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    return RequestDetail(
        id=captured.id,
        method=captured.method,
        path=captured.path,
        query=captured.query,
        content_type=captured.content_type,
        body_size=captured.body_size,
        ip=captured.ip,
        received_at=captured.received_at,
        headers=captured.headers,
        body_base64=base64.b64encode(captured.body).decode(),
        text=text,
    )


@router.delete("/{request_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_request(captured: CapturedDep, session: SessionDep) -> None:
    await session.execute(delete(CapturedRequest).where(CapturedRequest.id == captured.id))
    await session.commit()


@router.post("/{request_id}/verify")
async def verify_signature(captured: CapturedDep, body: VerifyIn) -> VerifyOut:
    """Check a provider signature. The secret is used for this call only: never stored or logged."""
    result = verify(body.provider, body.secret, captured.headers, captured.body, captured.received_at)
    return VerifyOut(
        valid=result.valid, reason=result.reason, header=result.header, age_seconds=result.age_seconds
    )
