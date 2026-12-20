"""Async SQLAlchemy engine and sessions.

Serverless functions can be frozen between requests, so pooled connections would go stale:
the engine uses NullPool and Neon's own PgBouncer does the pooling. Prepared-statement caching
is off because PgBouncer in transaction mode can route statements to another server connection.
"""

import uuid
from collections.abc import AsyncIterator
from functools import lru_cache
from typing import Annotated, Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import Depends
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.config import Settings, get_settings

_LIBPQ_ONLY = {"sslmode", "channel_binding"}


def normalize_db_url(url: str) -> tuple[str, dict[str, Any]]:
    """Turn a libpq-style URL (what Neon and Vercel hand out) into an asyncpg SQLAlchemy URL."""
    parts = urlsplit(url)
    scheme = parts.scheme
    if scheme in {"postgres", "postgresql"}:
        scheme = "postgresql+asyncpg"
    query = parse_qsl(parts.query, keep_blank_values=True)
    sslmode = next((v for k, v in query if k == "sslmode"), None)
    kept = [(k, v) for k, v in query if k not in _LIBPQ_ONLY]
    connect_args: dict[str, Any] = {
        "statement_cache_size": 0,
        "prepared_statement_name_func": lambda: f"__hl_{uuid.uuid4().hex}__",
        "timeout": 15,
        "command_timeout": 15,
    }
    if sslmode and sslmode not in {"disable", "allow"}:
        connect_args["ssl"] = sslmode
    return urlunsplit(
        (scheme, parts.netloc, parts.path, urlencode(kept), parts.fragment)
    ), connect_args


@lru_cache(maxsize=4)
def get_engine(database_url: str) -> AsyncEngine:
    url, connect_args = normalize_db_url(database_url)
    return create_async_engine(url, poolclass=NullPool, connect_args=connect_args)


@lru_cache(maxsize=4)
def _sessionmaker(database_url: str) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(database_url), expire_on_commit=False)


async def get_session(
    settings: Annotated[Settings, Depends(get_settings)],
) -> AsyncIterator[AsyncSession]:
    async with _sessionmaker(settings.database_url)() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
