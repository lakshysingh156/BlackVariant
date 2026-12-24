"""Build a scenario draft from a recorded trace.

The trace supplies the scripted user turns and the recorded tool calls. Tool
classifications default to ``write`` for every observed tool (the conservative
choice) and can be overridden; initial fake-world state and success checks come
from the caller because they are not recorded in a trace.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import ValidationError

from blackvariant.schemas.scenario import (
    MAX_SCENARIO_USER_TURNS,
    MAX_USER_TURN_LENGTH,
    CheckSpec,
    RecordedCall,
    ScenarioDocument,
    ToolClassification,
)
from blackvariant.schemas.trace import (
    JsonValue,
    ModelCallStep,
    ToolCallStep,
    TraceCreate,
)


class ScenarioBuildError(ValueError):
    """A trace cannot be turned into a scenario draft as requested."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _trace_document(trace: TraceCreate | Mapping[str, Any]) -> TraceCreate:
    if isinstance(trace, TraceCreate):
        return trace
    try:
        return TraceCreate.model_validate(dict(trace))
    except ValidationError as exc:
        raise ScenarioBuildError(
            f"Trace is not a valid trace document: {exc}", code="invalid_trace"
        ) from exc


def _user_turns(trace: TraceCreate) -> list[str]:
    turns: list[str] = []
    for step in trace.steps:
        if isinstance(step, ModelCallStep):
            contents = [
                message.content
                for message in step.messages
                if message.role == "user" and message.content
            ]
            if len(contents) > len(turns):
                turns = contents
    if not turns:
        raise ScenarioBuildError(
            "Trace has no user messages; a scenario needs at least one scripted user turn.",
            code="no_user_turns",
        )
    if len(turns) > MAX_SCENARIO_USER_TURNS:
        raise ScenarioBuildError(
            f"Trace has {len(turns)} user turns; a scenario allows at most "
            f"{MAX_SCENARIO_USER_TURNS}.",
            code="too_many_turns",
        )
    if any(len(turn) > MAX_USER_TURN_LENGTH for turn in turns):
        raise ScenarioBuildError(
            f"A trace user turn is longer than {MAX_USER_TURN_LENGTH} characters.",
            code="turn_too_long",
        )
    return turns


def _recorded_calls(trace: TraceCreate) -> list[RecordedCall]:
    calls: list[RecordedCall] = []
    for step in trace.steps:
        if isinstance(step, ToolCallStep):
            calls.append(
                RecordedCall(
                    name=step.name,
                    arguments=step.arguments,
                    status=step.status,
                    result=step.result if step.status == "ok" else None,
                    error=step.error if step.status == "error" else None,
                )
            )
    return calls


def scenario_from_trace(
    trace: TraceCreate | Mapping[str, Any],
    *,
    name: str | None = None,
    description: str | None = None,
    tags: Sequence[str] | None = None,
    initial_state: Mapping[str, JsonValue] | None = None,
    tools: Mapping[str, ToolClassification] | None = None,
    checks: Sequence[CheckSpec | Mapping[str, Any]] | None = None,
) -> ScenarioDocument:
    """Return a scenario draft built from ``trace`` with optional curation overrides."""
    document = _trace_document(trace)
    turns = _user_turns(document)
    calls = _recorded_calls(document)
    observed = dict.fromkeys(call.name for call in calls)
    classifications: dict[str, ToolClassification] = dict.fromkeys(observed, "write")
    if tools is not None:
        classifications.update(tools)

    payload: dict[str, Any] = {
        "name": name if name is not None else document.name,
        "description": description,
        "tags": list(tags) if tags is not None else list(document.tags),
        "user_turns": turns,
        "initial_state": dict(initial_state) if initial_state is not None else {},
        "tools": classifications,
        "recorded_calls": [call.model_dump(mode="json") for call in calls],
        "checks": [
            dict(check) if isinstance(check, Mapping) else check.model_dump(mode="python")
            for check in (checks or [])
        ],
    }
    return ScenarioDocument.model_validate(payload)
