"""Tokens, keyed hashes and request hygiene."""

import hashlib
import hmac
import secrets
import string

from starlette.requests import Request

_ID_ALPHABET = string.ascii_lowercase + string.digits
_ID_LENGTH = 12

# Added by the hosting platform, not by the webhook sender. Stripped before storage so a hook
# owner never sees platform internals (Vercel can attach an OIDC token header to requests).
_PLATFORM_PREFIXES = ("x-vercel-", "x-forwarded-")
_PLATFORM_HEADERS = {"x-real-ip", "forwarded", "x-matched-path"}


def new_hook_id() -> str:
    return "".join(secrets.choice(_ID_ALPHABET) for _ in range(_ID_LENGTH))


def new_token() -> str:
    """256 bits of randomness, URL-safe."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def token_matches(token: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_token(token), stored_hash)


def hash_ip(ip: str, secret: str) -> str:
    return hmac.new(secret.encode(), ip.encode(), hashlib.sha256).hexdigest()


def client_ip(request: Request, trust_proxy: bool) -> str:
    """The caller's IP. Proxy headers are only trusted behind Vercel, which overwrites them."""
    if trust_proxy:
        real = request.headers.get("x-real-ip")
        if real:
            return real.strip()
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def filter_headers(raw: list[tuple[bytes, bytes]]) -> list[list[str]]:
    kept: list[list[str]] = []
    for name_bytes, value_bytes in raw:
        name = name_bytes.decode("latin-1").lower()
        if name.startswith(_PLATFORM_PREFIXES) or name in _PLATFORM_HEADERS:
            continue
        kept.append([name, value_bytes.decode("latin-1")])
    return kept
