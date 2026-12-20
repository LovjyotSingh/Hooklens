"""Runtime settings, read once from the environment. Every limit lives here so tests can shrink it."""

import hashlib
import os
from dataclasses import dataclass
from functools import lru_cache

LOCAL_DATABASE_URL = "postgresql://postgres:postgres@127.0.0.1:5433/hooklens"


@dataclass(frozen=True)
class Settings:
    database_url: str
    ip_hash_secret: str
    cron_secret: str | None = None
    public_base_url: str | None = None
    trust_proxy_headers: bool = False
    max_body_bytes: int = 1_048_576
    captures_per_minute: int = 60
    max_requests_per_hook: int = 100
    max_bytes_per_hook: int = 2_097_152
    replays_per_minute: int = 10
    hooks_per_ip_per_hour: int = 10
    max_active_hooks: int = 200
    hook_ttl_days: int = 7
    replay_timeout_s: float = 10.0
    replay_preview_bytes: int = 65_536


def _derive_ip_secret(database_url: str) -> str:
    # The database URL carries the DB password, so a key derived from it is server-only.
    # IP_HASH_SECRET overrides it when set.
    return hashlib.sha256(f"hooklens-ip-hash:{database_url}".encode()).hexdigest()


def load_settings() -> Settings:
    database_url = os.environ.get("DATABASE_URL") or LOCAL_DATABASE_URL
    on_vercel = os.environ.get("VERCEL") == "1"
    public_base_url = os.environ.get("PUBLIC_BASE_URL")
    production_host = os.environ.get("VERCEL_PROJECT_PRODUCTION_URL")
    if not public_base_url and os.environ.get("VERCEL_ENV") == "production" and production_host:
        public_base_url = f"https://{production_host}"
    return Settings(
        database_url=database_url,
        ip_hash_secret=os.environ.get("IP_HASH_SECRET") or _derive_ip_secret(database_url),
        cron_secret=os.environ.get("CRON_SECRET") or None,
        public_base_url=public_base_url,
        trust_proxy_headers=on_vercel,
    )


@lru_cache(maxsize=1)
def _cached() -> Settings:
    return load_settings()


def get_settings() -> Settings:
    """FastAPI dependency; tests replace it through app.dependency_overrides."""
    return _cached()
