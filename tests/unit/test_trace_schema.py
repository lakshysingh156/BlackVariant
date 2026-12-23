import json
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from blackvariant.schemas.trace import (
    MAX_JSON_DEPTH,
    MAX_STEPS,
    MAX_TRACE_BYTES,
    TraceCreate,
    TraceParseError,
    json_depth,
    parse_trace,
)
from tests.factories import make_trace_payload


def _parse(payload: dict[str, Any]) -> TraceCreate:
    return parse_trace(json.dumps(payload).encode("utf-8"))


def test_valid_trace_parses() -> None:
    trace = _parse(make_trace_payload())
    assert trace.schema_version == 1
    assert trace.agent.name == "refund-agent"
    assert len(trace.steps) == 3
    assert trace.steps[0].type == "model_call"
    assert trace.steps[1].type == "tool_call"
    assert trace.final_answer == "Refunded $49.99 (USD) for order ORD-1001."


def test_empty_steps_allowed() -> None:
    trace = _parse(make_trace_payload(steps=[]))
    assert trace.steps == []


@pytest.mark.parametrize("version", [0, 2, "1", None])
def test_unknown_schema_version_rejected(version: Any) -> None:
    with pytest.raises(TraceParseError) as excinfo:
        _parse(make_trace_payload(schema_version=version))
    assert excinfo.value.kind == "validation"


def test_unknown_top_level_field_rejected() -> None:
    payload = make_trace_payload()
    payload["unexpected"] = True
    with pytest.raises(TraceParseError) as excinfo:
        _parse(payload)
    assert any("unexpected" in error["location"] for error in excinfo.value.errors or [])


def test_unknown_step_type_rejected() -> None:
    payload = make_trace_payload()
    payload["steps"][0]["type"] = "database_query"
    with pytest.raises(TraceParseError) as excinfo:
        _parse(payload)
    assert excinfo.value.kind == "validation"


def test_step_indices_must_be_sequential() -> None:
    payload = make_trace_payload()
    payload["steps"][2]["index"] = 5
    with pytest.raises(TraceParseError) as excinfo:
        _parse(payload)
    assert excinfo.value.kind == "validation"
    assert any("index" in (error["message"] or "") for error in excinfo.value.errors or [])


def test_end_before_start_rejected() -> None:
    payload = make_trace_payload()
    payload["ended_at"] = "2026-11-30T00:00:00+00:00"
    with pytest.raises(TraceParseError):
        _parse(payload)


def test_tool_message_requires_tool_call_id() -> None:
    payload = make_trace_payload()
    payload["steps"][2]["messages"][2] = {"role": "tool", "content": "{}"}
    with pytest.raises(TraceParseError) as excinfo:
        _parse(payload)
    assert any("tool_call_id" in (error["message"] or "") for error in excinfo.value.errors or [])


def test_tool_calls_only_on_assistant_messages() -> None:
    payload = make_trace_payload()
    payload["steps"][2]["messages"][0] = {
        "role": "user",
        "content": "hi",
        "tool_calls": [{"id": "c1", "name": "get_order", "arguments": {}}],
    }
    with pytest.raises(TraceParseError):
        _parse(payload)


def test_model_call_response_must_be_assistant() -> None:
    payload = make_trace_payload()
    payload["steps"][0]["response"] = {"role": "user", "content": "nope"}
    with pytest.raises(TraceParseError):
        _parse(payload)


def test_error_tool_step_requires_error_message() -> None:
    payload = make_trace_payload()
    payload["steps"][1]["status"] = "error"
    with pytest.raises(TraceParseError):
        _parse(payload)


def test_negative_usage_rejected() -> None:
    payload = make_trace_payload()
    payload["steps"][0]["usage"]["input_tokens"] = -1
    with pytest.raises(TraceParseError):
        _parse(payload)


def test_duplicate_tags_rejected() -> None:
    with pytest.raises(TraceParseError):
        _parse(make_trace_payload(tags=["a", "a"]))


def test_too_many_steps_rejected() -> None:
    payload = make_trace_payload()
    step = payload["steps"][1]
    payload["steps"] = [{**step, "index": position} for position in range(MAX_STEPS + 1)]
    with pytest.raises(TraceParseError):
        _parse(payload)


def test_oversized_payload_is_too_large() -> None:
    raw = b'{"schema_version": 1, "padding": "' + b"x" * (MAX_TRACE_BYTES + 1) + b'"}'
    with pytest.raises(TraceParseError) as excinfo:
        parse_trace(raw)
    assert excinfo.value.kind == "too_large"


def test_invalid_json_is_rejected() -> None:
    with pytest.raises(TraceParseError) as excinfo:
        parse_trace(b"{not json")
    assert excinfo.value.kind == "invalid_json"


def test_non_object_json_is_rejected() -> None:
    with pytest.raises(TraceParseError) as excinfo:
        parse_trace(b"[1, 2, 3]")
    assert excinfo.value.kind == "validation"


def test_excessive_json_depth_is_rejected() -> None:
    nested: Any = "leaf"
    for _ in range(MAX_JSON_DEPTH + 1):
        nested = {"n": nested}
    payload = make_trace_payload(metadata={"deep": nested})
    with pytest.raises(TraceParseError) as excinfo:
        parse_trace(json.dumps(payload).encode("utf-8"))
    assert excinfo.value.kind == "too_deep"


def test_depth_within_limit_is_accepted() -> None:
    nested: Any = "leaf"
    for _ in range(4):
        nested = {"n": nested}
    trace = _parse(make_trace_payload(metadata={"deep": nested}))
    assert trace.metadata["deep"] == nested


def test_pathologically_deep_json_does_not_crash() -> None:
    raw = b'{"a":' * 5000 + b"1" + b"}" * 5000
    with pytest.raises(TraceParseError) as excinfo:
        parse_trace(raw)
    assert excinfo.value.kind in ("too_deep", "too_large")


def test_pydantic_model_validates_directly() -> None:
    with pytest.raises(ValidationError):
        TraceCreate.model_validate({"schema_version": 1})


@given(st.integers(min_value=0, max_value=40))
def test_json_depth_matches_recursive_definition(depth: int) -> None:
    value: Any = 1
    for _ in range(depth):
        value = [value]
    assert json_depth(value) == depth


@given(st.binary(max_size=2048))
def test_parse_trace_never_crashes_on_arbitrary_bytes(raw: bytes) -> None:
    try:
        result = parse_trace(raw)
    except TraceParseError:
        return
    assert result.schema_version == 1
