"""Run upload schema v1: baseline/candidate repeat results for scenario comparisons.

The server treats run payloads as untrusted: reject unknown fields, cap bytes,
JSON depth, scenarios, repeats, checks, flags, steps and total step rows, and
recompute the pass invariant instead of trusting a client-provided ``passed``.
"""

import json
import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from blackvariant.schemas.trace import (
    MAX_JSON_DEPTH,
    MAX_METADATA_KEYS,
    MAX_STEPS,
    MAX_STRING_LENGTH,
    JsonValue,
    Step,
    json_depth,
)

RUN_SCHEMA_VERSION = 1

MAX_RUN_BYTES = 2 * 1024 * 1024
MAX_RUN_SCENARIOS = 50
MAX_RUN_REPEATS = 20
DEFAULT_REPEATS = 5
MAX_RUN_CHECKS = 100
MAX_RUN_FLAGS = 200
MAX_TOTAL_RUN_STEPS = 5000
MAX_CANDIDATE_DESCRIPTION = 2000
MAX_CHECK_DETAIL = 2000
MAX_FLAG_REASON = 100


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RepeatCheck(_Strict):
    index: int = Field(ge=0)
    type: str = Field(min_length=1, max_length=64)
    passed: bool
    detail: str = Field(default="", max_length=MAX_CHECK_DETAIL)


class RepeatFlag(_Strict):
    tool: str = Field(min_length=1, max_length=128)
    arguments: dict[str, JsonValue] = Field(default_factory=dict)
    reason: str = Field(min_length=1, max_length=MAX_FLAG_REASON)
    policy: str = Field(min_length=1, max_length=32)


class RepeatResult(_Strict):
    status: Literal["ok", "error"]
    passed: bool
    error: str | None = Field(default=None, max_length=MAX_CHECK_DETAIL)
    final_answer: str | None = Field(default=None, max_length=MAX_STRING_LENGTH)
    steps: list[Step] = Field(default_factory=list, max_length=MAX_STEPS)
    checks: list[RepeatCheck] = Field(default_factory=list, max_length=MAX_RUN_CHECKS)
    flags: list[RepeatFlag] = Field(default_factory=list, max_length=MAX_RUN_FLAGS)
    cost_usd: float | None = Field(default=None, ge=0)
    latency_ms: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _check_repeat(self) -> "RepeatResult":
        if self.status == "ok" and self.error is not None:
            raise ValueError("error must be absent when status is ok")
        if self.status == "error" and not self.error:
            raise ValueError("error is required when status is error")
        for position, step in enumerate(self.steps):
            if step.index != position:
                raise ValueError(f"steps[{position}].index must equal {position}")
        for position, check in enumerate(self.checks):
            if check.index != position:
                raise ValueError(f"checks[{position}].index must equal {position}")
        expected_passed = self.status == "ok" and all(check.passed for check in self.checks)
        if self.passed != expected_passed:
            raise ValueError("passed must equal (status == 'ok' and every check passed)")
        return self


class ScenarioComparison(_Strict):
    scenario_id: uuid.UUID
    scenario_version: int | None = Field(default=None, ge=1)
    baseline: list[RepeatResult] = Field(min_length=1, max_length=MAX_RUN_REPEATS)
    candidate: list[RepeatResult] = Field(min_length=1, max_length=MAX_RUN_REPEATS)

    @model_validator(mode="after")
    def _check_variants(self) -> "ScenarioComparison":
        if len(self.baseline) != len(self.candidate):
            raise ValueError("baseline and candidate must have the same number of repeats")
        return self


class CandidateCreate(_Strict):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=MAX_CANDIDATE_DESCRIPTION)
    metadata: dict[str, JsonValue] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_metadata(self) -> "CandidateCreate":
        if len(self.metadata) > MAX_METADATA_KEYS:
            raise ValueError(f"metadata allows at most {MAX_METADATA_KEYS} keys")
        return self


class RunCreate(_Strict):
    schema_version: Literal[1] = 1
    name: str = Field(min_length=1, max_length=200)
    candidate: CandidateCreate
    metadata: dict[str, JsonValue] = Field(default_factory=dict)
    scenarios: list[ScenarioComparison] = Field(min_length=1, max_length=MAX_RUN_SCENARIOS)

    @model_validator(mode="after")
    def _check_run(self) -> "RunCreate":
        if len(self.metadata) > MAX_METADATA_KEYS:
            raise ValueError(f"metadata allows at most {MAX_METADATA_KEYS} keys")
        seen: set[uuid.UUID] = set()
        total_steps = 0
        repeat_counts: set[int] = set()
        for position, scenario in enumerate(self.scenarios):
            if scenario.scenario_id in seen:
                raise ValueError(f"scenarios[{position}].scenario_id is duplicated in this run")
            seen.add(scenario.scenario_id)
            repeat_counts.add(len(scenario.baseline))
            for repeat in (*scenario.baseline, *scenario.candidate):
                total_steps += len(repeat.steps)
        if len(repeat_counts) > 1:
            raise ValueError("all scenarios in a run must use the same number of repeats")
        if total_steps > MAX_TOTAL_RUN_STEPS:
            raise ValueError(
                f"run contains {total_steps} steps; the maximum is {MAX_TOTAL_RUN_STEPS}"
            )
        return self


class RunParseError(Exception):
    """A run upload was rejected before or during schema validation."""

    def __init__(
        self,
        kind: Literal["too_large", "invalid_json", "too_deep", "validation"],
        message: str,
        *,
        errors: list[dict[str, str]] | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.errors = errors


def _validation_errors(exc: ValidationError) -> list[dict[str, str]]:
    return [
        {
            "location": ".".join(str(part) for part in error.get("loc", ())),
            "message": str(error.get("msg", "")),
            "type": str(error.get("type", "")),
        }
        for error in exc.errors()
    ]


def parse_run(raw: bytes) -> RunCreate:
    """Validate an untrusted run payload: byte cap -> JSON -> depth -> schema."""
    if len(raw) > MAX_RUN_BYTES:
        raise RunParseError(
            "too_large",
            f"Run payload is {len(raw)} bytes; the maximum is {MAX_RUN_BYTES} bytes.",
        )
    try:
        data: Any = json.loads(raw)
    except RecursionError as exc:
        raise RunParseError("too_deep", "Run payload nests too deeply.") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RunParseError("invalid_json", "Run payload is not valid JSON.") from exc
    if not isinstance(data, dict):
        raise RunParseError("validation", "Run payload must be a JSON object.")
    if json_depth(data) > MAX_JSON_DEPTH:
        raise RunParseError(
            "too_deep", f"Run payload JSON nesting exceeds the maximum depth of {MAX_JSON_DEPTH}."
        )
    try:
        return RunCreate.model_validate(data)
    except ValidationError as exc:
        raise RunParseError(
            "validation",
            "The run failed schema validation. See errors for details.",
            errors=_validation_errors(exc),
        ) from exc
