"""Response models for the /v1 API."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class TraceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    schema_version: int
    name: str
    agent_name: str
    agent_version: str | None
    model_provider: str | None
    model_name: str | None
    status: str
    step_count: int
    size_bytes: int
    final_answer: str | None
    started_at: datetime
    ended_at: datetime | None
    created_at: datetime
    updated_at: datetime


class TraceDetail(TraceSummary):
    trace: dict[str, Any]


class TraceListResponse(BaseModel):
    items: list[TraceSummary]
    next_cursor: str | None


class ApiKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    key_prefix: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class ApiKeyListResponse(BaseModel):
    items: list[ApiKeyOut]
