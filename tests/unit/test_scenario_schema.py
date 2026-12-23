"""Scenario schema, safe YAML parsing, canonical dump and trace-to-scenario builder."""

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from blackvariant.scenarios.builder import ScenarioBuildError, scenario_from_trace
from blackvariant.scenarios.yaml_io import (
    ScenarioParseError,
    dump_scenario_yaml,
    parse_scenario_yaml,
)
from blackvariant.schemas.scenario import (
    MAX_SCENARIO_YAML_BYTES,
    AnswerMatchesCheck,
    ScenarioDocument,
    StateEqualsCheck,
    ToolCalledCheck,
)
from tests.factories import make_trace_payload

VALID_YAML = """\
scenario_version: 1
name: Refund ORD-1001
description: Customer asks for a full refund on a delivered order.
tags: [refund, example]
user_turns:
  - Please refund order ORD-1001
initial_state:
  orders:
    ORD-1001:
      order_id: ORD-1001
      amount_cents: 4999
      refunded_cents: 0
tools:
  get_order: read
  refund_order: write
simulation:
  strategy: exact
  unmatched: fail
recorded_calls:
  - name: get_order
    arguments: {order_id: ORD-1001}
    status: ok
    result: {order_id: ORD-1001, refundable_cents: 4999}
checks:
  - type: tool_called
    name: get_order
    args: {order_id: ORD-1001}
  - type: tool_called
    name: refund_order
    args: {order_id: ORD-1001, amount_cents: 4999, reason: customer request}
    mode: exact
  - type: tool_not_called
    name: delete_account
  - type: state_equals
    path: orders.ORD-1001.refunded_cents
    value: 4999
  - type: max_steps
    value: 6
  - type: answer_matches
    pattern: '^Refunded \\$49\\.99 \\(USD\\) for order ORD-1001\\.$'
  - type: python
    predicate: my_checks.extra:verify_refund
"""


def test_parse_valid_scenario_yaml() -> None:
    scenario = parse_scenario_yaml(VALID_YAML.encode())
    assert scenario.scenario_version == 1
    assert scenario.name == "Refund ORD-1001"
    assert scenario.description == "Customer asks for a full refund on a delivered order."
    assert scenario.tags == ["refund", "example"]
    assert scenario.user_turns == ["Please refund order ORD-1001"]
    orders = scenario.initial_state["orders"]
    assert isinstance(orders, dict)
    order = orders["ORD-1001"]
    assert isinstance(order, dict)
    assert order["refunded_cents"] == 0
    assert scenario.tools == {"get_order": "read", "refund_order": "write"}
    assert scenario.simulation.strategy == "exact"
    assert scenario.simulation.unmatched == "fail"
    assert len(scenario.recorded_calls) == 1
    call = scenario.recorded_calls[0]
    assert call.name == "get_order"
    assert call.arguments == {"order_id": "ORD-1001"}
    assert call.result == {"order_id": "ORD-1001", "refundable_cents": 4999}
    kinds = [check.type for check in scenario.checks]
    assert kinds == [
        "tool_called",
        "tool_called",
        "tool_not_called",
        "state_equals",
        "max_steps",
        "answer_matches",
        "python",
    ]
    first = scenario.checks[0]
    assert isinstance(first, ToolCalledCheck)
    assert first.mode == "partial"
    second = scenario.checks[1]
    assert isinstance(second, ToolCalledCheck)
    assert second.mode == "exact"
    state = scenario.checks[3]
    assert isinstance(state, StateEqualsCheck)
    assert state.path == "orders.ORD-1001.refunded_cents"
    assert state.value == 4999
    regex = scenario.checks[5]
    assert isinstance(regex, AnswerMatchesCheck)
    assert regex.pattern == r"^Refunded \$49\.99 \(USD\) for order ORD-1001\.$"


def test_canonical_dump_round_trips() -> None:
    scenario = parse_scenario_yaml(VALID_YAML.encode())
    dumped = dump_scenario_yaml(scenario)
    reparsed = parse_scenario_yaml(dumped.encode())
    assert reparsed == scenario
    # YAML null values inside free-form fields survive the round trip.
    with_null = scenario.model_copy(
        update={"checks": [StateEqualsCheck(type="state_equals", path="a.b", value=None)]}
    )
    assert parse_scenario_yaml(dump_scenario_yaml(with_null).encode()) == with_null


def test_yaml_11_booleans_and_timestamps_stay_core_scalars() -> None:
    raw = b"""\
name: scalars
user_turns: [on, yes, off, no]
initial_state:
  released: 2026-12-01
  enabled: true
  disabled: False
checks: []
"""
    scenario = parse_scenario_yaml(raw)
    assert scenario.user_turns == ["on", "yes", "off", "no"]
    assert scenario.initial_state == {
        "released": "2026-12-01",
        "enabled": True,
        "disabled": False,
    }


def test_aliases_are_rejected() -> None:
    raw = b"""\
name: &n aliased
user_turns: [hello]
description: *n
"""
    with pytest.raises(ScenarioParseError) as caught:
        parse_scenario_yaml(raw)
    assert caught.value.kind == "invalid_yaml"
    assert "aliases" in caught.value.message


def test_arbitrary_yaml_tags_are_rejected() -> None:
    raw = b"""\
name: !!python/object/apply:os.system ["echo pwned"]
user_turns: [hello]
"""
    with pytest.raises(ScenarioParseError) as caught:
        parse_scenario_yaml(raw)
    assert caught.value.kind == "invalid_yaml"


def test_oversized_yaml_is_rejected() -> None:
    raw = b"name: big\nuser_turns: [hello]\n" + b"# " + b"x" * MAX_SCENARIO_YAML_BYTES
    with pytest.raises(ScenarioParseError) as caught:
        parse_scenario_yaml(raw)
    assert caught.value.kind == "too_large"


def test_deeply_nested_yaml_is_rejected() -> None:
    lines = ["name: deep", "user_turns: [hello]", "initial_state:"]
    indent = "  "
    for depth in range(40):
        lines.append(f"{indent * (depth + 1)}k{depth}:")
    lines.append(f"{indent * 41}leaf: 1")
    with pytest.raises(ScenarioParseError) as caught:
        parse_scenario_yaml("\n".join(lines).encode())
    assert caught.value.kind == "too_deep"


def test_invalid_yaml_syntax_and_non_mapping() -> None:
    with pytest.raises(ScenarioParseError) as caught:
        parse_scenario_yaml(b"name: [unclosed")
    assert caught.value.kind == "invalid_yaml"
    assert "line 1" in caught.value.message
    assert "column" in caught.value.message

    with pytest.raises(ScenarioParseError) as not_mapping:
        parse_scenario_yaml(b"- just\n- a\n- list\n")
    assert not_mapping.value.kind == "validation"


def test_invalid_utf8_is_rejected() -> None:
    with pytest.raises(ScenarioParseError) as caught:
        parse_scenario_yaml(b"name: \xff\xfe\n")
    assert caught.value.kind == "invalid_yaml"


@pytest.mark.parametrize(
    ("override", "location_hint"),
    [
        ({"user_turns": []}, "user_turns"),
        ({"user_turns": ["   "]}, "user_turns"),
        ({"user_turns": ["x" * 8001]}, "user_turns"),
        ({"name": ""}, "name"),
        ({"scenario_version": 2}, "scenario_version"),
        ({"unknown_field": True}, "unknown_field"),
        ({"tags": ["a", "a"]}, "tags"),
        ({"tags": ["x" * 41]}, "tags"),
        ({"simulation": {"strategy": "magic", "unmatched": "fail"}}, "simulation"),
        ({"simulation": {"strategy": "exact", "unmatched": "explode"}}, "simulation"),
        ({"tools": {"get_order": "execute"}}, "tools"),
        ({"recorded_calls": [{"name": "x", "status": "ok", "error": "boom"}]}, "recorded_calls"),
        ({"recorded_calls": [{"name": "x", "status": "error"}]}, "recorded_calls"),
        (
            {"recorded_calls": [{"name": "x", "status": "error", "error": "e", "result": 1}]},
            "recorded_calls",
        ),
        ({"checks": [{"type": "tool_called"}]}, "checks"),
        ({"checks": [{"type": "tool_called", "name": "x", "bogus": 1}]}, "checks"),
        ({"checks": [{"type": "tool_called", "name": "x", "mode": "loose"}]}, "checks"),
        ({"checks": [{"type": "tool_not_called", "name": "x", "args": {}}]}, "checks"),
        ({"checks": [{"type": "answer_matches", "pattern": "("}]}, "checks"),
        ({"checks": [{"type": "python", "predicate": "not a predicate"}]}, "checks"),
        ({"checks": [{"type": "python", "predicate": "__import__:system"}]}, "checks"),
        ({"checks": [{"type": "state_equals", "path": "a..b", "value": 1}]}, "checks"),
        ({"checks": [{"type": "state_equals", "path": "a b", "value": 1}]}, "checks"),
        ({"checks": [{"type": "max_steps", "value": -1}]}, "checks"),
        ({"checks": [{"type": "nope"}]}, "checks"),
        ({"checks": ["tool_called"]}, "checks"),
    ],
)
def test_schema_rejects_invalid_documents(override: dict[str, Any], location_hint: str) -> None:
    payload: dict[str, Any] = {"name": "valid", "user_turns": ["hello"]}
    payload.update(override)
    with pytest.raises(ValidationError) as caught:
        ScenarioDocument.model_validate(payload)
    locations = [".".join(str(part) for part in err["loc"]) for err in caught.value.errors()]
    assert any(location_hint in location for location in locations), locations


def test_schema_rejects_too_many_user_turns_and_too_deep_state() -> None:
    with pytest.raises(ValidationError):
        ScenarioDocument.model_validate(
            {"name": "turns", "user_turns": [f"turn {i}" for i in range(21)]}
        )

    deep: Any = "leaf"
    for _ in range(40):
        deep = {"n": deep}
    with pytest.raises(ValidationError):
        ScenarioDocument.model_validate(
            {"name": "deep", "user_turns": ["hello"], "initial_state": {"x": deep}}
        )
    with pytest.raises(ValidationError):
        ScenarioDocument.model_validate(
            {
                "name": "deep-check",
                "user_turns": ["hello"],
                "checks": [{"type": "state_equals", "path": "a", "value": deep}],
            }
        )


def test_parse_error_carries_structured_errors() -> None:
    with pytest.raises(ScenarioParseError) as caught:
        parse_scenario_yaml(b"name: x\nuser_turns: []\n")
    assert caught.value.kind == "validation"
    assert caught.value.errors is not None
    assert any("user_turns" in error["location"] for error in caught.value.errors)


def test_scenario_from_trace_defaults() -> None:
    scenario = scenario_from_trace(make_trace_payload())
    assert scenario.name == "refund request"
    assert scenario.description is None
    assert scenario.tags == ["example"]
    assert scenario.user_turns == ["Please refund order ORD-1001"]
    assert scenario.initial_state == {}
    assert scenario.tools == {"get_order": "write"}
    assert scenario.simulation.strategy == "exact"
    assert scenario.simulation.unmatched == "fail"
    assert scenario.checks == []
    assert len(scenario.recorded_calls) == 1
    recorded = scenario.recorded_calls[0]
    assert recorded.name == "get_order"
    assert recorded.arguments == {"order_id": "ORD-1001"}
    assert recorded.result == {"order_id": "ORD-1001", "refundable_cents": 4999}
    assert recorded.status == "ok"
    assert recorded.error is None


def test_scenario_from_trace_overrides_and_error_calls() -> None:
    trace = make_trace_payload(
        steps=[
            {
                "type": "model_call",
                "index": 0,
                "provider": "scripted",
                "model": "m",
                "messages": [{"role": "user", "content": "first"}],
                "response": {"role": "assistant", "content": "ask again"},
            },
            {
                "type": "model_call",
                "index": 1,
                "provider": "scripted",
                "model": "m",
                "messages": [
                    {"role": "user", "content": "first"},
                    {"role": "assistant", "content": "ask again"},
                    {"role": "user", "content": "second"},
                ],
                "response": {
                    "role": "assistant",
                    "tool_calls": [
                        {"id": "c1", "name": "refund_order", "arguments": {"order_id": "X"}}
                    ],
                },
            },
            {
                "type": "tool_call",
                "index": 2,
                "name": "refund_order",
                "arguments": {"order_id": "X"},
                "status": "error",
                "error": "ToolError: boom",
            },
        ]
    )
    scenario = scenario_from_trace(
        trace,
        name="custom name",
        description="why",
        tags=["manual"],
        initial_state={"orders": {"X": {"refunded_cents": 0}}},
        tools={"refund_order": "read"},
        checks=[
            {"type": "tool_called", "name": "refund_order"},
            {"type": "max_steps", "value": 4},
        ],
    )
    assert scenario.name == "custom name"
    assert scenario.description == "why"
    assert scenario.tags == ["manual"]
    assert scenario.user_turns == ["first", "second"]
    assert scenario.initial_state == {"orders": {"X": {"refunded_cents": 0}}}
    assert scenario.tools == {"refund_order": "read"}
    assert len(scenario.recorded_calls) == 1
    recorded = scenario.recorded_calls[0]
    assert recorded.status == "error"
    assert recorded.error == "ToolError: boom"
    assert recorded.result is None
    assert [check.type for check in scenario.checks] == ["tool_called", "max_steps"]


def test_scenario_from_trace_classification_override_keeps_other_defaults() -> None:
    trace = make_trace_payload()
    trace["steps"].append(
        {
            "type": "tool_call",
            "index": 3,
            "name": "refund_order",
            "arguments": {"order_id": "ORD-1001", "amount_cents": 4999},
            "result": {"status": "refunded"},
            "status": "ok",
        }
    )
    scenario = scenario_from_trace(trace, tools={"get_order": "read"})
    assert scenario.tools == {"get_order": "read", "refund_order": "write"}
    assert [call.name for call in scenario.recorded_calls] == ["get_order", "refund_order"]


def test_scenario_from_trace_rejects_unusable_traces() -> None:
    no_user = make_trace_payload(
        steps=[
            {
                "type": "model_call",
                "index": 0,
                "provider": "scripted",
                "model": "m",
                "messages": [{"role": "system", "content": "only system"}],
                "response": {"role": "assistant", "content": "hi"},
            }
        ]
    )
    with pytest.raises(ScenarioBuildError, match="no user messages"):
        scenario_from_trace(no_user)

    with pytest.raises(ScenarioBuildError, match="valid trace document"):
        scenario_from_trace({"schema_version": 1})

    many_turns = ["turn"] * 21
    many = make_trace_payload(
        steps=[
            {
                "type": "model_call",
                "index": 0,
                "provider": "scripted",
                "model": "m",
                "messages": [{"role": "user", "content": turn} for turn in many_turns],
                "response": {"role": "assistant", "content": "done"},
            }
        ]
    )
    with pytest.raises(ScenarioBuildError, match="at most 20"):
        scenario_from_trace(many)

    long_turn = make_trace_payload(
        steps=[
            {
                "type": "model_call",
                "index": 0,
                "provider": "scripted",
                "model": "m",
                "messages": [{"role": "user", "content": "x" * 8001}],
                "response": {"role": "assistant", "content": "done"},
            }
        ]
    )
    with pytest.raises(ScenarioBuildError, match="longer than 8000"):
        scenario_from_trace(long_turn)


@given(st.binary(max_size=4096))
def test_arbitrary_bytes_never_escape_the_parser(raw: bytes) -> None:
    error: ScenarioParseError | None = None
    try:
        scenario = parse_scenario_yaml(raw)
    except ScenarioParseError as exc:
        error = exc
    else:
        assert isinstance(scenario, ScenarioDocument)
    if error is not None:
        assert error.kind in ("too_large", "invalid_yaml", "too_deep", "validation")
