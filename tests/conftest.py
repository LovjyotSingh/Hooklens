import dataclasses
import os
from collections.abc import AsyncIterator, Callable

import httpx
import pytest
from sqlalchemy import text

from app.config import Settings, get_settings
from app.db import get_engine
from app.main import app
from app.models import Base

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:5433/hooklens_test"
)
CLIENT_IP = "203.0.113.7"
CRON_SECRET = "test-cron-secret-0123456789"


def base_settings() -> Settings:
    return Settings(
        database_url=TEST_DATABASE_URL,
        ip_hash_secret="test-ip-secret",
        cron_secret=CRON_SECRET,
        public_base_url="https://hooklens.test",
    )


@pytest.fixture(scope="session", autouse=True)
async def schema() -> AsyncIterator[None]:
    engine = get_engine(TEST_DATABASE_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest.fixture
def configure() -> Callable[..., Settings]:
    """Replace limits for one test: configure(captures_per_minute=2)."""
    current = {"settings": base_settings()}
    app.dependency_overrides[get_settings] = lambda: current["settings"]

    def apply(**changes: object) -> Settings:
        current["settings"] = dataclasses.replace(current["settings"], **changes)
        return current["settings"]

    return apply


@pytest.fixture
async def client(configure: Callable[..., Settings]) -> AsyncIterator[httpx.AsyncClient]:
    async with get_engine(TEST_DATABASE_URL).begin() as conn:
        await conn.execute(text("TRUNCATE hooks, requests, rate_events RESTART IDENTITY CASCADE"))
    transport = httpx.ASGITransport(app=app, client=(CLIENT_IP, 40000))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
    app.dependency_overrides.clear()


async def sql(query: str, **params: object) -> list[tuple]:
    """Run raw SQL against the test database (for asserting stored state)."""
    async with get_engine(TEST_DATABASE_URL).begin() as conn:
        result = await conn.execute(text(query), params)
        return list(result.fetchall()) if result.returns_rows else []


async def new_hook(client: httpx.AsyncClient, **body: object) -> dict:
    response = await client.post("/api/hooks", json=body or {})
    assert response.status_code == 201, response.text
    return response.json()


def auth(hook: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {hook['token']}"}
