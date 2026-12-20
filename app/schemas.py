import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl


class HookCreate(BaseModel):
    name: str | None = Field(default=None, max_length=60)


class HookCreated(BaseModel):
    id: str
    name: str | None
    token: str
    capture_url: str
    dashboard_url: str
    created_at: datetime
    expires_at: datetime


class HookInfo(BaseModel):
    id: str
    name: str | None
    capture_url: str
    created_at: datetime
    expires_at: datetime
    last_request_at: datetime | None
    request_count: int


class RequestSummary(BaseModel):
    id: uuid.UUID
    method: str
    path: str
    query: str
    content_type: str | None
    body_size: int
    ip: str | None
    received_at: datetime


class RequestList(BaseModel):
    items: list[RequestSummary]


class RequestDetail(RequestSummary):
    headers: list[list[str]]
    body_base64: str
    text: str | None = Field(
        description="The body as UTF-8 text, or null when it is not valid UTF-8."
    )


Provider = Literal["github", "stripe", "slack", "shopify"]


class VerifyIn(BaseModel):
    provider: Provider
    secret: str = Field(min_length=1, max_length=512)


class VerifyOut(BaseModel):
    valid: bool
    reason: str
    header: str
    age_seconds: int | None = None


class ReplayIn(BaseModel):
    url: HttpUrl


class ReplayOut(BaseModel):
    status: int
    duration_ms: int
    headers: list[list[str]]
    body_preview: str
    truncated: bool
