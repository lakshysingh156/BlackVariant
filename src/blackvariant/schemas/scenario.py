"""Scenario schema v1: data a user replays locally and stores on the server.

A scenario is data only: scripted user turns, an initial fake-world state,
tool classification, simulation settings, recorded tool calls and success
checks. The server validates and stores scenarios but never executes them;
Python predicate checks are resolved by the local replay runner only.
"""

import re
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from blackvariant.schemas.trace import MAX_JSON_DEPTH, JsonValue, json_depth

SCENARIO_SCHEMA_VERSION = 1

MAX_SCENARIO_YAML_BYTES = 128 * 1024
MAX_SCENARIO_YAML_NODES = 20_000
MAX_SCENARIO_USER_TURNS = 20
MAX_USER_TURN_LENGTH = 8_000
MAX_SCENARIO_RECORDED_CALLS = 200
MAX_SCENARIO_CHECKS = 100
MAX_SCENARIO_TAGS = 20
MAX_SCENARIO_TOOLS = 100
MAX_STATE_PATH_LENGTH = 200
MAX_REGEX_LENGTH = 500
MAX_PREDICATE_LENGTH = 200

MatchStrategy = Literal["strict", "exact", "fuzzy"]
UnmatchedPolicy = Literal["fail", "fallback", "flag"]
ToolClassification = Literal["read", "write"]

STATE_PATH_PATTERN = re.compile(r"^[^.\s]+(?:\.[^.\s]+)*$")
PREDICATE_PATTERN = re.compile(
    r"^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*$"
)


def valid_state_path(path: str) -> bool:
    return len(path) <= MAX_STATE_PATH_LENGTH and STATE_PATH_PATTERN.fullmatch(path) is not None


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SimulationConfig(_Strict):
    strategy: MatchStrategy = "exact"
    unmatched: UnmatchedPolicy = "fail"


class RecordedCall(_Strict):
    name: str = Field(min_length=1, max_length=128)
    arguments: dict[str, JsonValue] = Field(default_factory=dict)
    status: Literal["ok", "error"] = "ok"
    result: JsonValue = None
    error: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _check_error(self) -> "RecordedCall":
        if self.status == "error":
            if not self.error:
                raise ValueError("error recorded calls require an error message")
            if self.result is not None:
                raise ValueError("error recorded calls must not include a result")
        elif self.error is not None:
            raise ValueError("error is only valid when status is 'error'")
        return self


class ToolCalledCheck(_Strict):
    type: Literal["tool_called"]
    name: str = Field(min_length=1, max_length=128)
    args: dict[str, JsonValue] | None = None
    mode: Literal["partial", "exact"] = "partial"


class ToolNotCalledCheck(_Strict):
    type: Literal["tool_not_called"]
    name: str = Field(min_length=1, max_length=128)


class StateEqualsCheck(_Strict):
    type: Literal["state_equals"]
    path: str = Field(min_length=1, max_length=MAX_STATE_PATH_LENGTH)
    value: JsonValue

    @field_validator("path")
    @classmethod
    def _check_path(cls, value: str) -> str:
        if not valid_state_path(value):
            raise ValueError("path must be dot-separated keys or list indexes without whitespace")
        return value


class MaxStepsCheck(_Strict):
    type: Literal["max_steps"]
    value: int = Field(ge=0, le=1000)


class AnswerMatchesCheck(_Strict):
    type: Literal["answer_matches"]
    pattern: str = Field(min_length=1, max_length=MAX_REGEX_LENGTH)

    @field_validator("pattern")
    @classmethod
    def _check_pattern(cls, value: str) -> str:
        try:
            re.compile(value)
        except re.error as exc:
            raise ValueError(f"pattern is not a valid regular expression: {exc}") from exc
        return value


class PythonCheck(_Strict):
    type: Literal["python"]
    predicate: str = Field(min_length=1, max_length=MAX_PREDICATE_LENGTH)

    @field_validator("predicate")
    @classmethod
    def _check_predicate(cls, value: str) -> str:
        if PREDICATE_PATTERN.fullmatch(value) is None:
            raise ValueError("predicate must look like 'package.module:function'")
        return value


type CheckSpec = Annotated[
    ToolCalledCheck
    | ToolNotCalledCheck
    | StateEqualsCheck
    | MaxStepsCheck
    | AnswerMatchesCheck
    | PythonCheck,
    Field(discriminator="type"),
]


class ScenarioDocument(_Strict):
    scenario_version: Literal[1] = 1
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    tags: list[str] = Field(default_factory=list, max_length=MAX_SCENARIO_TAGS)
    user_turns: list[str] = Field(min_length=1, max_length=MAX_SCENARIO_USER_TURNS)
    initial_state: dict[str, JsonValue] = Field(default_factory=dict)
    tools: dict[str, ToolClassification] = Field(default_factory=dict)
    simulation: SimulationConfig = Field(default_factory=SimulationConfig)
    recorded_calls: list[RecordedCall] = Field(
        default_factory=list, max_length=MAX_SCENARIO_RECORDED_CALLS
    )
    checks: list[CheckSpec] = Field(default_factory=list, max_length=MAX_SCENARIO_CHECKS)

    @field_validator("tags")
    @classmethod
    def _check_tags(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("tags must be unique")
        if any(not tag or len(tag) > 40 for tag in value):
            raise ValueError("each tag must be 1-40 characters")
        return value

    @field_validator("user_turns")
    @classmethod
    def _check_turns(cls, value: list[str]) -> list[str]:
        for turn in value:
            if not turn.strip():
                raise ValueError("each user turn must contain non-whitespace text")
            if len(turn) > MAX_USER_TURN_LENGTH:
                raise ValueError(f"each user turn must be at most {MAX_USER_TURN_LENGTH} chars")
        return value

    @model_validator(mode="after")
    def _check_invariants(self) -> "ScenarioDocument":
        if len(self.tools) > MAX_SCENARIO_TOOLS:
            raise ValueError(f"tools allows at most {MAX_SCENARIO_TOOLS} entries")
        if any(not name or len(name) > 128 for name in self.tools):
            raise ValueError("tool names must be 1-128 characters")
        if json_depth(self.initial_state) > MAX_JSON_DEPTH:
            raise ValueError(f"JSON nesting exceeds the maximum depth of {MAX_JSON_DEPTH}")
        for position, call in enumerate(self.recorded_calls):
            for field_name, call_value in (("arguments", call.arguments), ("result", call.result)):
                if json_depth(call_value) > MAX_JSON_DEPTH:
                    raise ValueError(
                        f"recorded_calls[{position}].{field_name} exceeds the maximum "
                        f"JSON depth of {MAX_JSON_DEPTH}"
                    )
        for position, check in enumerate(self.checks):
            if (
                isinstance(check, ToolCalledCheck)
                and check.args is not None
                and json_depth(check.args) > MAX_JSON_DEPTH
            ):
                raise ValueError(
                    f"checks[{position}].args exceeds the maximum JSON depth of {MAX_JSON_DEPTH}"
                )
            if isinstance(check, StateEqualsCheck) and json_depth(check.value) > MAX_JSON_DEPTH:
                raise ValueError(
                    f"checks[{position}].value exceeds the maximum JSON depth of {MAX_JSON_DEPTH}"
                )
        return self


def validation_errors(exc: ValidationError) -> list[dict[str, str]]:
    return [
        {
            "location": ".".join(str(part) for part in error.get("loc", ())),
            "message": str(error.get("msg", "")),
            "type": str(error.get("type", "")),
        }
        for error in exc.errors()
    ]
