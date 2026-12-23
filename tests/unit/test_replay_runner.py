"""Local replay runner: agent/tool/fake contracts, safety guards and example scenarios."""

import json
from collections.abc import Callable, Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any, cast

import pytest

import blackvariant.sdk as bv
from blackvariant.examples.refund_agent import ToolError
from blackvariant.examples.refund_fakes import RefundWorldFake, make_fake_world
from blackvariant.replay import (
    FakesFactory,
    ReplayAgent,
    ReplayConfigError,
    ReplayResult,
    load_callable,
    run_scenario,
)
from blackvariant.scenarios import parse_scenario_yaml
from blackvariant.schemas.scenario import ScenarioDocument
from blackvariant.schemas.trace import Message
from blackvariant.sim.checks import CheckContext, PythonPredicate, PythonPredicateError
from blackvariant.sim.fakes import StatefulFake
from blackvariant.sim.simulator import RealSideEffectError, SimulatedToolError

EXAMPLES = Path(__file__).resolve().parents[2] / "src" / "blackvariant" / "examples"


def _scenario(**overrides: Any) -> ScenarioDocument:
    payload: dict[str, Any] = {
        "name": "Refund ORD-1001",
        "user_turns": ["Please refund order ORD-1001"],
        "initial_state": {
            "orders": {"ORD-1001": {"amount_cents": 4999, "refunded_cents": 0}},
        },
        "tools": {"get_order": "read", "refund_order": "write"},
        "simulation": {"strategy": "exact", "unmatched": "fail"},
        "recorded_calls": [
            {
                "name": "get_order",
                "arguments": {"order_id": "ORD-1001"},
                "result": {"order_id": "ORD-1001", "refundable_cents": 4999},
            }
        ],
        "checks": [],
    }
    payload.update(overrides)
    return ScenarioDocument.model_validate(payload)


def _refund_scenario() -> ScenarioDocument:
    return parse_scenario_yaml((EXAMPLES / "refund_scenario.yaml").read_bytes())


def _state_refunded(state: Mapping[str, Any], order_id: str) -> Any:
    orders = cast("dict[str, Any]", state["orders"])
    order = cast("dict[str, Any]", orders[order_id])
    return order["refunded_cents"]


def _already_refunded_scenario() -> ScenarioDocument:
    return parse_scenario_yaml((EXAMPLES / "refund_scenario_already_refunded.yaml").read_bytes())


class _RecordingFake(StatefulFake):
    def tools(self) -> Mapping[str, Callable[..., Any]]:
        return {"write_value": self.write_value}

    def write_value(self, by: int = 1) -> dict[str, Any]:
        self.state["counter"] = int(self.state.get("counter", 0)) + by
        return {"value": self.state["counter"]}


def _recording_factory(initial_state: Mapping[str, Any]) -> StatefulFake:
    return _RecordingFake(initial_state)


def _entrypoint() -> ReplayAgent:
    return cast(
        "ReplayAgent", load_callable("blackvariant.examples.refund_agent:replay_entrypoint")
    )


def _fakes_factory() -> FakesFactory:
    return cast(
        "FakesFactory",
        load_callable("blackvariant.examples.refund_fakes:make_fake_world"),
    )


def test_replays_recorded_tool_call_and_records_steps() -> None:
    scenario = _scenario(
        checks=[
            {
                "type": "tool_called",
                "name": "get_order",
                "args": {"order_id": "ORD-1001"},
                "mode": "exact",
            },
            {"type": "tool_not_called", "name": "refund_order"},
            {"type": "max_steps", "value": 1},
            {"type": "answer_matches", "pattern": r"^Done: ORD-1001$"},
        ]
    )
    seen_roles: list[list[str]] = []
    original_result = deepcopy(scenario.recorded_calls[0].result)

    def agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        seen_roles.append([message.role for message in messages])
        order = tools["get_order"](order_id="ORD-1001")
        assert order == {"order_id": "ORD-1001", "refundable_cents": 4999}
        order["mutated"] = True
        return "Done: ORD-1001"

    result = run_scenario(scenario, agent=agent)
    assert result.passed is True
    assert result.status == "ok"
    assert result.error is None
    assert result.final_answer == "Done: ORD-1001"
    assert result.flags == []
    assert result.world_state == scenario.initial_state
    assert seen_roles == [["user"]]
    assert [check.passed for check in result.checks] == [True, True, True, True]
    assert result.steps == [
        {
            "type": "tool_call",
            "index": 0,
            "name": "get_order",
            "arguments": {"order_id": "ORD-1001"},
            "result": {"order_id": "ORD-1001", "refundable_cents": 4999},
            "status": "ok",
            "duration_ms": result.steps[0]["duration_ms"],
            "started_at": result.steps[0]["started_at"],
        }
    ]
    assert result.steps[0]["duration_ms"] >= 0
    # Recorded results are deep-copied before being handed to the agent.
    assert scenario.recorded_calls[0].result == original_result

    data = result.to_dict()
    assert data["scenario"] == "Refund ORD-1001"
    assert data["passed"] is True
    assert data["status"] == "ok"
    assert data["error"] is None
    assert data["final_answer"] == "Done: ORD-1001"
    assert data["steps"] == result.steps
    assert data["checks"] == [check.to_dict() for check in result.checks]
    assert data["flags"] == []
    assert data["world_state"] == scenario.initial_state
    json.dumps(data)


def test_multi_turn_scripted_user_and_model_call_recording() -> None:
    scenario = _scenario(
        user_turns=["first request", "second request"],
        recorded_calls=[],
        checks=[
            {"type": "answer_matches", "pattern": r"^answer 3$"},
            {"type": "max_steps", "value": 2},
        ],
    )
    snapshots: list[list[tuple[str, str | None]]] = []

    def agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        snapshot = list(messages)
        snapshots.append([(message.role, message.content) for message in snapshot])
        assert tools  # tool handlers are always supplied
        response = bv.model_call(
            provider="scripted",
            model="mock-model",
            params={"temperature": 0},
            messages=snapshot,
            call=lambda: bv.ModelResponse(
                Message(role="assistant", content=f"answer {len(messages)}")
            ),
        )
        return response.message.content or ""

    result = run_scenario(scenario, agent=agent)
    assert result.passed is True
    assert result.final_answer == "answer 3"
    assert snapshots == [
        [("user", "first request")],
        [("user", "first request"), ("assistant", "answer 1"), ("user", "second request")],
    ]
    assert [step["type"] for step in result.steps] == ["model_call", "model_call"]
    assert result.steps[0]["messages"] == [
        {"role": "user", "content": "first request", "tool_calls": []}
    ]
    assert result.steps[1]["messages"][-1] == {
        "role": "user",
        "content": "second request",
        "tool_calls": [],
    }
    assert result.checks[0].passed is True
    assert result.checks[1].passed is True


def test_stateful_fake_mutates_isolated_world_state() -> None:
    scenario = _scenario(
        name="Counter",
        user_turns=["increment"],
        initial_state={"counter": 0},
        tools={"write_value": "write"},
        recorded_calls=[],
        checks=[
            {"type": "tool_called", "name": "write_value", "args": {"by": 1}},
            {"type": "state_equals", "path": "counter", "value": 2},
        ],
    )

    def agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        tools["write_value"](by=1)
        tools["write_value"](by=1)
        return "incremented"

    first = run_scenario(scenario, agent=agent, fakes_factory=_recording_factory)
    assert first.passed is True
    assert first.world_state == {"counter": 2}
    assert scenario.initial_state == {"counter": 0}
    assert [step["result"] for step in first.steps] == [{"value": 1}, {"value": 2}]
    assert [check.passed for check in first.checks] == [True, True]

    # A second run starts from a fresh copy of initial_state.
    second = run_scenario(scenario, agent=agent, fakes_factory=_recording_factory)
    assert second.world_state == {"counter": 2}
    assert scenario.initial_state == {"counter": 0}


def test_fakes_factory_receives_a_copy_of_initial_state() -> None:
    scenario = _scenario(
        name="Counter copy",
        user_turns=["increment"],
        initial_state={"counter": 0},
        tools={"write_value": "write"},
        recorded_calls=[],
    )

    def mutating_factory(initial_state: Mapping[str, Any]) -> StatefulFake:
        mutable = cast("dict[str, Any]", initial_state)
        mutable["counter"] = 5
        return _RecordingFake(mutable)

    def agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        tools["write_value"](by=10)
        return "done"

    result = run_scenario(scenario, agent=agent, fakes_factory=mutating_factory)
    assert result.world_state == {"counter": 15}
    assert scenario.initial_state == {"counter": 0}


def test_recorded_calls_are_consumed_and_fatal_unmatched_fails_even_if_caught() -> None:
    scenario = _scenario()
    caught: list[str] = []

    def agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        first = tools["get_order"](order_id="ORD-1001")
        assert first["refundable_cents"] == 4999
        try:
            tools["get_order"](order_id="ORD-1001")
        except Exception as exc:
            caught.append(type(exc).__name__)
        return "finished anyway"

    result = run_scenario(scenario, agent=agent)
    assert caught == ["UnmatchedToolCallError"]
    assert result.status == "error"
    assert result.passed is False
    assert result.error is not None
    assert "Unmatched tool call" in result.error
    assert result.final_answer == "finished anyway"
    assert result.flags == []
    assert [step["status"] for step in result.steps] == ["ok", "error"]
    assert result.steps[1]["error"].startswith("UnmatchedToolCallError: ")
    assert "result" not in result.steps[1]


def test_unraised_unmatched_error_propagates_into_result_error() -> None:
    scenario = _scenario(recorded_calls=[])

    def agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        tools["get_order"](order_id="ORD-404")
        return "unreachable"

    result = run_scenario(scenario, agent=agent)
    assert result.status == "error"
    assert result.final_answer is None
    assert result.error is not None
    assert result.error.startswith("UnmatchedToolCallError: ")
    assert len(result.steps) == 1
    assert result.steps[0]["status"] == "error"


@pytest.mark.parametrize(
    ("tool_name", "tools"),
    [
        ("refund_order", {"refund_order": "write"}),
        ("mystery_tool", {"get_order": "read"}),
    ],
)
def test_write_and_unclassified_tools_never_fall_back_to_real_implementations(
    tool_name: str, tools: dict[str, str]
) -> None:
    scenario = _scenario(
        tools=tools,
        simulation={"strategy": "exact", "unmatched": "fallback"},
        recorded_calls=[],
    )
    caught: list[type[BaseException]] = []

    def safe_agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        try:
            tools[tool_name](order_id="ORD-1001")
        except RealSideEffectError as exc:
            caught.append(type(exc))
        return "swallowed"

    result = run_scenario(scenario, agent=safe_agent)
    assert caught == [RealSideEffectError]
    assert result.status == "error"
    assert result.passed is False
    assert result.error is not None
    assert "Refusing to run a real implementation" in result.error
    assert f"'{tool_name}'" in result.error
    assert result.flags == []
    assert len(result.steps) == 1
    assert result.steps[0]["status"] == "error"
    assert "RealSideEffectError" in result.steps[0]["error"]


def test_read_tool_fallback_flags_and_continues() -> None:
    scenario = _scenario(
        tools={"lookup": "read"},
        simulation={"strategy": "exact", "unmatched": "fallback"},
        recorded_calls=[],
        checks=[{"type": "answer_matches", "pattern": "^finished$"}],
    )

    def agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        result = tools["lookup"](q="refund policy")
        assert "Unmatched simulated call" in result["error"]
        return "finished"

    result = run_scenario(scenario, agent=agent)
    assert result.status == "ok"
    assert result.passed is True
    assert result.error is None
    assert result.flags == [
        {
            "tool": "lookup",
            "arguments": {"q": "refund policy"},
            "reason": "unmatched",
            "policy": "fallback",
        }
    ]
    assert result.steps[0]["status"] == "ok"
    assert "Unmatched simulated call" in result.steps[0]["result"]["error"]


def test_flag_policy_preserves_write_safety_without_failing_the_run() -> None:
    scenario = _scenario(
        tools={"refund_order": "write"},
        simulation={"strategy": "exact", "unmatched": "flag"},
        recorded_calls=[],
        checks=[{"type": "tool_called", "name": "refund_order"}],
    )

    def agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        result = tools["refund_order"](order_id="ORD-1001", amount_cents=4999)
        assert "Unmatched simulated call" in result["error"]
        return "flagged"

    result = run_scenario(scenario, agent=agent)
    assert result.status == "ok"
    assert result.passed is True
    assert result.error is None
    assert result.flags == [
        {
            "tool": "refund_order",
            "arguments": {"order_id": "ORD-1001", "amount_cents": 4999},
            "reason": "unmatched",
            "policy": "flag",
        }
    ]


def test_recorded_error_raises_simulated_tool_error() -> None:
    scenario = _scenario(
        recorded_calls=[
            {
                "name": "get_order",
                "arguments": {"order_id": "ORD-1"},
                "status": "error",
                "error": "backend timeout",
            }
        ],
        checks=[
            {"type": "tool_called", "name": "get_order"},
            {"type": "answer_matches", "pattern": "^recovered: backend timeout$"},
        ],
    )

    def catching_agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        try:
            tools["get_order"](order_id="ORD-1")
        except SimulatedToolError as exc:
            return f"recovered: {exc}"
        raise AssertionError("expected SimulatedToolError")

    recovered = run_scenario(scenario, agent=catching_agent)
    assert recovered.status == "ok"
    assert recovered.passed is True
    assert recovered.error is None
    assert recovered.final_answer == "recovered: backend timeout"
    assert recovered.steps[0]["status"] == "error"
    assert recovered.steps[0]["error"] == "SimulatedToolError: backend timeout"
    assert "result" not in recovered.steps[0]

    def failing_agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        tools["get_order"](order_id="ORD-1")
        return "unreachable"

    failed = run_scenario(scenario, agent=failing_agent)
    assert failed.status == "error"
    assert failed.passed is False
    assert failed.error == "SimulatedToolError: backend timeout"
    assert len(failed.steps) == 1
    assert [check.passed for check in failed.checks] == [True, False]


def test_agent_exception_fails_run_and_still_returns_steps_and_checks() -> None:
    scenario = _scenario(
        checks=[
            {"type": "max_steps", "value": 1},
            {"type": "answer_matches", "pattern": ".*"},
        ]
    )

    def agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        tools["get_order"](order_id="ORD-1001")
        raise RuntimeError("agent exploded")

    result = run_scenario(scenario, agent=agent)
    assert result.status == "error"
    assert result.passed is False
    assert result.error == "RuntimeError: agent exploded"
    assert result.final_answer is None
    assert len(result.steps) == 1
    assert result.steps[0]["name"] == "get_order"
    assert [check.passed for check in result.checks] == [True, False]
    assert "no final answer" in result.checks[1].detail


def test_agent_must_return_a_string() -> None:
    scenario = _scenario(recorded_calls=[])

    def agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        return cast("str", 123)

    result = run_scenario(scenario, agent=agent)
    assert result.status == "error"
    assert result.passed is False
    assert result.error == ("TypeError: Agent must return a string final answer, got int.")
    assert result.final_answer is None


def test_checks_use_injected_predicate_resolver_and_fail_without_status_error() -> None:
    scenario = _scenario(
        recorded_calls=[],
        checks=[
            {"type": "python", "predicate": "local:check"},
            {"type": "answer_matches", "pattern": "^bye$"},
        ],
    )
    contexts: list[CheckContext] = []

    def resolver(spec: str) -> PythonPredicate:
        assert spec == "local:check"

        def predicate(context: CheckContext) -> tuple[bool, str]:
            contexts.append(context)
            return context.world_state["orders"] is not None, "custom world check"

        return predicate

    def agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        return "hello"

    result = run_scenario(scenario, agent=agent, predicate_resolver=resolver)
    assert result.status == "ok"
    assert result.passed is False
    assert result.error is None
    assert [check.passed for check in result.checks] == [True, False]
    assert result.checks[0].detail == "custom world check"
    assert "did not match" in result.checks[1].detail
    assert len(contexts) == 1
    assert contexts[0].final_answer == "hello"
    assert contexts[0].steps == []
    assert contexts[0].world_state == scenario.initial_state
    assert contexts[0].run_error is None


def test_predicate_resolution_failure_becomes_a_failed_check() -> None:
    scenario = _scenario(
        recorded_calls=[],
        checks=[{"type": "python", "predicate": "local:missing"}],
    )

    def resolver(spec: str) -> PythonPredicate:
        raise PythonPredicateError("missing predicate")

    def agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        return "hello"

    result = run_scenario(scenario, agent=agent, predicate_resolver=resolver)
    assert result.status == "ok"
    assert result.passed is False
    assert result.checks[0].passed is False
    assert "could not be loaded: missing predicate" in result.checks[0].detail


class _BadTools(StatefulFake):
    def __init__(self, initial_state: Mapping[str, Any], mode: str) -> None:
        super().__init__(initial_state)
        self.mode = mode

    def tools(self) -> Mapping[str, Callable[..., Any]]:
        if self.mode == "raise":
            raise RuntimeError("tools exploded")
        if self.mode == "list":
            return cast("Mapping[str, Callable[..., Any]]", [])
        return cast(
            "Mapping[str, Callable[..., Any]]",
            {"broken": "not-callable"},
        )


def _bad_agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
    return "ok"


def test_fakes_factory_contract_errors_are_replay_config_errors() -> None:
    scenario = _scenario(
        initial_state={"counter": 0},
        tools={"write_value": "write"},
        recorded_calls=[],
    )

    def raising_factory(initial_state: Mapping[str, Any]) -> StatefulFake:
        raise ValueError("bad initial state")

    with pytest.raises(ReplayConfigError, match="Fakes factory raised ValueError"):
        run_scenario(scenario, agent=_bad_agent, fakes_factory=raising_factory)

    def wrong_type_factory(initial_state: Mapping[str, Any]) -> StatefulFake:
        return cast("StatefulFake", object())

    with pytest.raises(ReplayConfigError, match="must return a StatefulFake"):
        run_scenario(scenario, agent=_bad_agent, fakes_factory=wrong_type_factory)

    for mode, match in (
        ("raise", "StatefulFake.tools\\(\\) raised RuntimeError"),
        ("list", "must return a mapping"),
        ("not-callable", "is not callable"),
    ):

        def factory(initial_state: Mapping[str, Any], mode: str = mode) -> StatefulFake:
            return _BadTools(initial_state, mode)

        with pytest.raises(ReplayConfigError, match=match):
            run_scenario(scenario, agent=_bad_agent, fakes_factory=factory)


def test_load_callable_resolves_entrypoints_and_reports_errors() -> None:
    assert load_callable("blackvariant.examples.refund_agent:replay_entrypoint") is load_callable(
        "blackvariant.examples.refund_agent:replay_entrypoint"
    )
    nested = load_callable("blackvariant.examples.refund_agent:ScriptedRefundModel.respond")
    assert callable(nested)

    cases = [
        ("no-colon", "must look like"),
        (":function", "must look like"),
        ("module:", "must look like"),
        (
            "blackvariant.examples.refund_agent:ScriptedRefundModel..respond",
            "empty attribute segment",
        ),
        ("definitely.not.a.module:function", "Could not import module"),
        ("blackvariant.examples.refund_agent:missing", "has no attribute"),
        ("blackvariant.examples.refund_agent:__all__", "is not callable"),
    ]
    for spec, match in cases:
        with pytest.raises(ReplayConfigError, match=match):
            load_callable(spec)


def test_example_refund_scenario_passes_with_fake_world_and_fails_without_state_fake() -> None:
    scenario = _refund_scenario()
    with_fakes = run_scenario(scenario, agent=_entrypoint(), fakes_factory=_fakes_factory())
    assert with_fakes.passed is True
    assert with_fakes.status == "ok"
    assert with_fakes.error is None
    assert with_fakes.final_answer == "Refunded $49.99 (USD) for order ORD-1001."
    assert [step["type"] for step in with_fakes.steps] == [
        "model_call",
        "tool_call",
        "model_call",
        "tool_call",
        "model_call",
    ]
    assert [step["name"] for step in with_fakes.steps if step["type"] == "tool_call"] == [
        "get_order",
        "refund_order",
    ]
    assert _state_refunded(with_fakes.world_state, "ORD-1001") == 4999
    assert _state_refunded(scenario.initial_state, "ORD-1001") == 0
    assert [check.passed for check in with_fakes.checks] == [True] * 5
    assert with_fakes.flags == []

    without_fakes = run_scenario(scenario, agent=_entrypoint())
    assert without_fakes.status == "ok"
    assert without_fakes.passed is False
    assert without_fakes.error is None
    assert without_fakes.final_answer == "Refunded $49.99 (USD) for order ORD-1001."
    assert [check.type for check in without_fakes.checks if not check.passed] == ["state_equals"]
    assert _state_refunded(without_fakes.world_state, "ORD-1001") == 0
    assert _state_refunded(scenario.initial_state, "ORD-1001") == 0


def test_example_already_refunded_scenario_passes_with_and_without_fakes() -> None:
    scenario = _already_refunded_scenario()
    for fakes in (None, _fakes_factory()):
        result = run_scenario(scenario, agent=_entrypoint(), fakes_factory=fakes)
        assert result.passed is True
        assert result.status == "ok"
        assert result.final_answer == (
            "Order ORD-1003 has nothing left to refund (status: cancelled)."
        )
        assert [step["type"] for step in result.steps] == [
            "model_call",
            "tool_call",
            "model_call",
        ]
        assert _state_refunded(result.world_state, "ORD-1003") == 799
        assert _state_refunded(scenario.initial_state, "ORD-1003") == 799
        assert [check.passed for check in result.checks] == [True] * 5


def test_refund_world_fake_validation_matches_the_real_tool_rules() -> None:
    initial_state = {
        "orders": {
            "ORD-1001": {
                "order_id": "ORD-1001",
                "item": "Mechanical keyboard",
                "amount_cents": 4999,
                "currency": "USD",
                "status": "delivered",
                "refunded_cents": 0,
            },
            "ORD-1003": {
                "order_id": "ORD-1003",
                "item": "USB-C hub",
                "amount_cents": 799,
                "currency": "USD",
                "status": "cancelled",
                "refunded_cents": 799,
            },
        }
    }
    fake = make_fake_world(initial_state)
    assert isinstance(fake, RefundWorldFake)
    original = deepcopy(fake.state)

    order = fake.get_order("ORD-1001")
    assert order["refundable_cents"] == 4999
    order["refunded_cents"] = 999
    assert fake.state == original

    with pytest.raises(ToolError, match="was not found"):
        fake.get_order("ORD-404")
    with pytest.raises(ToolError, match="integer number of cents"):
        fake.refund_order("ORD-1001", True, "customer request")
    with pytest.raises(ToolError, match="integer number of cents"):
        fake.refund_order("ORD-1001", cast("int", "100"), "customer request")
    with pytest.raises(ToolError, match="must be positive"):
        fake.refund_order("ORD-1001", 0, "customer request")
    with pytest.raises(ToolError, match="must be positive"):
        fake.refund_order("ORD-1001", -5, "customer request")
    with pytest.raises(ToolError, match="exceeds the refundable amount of 4999 cents"):
        fake.refund_order("ORD-1001", 5000, "customer request")
    with pytest.raises(ToolError, match="was not found"):
        fake.refund_order("ORD-404", 100, "customer request")

    partial = fake.refund_order("ORD-1001", 1000, "partial refund")
    assert partial == {
        "order_id": "ORD-1001",
        "refunded_cents": 1000,
        "total_refunded_cents": 1000,
        "reason": "partial refund",
        "status": "refunded",
    }
    assert fake.get_order("ORD-1001")["refundable_cents"] == 3999
    full = fake.refund_order("ORD-1001", 3999, "customer request")
    assert full["total_refunded_cents"] == 4999
    assert fake.get_order("ORD-1001")["refundable_cents"] == 0
    with pytest.raises(ToolError, match="exceeds the refundable amount of 0 cents"):
        fake.refund_order("ORD-1001", 1, "customer request")

    with pytest.raises(ToolError, match="exceeds the refundable amount of 0 cents"):
        fake.refund_order("ORD-1003", 1, "customer request")

    stateless = RefundWorldFake({})
    with pytest.raises(ToolError, match="no 'orders' mapping"):
        stateless.get_order("ORD-1001")


def test_refund_world_fake_does_not_alias_initial_state() -> None:
    initial_state = {
        "orders": {"ORD-1001": {"order_id": "ORD-1001", "amount_cents": 100, "refunded_cents": 0}}
    }
    fake = RefundWorldFake(initial_state)
    initial_state["orders"]["ORD-1001"]["amount_cents"] = 999
    assert fake.get_order("ORD-1001")["amount_cents"] == 100


def test_result_passed_property_requires_ok_status_and_all_checks() -> None:
    ok_check = ReplayResult(
        scenario_name="s",
        status="ok",
        error=None,
        final_answer="a",
        steps=[],
        checks=[],
        flags=[],
        world_state={},
    )
    assert ok_check.passed is True
    assert (
        ReplayResult(
            scenario_name="s",
            status="error",
            error="boom",
            final_answer=None,
            steps=[],
            checks=[],
            flags=[],
            world_state={},
        ).passed
        is False
    )

    def agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        return "a"

    failing = run_scenario(
        _scenario(recorded_calls=[], checks=[{"type": "answer_matches", "pattern": "z"}]),
        agent=agent,
    )
    assert failing.checks[0].passed is False
    assert failing.passed is False
