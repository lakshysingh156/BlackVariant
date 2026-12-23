"""Request and response models for the /v1 API."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from blackvariant.compare.verdict import Verdict as VerdictKind
from blackvariant.schemas.run import RepeatCheck, RepeatFlag
from blackvariant.schemas.scenario import (
    MAX_SCENARIO_CHECKS,
    MAX_SCENARIO_TAGS,
    MAX_SCENARIO_YAML_BYTES,
    CheckSpec,
    ToolClassification,
)
from blackvariant.schemas.trace import JsonValue, Step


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


class ScenarioValidationIssue(BaseModel):
    location: str
    message: str
    type: str


class ScenarioValidationSummary(BaseModel):
    name: str
    description: str | None
    tags: list[str]
    user_turns: int
    checks: int
    recorded_calls: int
    read_tools: list[str]
    write_tools: list[str]


class ScenarioValidationResponse(BaseModel):
    valid: bool
    kind: Literal["ok", "too_large", "invalid_yaml", "too_deep", "validation"]
    message: str | None = None
    errors: list[ScenarioValidationIssue] = Field(default_factory=list)
    summary: ScenarioValidationSummary | None = None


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


class RunItemDetailOut(BaseModel):
    repeat_index: int
    status: Literal["ok", "error"]
    passed: bool
    error: str | None
    final_answer: str | None
    step_count: int
    check_count: int
    cost_usd: float | None
    latency_ms: float | None
    checks: list[RepeatCheck]
    flags: list[RepeatFlag]
    steps: list[Step]


class RunScenarioComparison(BaseModel):
    run: RunSummary
    verdict: VerdictOut
    baseline: list[RunItemDetailOut]
    candidate: list[RunItemDetailOut]


class VerdictTotals(BaseModel):
    pass_count: int
    regression_count: int
    flaky_count: int
    improved_count: int


class TrendPointOut(BaseModel):
    verdict_id: uuid.UUID
    run_id: uuid.UUID
    run_name: str
    candidate_name: str
    scenario_id: uuid.UUID
    scenario_name: str
    scenario_version: int
    verdict: VerdictKind
    blocks_release: bool
    quarantined: bool
    repeats: int
    baseline_passed: int
    candidate_passed: int
    baseline_pass_rate: float
    candidate_pass_rate: float
    flakiness_score: float
    noise_margin: float
    reason: str
    created_at: datetime


class ScenarioTrendsResponse(BaseModel):
    scenario: ScenarioSummary
    totals: VerdictTotals
    total: int
    items: list[TrendPointOut]
    next_cursor: str | None


class ScenarioTrendSummary(BaseModel):
    scenario: ScenarioSummary
    latest_at: datetime
    total: int
    totals: VerdictTotals
    latest: TrendPointOut
    recent: list[TrendPointOut]


class TrendListResponse(BaseModel):
    items: list[ScenarioTrendSummary]
    next_cursor: str | None
