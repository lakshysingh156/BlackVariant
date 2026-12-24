"""Request and response models for the /v1 API."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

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


RoleOut = Literal["owner", "member", "viewer"]
ProviderName = Literal["anthropic", "openai"]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    name: str
    created_at: datetime


class ProjectAccessOut(BaseModel):
    project_id: uuid.UUID
    name: str
    slug: str
    role: RoleOut


class AuthMeResponse(BaseModel):
    user: UserOut
    projects: list[ProjectAccessOut]
    active_project_id: uuid.UUID | None
    role: RoleOut | None
    csrf_token: str


class PublicContextResponse(BaseModel):
    enabled: bool
    project: ProjectAccessOut | None
    role: RoleOut


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class LogoutResponse(BaseModel):
    ok: bool = True


class ProjectOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    kill_switch: bool
    monthly_budget_usd: float | None
    max_cost_per_run_usd: float | None
    retention_days: int | None
    max_concurrent_runs: int | None
    created_at: datetime
    updated_at: datetime


class ProjectSettingsOut(BaseModel):
    project: ProjectOut
    effective_retention_days: int
    effective_max_concurrent_runs: int
    month_to_date_spend_usd: float


class ProjectSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kill_switch: bool | None = None
    monthly_budget_usd: Decimal | None = Field(default=None, ge=0, le=1_000_000)
    max_cost_per_run_usd: Decimal | None = Field(default=None, ge=0, le=1_000_000)
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    max_concurrent_runs: int | None = Field(default=None, ge=1, le=1000)

    @model_validator(mode="after")
    def _kill_switch_not_null(self) -> "ProjectSettingsUpdate":
        if "kill_switch" in self.model_fields_set and self.kill_switch is None:
            raise ValueError("kill_switch must be true or false, not null")
        return self


class ProjectMemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    name: str
    role: RoleOut
    created_at: datetime


class ProjectMemberListResponse(BaseModel):
    items: list[ProjectMemberOut]


class ProjectMemberAddRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=320)
    role: RoleOut


class ProjectMemberUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: RoleOut


class AuditEventOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID | None
    actor_type: Literal["user", "api_key", "system"]
    actor_user_id: uuid.UUID | None
    actor_api_key_id: uuid.UUID | None
    action: str
    target_type: str | None
    target_id: str | None
    metadata: dict[str, JsonValue]
    request_id: str | None
    created_at: datetime


class AuditListResponse(BaseModel):
    items: list[AuditEventOut]
    next_cursor: str | None


class ProviderSecretUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=100)
    secret: str = Field(min_length=1, max_length=4096)


class ProviderSecretOut(BaseModel):
    provider: ProviderName
    label: str
    key_version: int
    created_at: datetime
    updated_at: datetime


class ProviderSecretListResponse(BaseModel):
    items: list[ProviderSecretOut]


class RetentionPurgeResponse(BaseModel):
    projects_scanned: int
    traces_deleted: int
    runs_deleted: int
    idempotency_keys_deleted: int
    audit_events_deleted: int
    sessions_deleted: int
