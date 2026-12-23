"""Trace schema v1: the wire format the SDK records and the API accepts.

One trace is a single agent run: an ordered list of steps, where each step is
either a model call (provider, model, params, messages sent, response, usage)
or a tool call (name, arguments, result, status). Everything is JSON.

Untrusted input rules: reject unknown fields, cap the serialized size, the
JSON nesting depth, the step count and individual string lengths.
"""

import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

SCHEMA_VERSION = 1

MAX_TRACE_BYTES = 256 * 1024
MAX_JSON_DEPTH = 32
MAX_STEPS = 200
MAX_MESSAGES = 200
MAX_STRING_LENGTH = 65_536
MAX_METADATA_KEYS = 50
MAX_TAGS = 20

type JsonValue = str | int | float | bool | list[JsonValue] | dict[str, JsonValue] | None

_CONTENT_MAX = MAX_STRING_LENGTH


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AgentInfo(_Strict):
    name: str = Field(min_length=1, max_length=100)
    version: str | None = Field(default=None, max_length=40)


class Usage(_Strict):
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    cost_usd: float | None = Field(default=None, ge=0)


class ToolCallRequest(_Strict):
    id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=128)
    arguments: dict[str, JsonValue] = Field(default_factory=dict)


class Message(_Strict):
    role: Literal["system", "user", "assistant", "tool"]
    content: str | None = Field(default=None, max_length=_CONTENT_MAX)
    tool_calls: list[ToolCallRequest] = Field(default_factory=list, max_length=64)
    tool_call_id: str | None = Field(default=None, max_length=128)
    name: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def _check_roles(self) -> "Message":
        if self.tool_calls and self.role != "assistant":
            raise ValueError("tool_calls is only valid on assistant messages")
        if self.role == "tool" and not self.tool_call_id:
            raise ValueError("tool messages require tool_call_id")
        if self.role != "tool" and self.tool_call_id is not None:
            raise ValueError("tool_call_id is only valid on tool messages")
        return self


class ModelCallStep(_Strict):
    type: Literal["model_call"]
    index: int = Field(ge=0)
    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=128)
    params: dict[str, JsonValue] = Field(default_factory=dict)
    messages: list[Message] = Field(max_length=MAX_MESSAGES)
    response: Message
    usage: Usage | None = None
    latency_ms: float | None = Field(default=None, ge=0)
    started_at: datetime | None = None

    @model_validator(mode="after")
    def _check_response_role(self) -> "ModelCallStep":
        if self.response.role != "assistant":
            raise ValueError("model_call response must be an assistant message")
        return self


class ToolCallStep(_Strict):
    type: Literal["tool_call"]
    index: int = Field(ge=0)
    tool_call_id: str | None = Field(default=None, max_length=128)
    name: str = Field(min_length=1, max_length=128)
    arguments: dict[str, JsonValue] = Field(default_factory=dict)
    result: JsonValue = None
    status: Literal["ok", "error"] = "ok"
    error: str | None = Field(default=None, max_length=2000)
    duration_ms: float | None = Field(default=None, ge=0)
    started_at: datetime | None = None

    @model_validator(mode="after")
    def _check_error(self) -> "ToolCallStep":
        if self.status == "error" and self.error is None:
            raise ValueError("error steps require an error message")
        return self


Step = ModelCallStep | ToolCallStep


def json_depth(value: object) -> int:
    """Nesting depth of a JSON-like value, computed iteratively."""
    deepest = 0
    stack: list[tuple[object, int]] = [(value, 0)]
    while stack:
        current, depth = stack.pop()
        if isinstance(current, dict):
            deepest = max(deepest, depth + 1)
            stack.extend((item, depth + 1) for item in current.values())
        elif isinstance(current, list):
            deepest = max(deepest, depth + 1)
            stack.extend((item, depth + 1) for item in current)
    return deepest


class TraceCreate(_Strict):
    schema_version: Literal[1] = 1
    name: str = Field(min_length=1, max_length=200)
    agent: AgentInfo
    status: Literal["ok", "error"] = "ok"
    error: str | None = Field(default=None, max_length=2000)
    tags: list[str] = Field(default_factory=list, max_length=MAX_TAGS)
    metadata: dict[str, JsonValue] = Field(default_factory=dict)
    steps: list[Step] = Field(default_factory=list, max_length=MAX_STEPS)
    final_answer: str | None = Field(default=None, max_length=_CONTENT_MAX)
    started_at: datetime
    ended_at: datetime | None = None

    @model_validator(mode="after")
    def _check_invariants(self) -> "TraceCreate":
        if self.ended_at is not None and self.ended_at < self.started_at:
            raise ValueError("ended_at must not be before started_at")
        for position, step in enumerate(self.steps):
            if step.index != position:
                raise ValueError(f"steps[{position}].index must equal {position}")
        if len(self.metadata) > MAX_METADATA_KEYS:
            raise ValueError(f"metadata allows at most {MAX_METADATA_KEYS} keys")
        if len(set(self.tags)) != len(self.tags):
            raise ValueError("tags must be unique")
        if any(not tag or len(tag) > 40 for tag in self.tags):
            raise ValueError("each tag must be 1-40 characters")
        return self


class TraceParseError(Exception):
    """A trace payload was rejected before or during schema validation."""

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


def parse_trace(raw: bytes) -> TraceCreate:
    """Validate an untrusted trace payload: byte cap -> JSON -> depth -> schema."""
    if len(raw) > MAX_TRACE_BYTES:
        raise TraceParseError(
            "too_large",
            f"Trace payload is {len(raw)} bytes; the maximum is {MAX_TRACE_BYTES} bytes.",
        )
    try:
        data: Any = json.loads(raw)
    except RecursionError as exc:
        raise TraceParseError("too_deep", "Trace payload nests too deeply.") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TraceParseError("invalid_json", "Trace payload is not valid JSON.") from exc
    if not isinstance(data, dict):
        raise TraceParseError("validation", "Trace payload must be a JSON object.")
    if json_depth(data) > MAX_JSON_DEPTH:
        raise TraceParseError(
            "too_deep", f"Trace JSON nesting exceeds the maximum depth of {MAX_JSON_DEPTH}."
        )
    try:
        return TraceCreate.model_validate(data)
    except ValidationError as exc:
        raise TraceParseError(
            "validation",
            "The trace failed schema validation. See errors for details.",
            errors=_validation_errors(exc),
        ) from exc
