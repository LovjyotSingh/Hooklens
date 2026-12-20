from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import delete, func, select, text

from app.db import SessionDep, SettingsDep
from app.models import CapturedRequest, Hook
from app.ratelimit import hit
from app.schemas import HookCreate, HookCreated, HookInfo
from app.security import client_ip, hash_ip, hash_token, new_hook_id, new_token, token_matches

router = APIRouter(prefix="/api/hooks", tags=["hooks"])


def base_url(request: Request, settings: SettingsDep) -> str:
    if settings.public_base_url:
        return settings.public_base_url
    if settings.trust_proxy_headers:  # preview deployments: Vercel's edge sets these
        host = request.headers.get("x-forwarded-host") or request.headers.get("host")
        if host:
            return f"{request.headers.get('x-forwarded-proto', 'https')}://{host}"
    return str(request.base_url).rstrip("/")


async def require_hook(
    hook_id: str,
    session: SessionDep,
    authorization: Annotated[str | None, Header()] = None,
) -> Hook:
    """The path's hook, if it exists and is live, and only with its own Bearer token."""
    hook = await session.scalar(
        select(Hook).where(Hook.id == hook_id, Hook.expires_at > func.now())
    )
    if hook is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Hook not found or expired")
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token or not token_matches(token.strip(), hook.token_hash):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Missing or invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return hook


HookDep = Annotated[Hook, Depends(require_hook)]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_hook(
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    body: HookCreate | None = None,
) -> HookCreated:
    # Lazy purge keeps storage bounded even if the daily cron never runs.
    await session.execute(
        text(
            "DELETE FROM hooks WHERE id IN "
            "(SELECT id FROM hooks WHERE expires_at <= now() LIMIT 50)"
        )
    )
    ip_key = hash_ip(client_ip(request, settings.trust_proxy_headers), settings.ip_hash_secret)
    retry = await hit(session, "create_hook", ip_key, settings.hooks_per_ip_per_hour, 3600)
    if retry is not None:
        await session.commit()
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Too many hooks created from this address. Try again in {retry} s.",
            headers={"Retry-After": str(retry)},
        )
    active = await session.scalar(
        select(func.count()).select_from(Hook).where(Hook.expires_at > func.now())
    )
    if (active or 0) >= settings.max_active_hooks:
        await session.rollback()
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Hooklens is at capacity. Try again later."
        )

    token = new_token()
    hook = Hook(
        id=new_hook_id(),
        name=(body.name.strip() or None) if body and body.name else None,
        token_hash=hash_token(token),
        expires_at=func.now() + timedelta(days=settings.hook_ttl_days),
    )
    session.add(hook)
    await session.commit()
    await session.refresh(hook)
    base = base_url(request, settings)
    response.headers["Cache-Control"] = "no-store"
    return HookCreated(
        id=hook.id,
        name=hook.name,
        token=token,
        capture_url=f"{base}/h/{hook.id}",
        dashboard_url=f"{base}/d/{hook.id}#t={token}",
        created_at=hook.created_at,
        expires_at=hook.expires_at,
    )


@router.get("/{hook_id}")
async def get_hook(
    hook: HookDep, request: Request, session: SessionDep, settings: SettingsDep
) -> HookInfo:
    count = await session.scalar(
        select(func.count()).select_from(CapturedRequest).where(CapturedRequest.hook_id == hook.id)
    )
    return HookInfo(
        id=hook.id,
        name=hook.name,
        capture_url=f"{base_url(request, settings)}/h/{hook.id}",
        created_at=hook.created_at,
        expires_at=hook.expires_at,
        last_request_at=hook.last_request_at,
        request_count=count or 0,
    )


@router.delete("/{hook_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_hook(hook: HookDep, session: SessionDep) -> None:
    await session.execute(delete(Hook).where(Hook.id == hook.id))
    await session.commit()
