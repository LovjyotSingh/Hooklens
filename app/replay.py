"""Send a captured request again, to a target that ssrf.check_target already approved."""

import asyncio
import time
from dataclasses import dataclass, field
from urllib.parse import urlunsplit

import httpx

from app.models import CapturedRequest
from app.ssrf import Resolver, Target, system_resolver

# Hop-by-hop and framing headers belong to the original connection, not the request.
_DROP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
    "accept-encoding",
}


@dataclass(frozen=True)
class ReplayEnv:
    resolver: Resolver = system_resolver
    transport: httpx.AsyncBaseTransport | None = field(default=None)


def get_replay_env() -> ReplayEnv:
    """FastAPI dependency; tests swap in a fake resolver and transport."""
    return ReplayEnv()


@dataclass(frozen=True)
class ReplayResult:
    status: int
    duration_ms: int
    headers: list[list[str]]
    body_preview: str
    truncated: bool


async def replay(
    captured: CapturedRequest,
    target: Target,
    *,
    timeout_s: float,
    preview_bytes: int,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ReplayResult:
    ip_host = f"[{target.ip}]" if ":" in target.ip else target.ip
    # Connect to the vetted IP; keep the real name for the Host header and TLS (SNI + cert check).
    url = urlunsplit((target.scheme, f"{ip_host}:{target.port}", target.path, target.query, ""))
    host_header = target.host if target.default_port else f"{target.host}:{target.port}"
    headers = [(k, v) for k, v in captured.headers if k.lower() not in _DROP]
    headers += [("host", host_header), ("x-hooklens-replay", str(captured.id))]

    started = time.perf_counter()
    async with (
        asyncio.timeout(timeout_s),
        httpx.AsyncClient(
            transport=transport,
            follow_redirects=False,
            timeout=httpx.Timeout(timeout_s),
            trust_env=False,
        ) as client,
    ):
        request = client.build_request(
            captured.method,
            url,
            headers=headers,
            content=captured.body,
            extensions={"sni_hostname": target.host},
        )
        response = await client.send(request, stream=True)
        body = bytearray()
        try:
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > preview_bytes:
                    break
        finally:
            await response.aclose()
    duration_ms = round((time.perf_counter() - started) * 1000)

    return ReplayResult(
        status=response.status_code,
        duration_ms=duration_ms,
        headers=[[k, v] for k, v in response.headers.multi_items()],
        body_preview=bytes(body[:preview_bytes]).decode("utf-8", errors="replace"),
        truncated=len(body) > preview_bytes,
    )
