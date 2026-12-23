"""Request and response models for the /v1 API."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from blackvariant.compare.verdict import Verdict as VerdictKind
from blackvariant.schemas.scenario import (
    MAX_SCENARIO_CHECKS,
    MAX_SCENARIO_TAGS,
    MAX_SCENARIO_YAML_BYTES,
    CheckSpec,
    ToolClassification,
)
from blackvariant.schemas.trace import JsonValue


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


class ScenarioYamlRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    yaml: str = Field(min_length=1, max_length=MAX_SCENARIO_YAML_BYTES)


class ScenarioFromTraceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trace_id: uuid.UUID
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    tags: list[str] | None = Field(default=None, max_length=MAX_SCENARIO_TAGS)
    initial_state: dict[str, JsonValue] | None = None
    tools: dict[str, ToolClassification] | None = None
    checks: list[CheckSpec] | None = Field(default=None, max_length=MAX_SCENARIO_CHECKS)


class ScenarioSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    description: str | None
    tags: list[str]
    latest_version: int
    created_at: datetime
    updated_at: datetime


class ScenarioVersionMeta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version: int
    schema_version: int
    source_trace_id: uuid.UUID | None
    created_at: datetime


class ScenarioVersionDetail(ScenarioVersionMeta):
    scenario_id: uuid.UUID
    yaml: str
    scenario: dict[str, Any]


class ScenarioDetail(ScenarioSummary):
    version: ScenarioVersionDetail


class ScenarioListResponse(BaseModel):
    items: list[ScenarioSummary]
    next_cursor: str | None


class ScenarioVersionListResponse(BaseModel):
    items: list[ScenarioVersionMeta]


class CandidateOut(BaseModel):
    name: str
    description: str | None
    metadata: dict[str, JsonValue]


class VerdictOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    scenario_id: uuid.UUID
    scenario_name: str
    scenario_version: int
    verdict: VerdictKind
    repeats: int
    baseline_passed: int
    candidate_passed: int
    baseline_pass_rate: float
    candidate_pass_rate: float
    flakiness_score: float
    noise_margin: float
    reason: str
    created_at: datetime
    updated_at: datetime


class RunSummary(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    verdict: VerdictKind
    blocks_release: bool
    scenario_count: int
    repeats: int
    pass_count: int
    regression_count: int
    flaky_count: int
    improved_count: int
    candidate: CandidateOut
    metadata: dict[str, JsonValue]
    created_at: datetime
    updated_at: datetime


class RunDetail(RunSummary):
    verdicts: list[VerdictOut]


class RunListResponse(BaseModel):
    items: list[RunSummary]
    next_cursor: str | None
