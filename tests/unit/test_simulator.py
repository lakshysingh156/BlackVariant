"""Simulated tools: recorded replay, stateful fakes, policies and safety invariants."""

from collections.abc import Callable, Mapping
from copy import deepcopy
from typing import Any

import pytest

from blackvariant.schemas.scenario import RecordedCall, ToolClassification, UnmatchedPolicy
from blackvariant.sim.fakes import StatefulFake
from blackvariant.sim.simulator import (
    RealSideEffectError,
    SimulatedToolError,
    ToolCallEvent,
    ToolHandlerMap,
    ToolSimulator,
    UnmatchedToolCallError,
)


def _recorded(
    name: str = "get_order",
    arguments: dict[str, Any] | None = None,
    *,
    result: Any = None,
    status: str = "ok",
    error: str | None = None,
) -> RecordedCall:
    return RecordedCall.model_validate(
        {
            "name": name,
            "arguments": arguments if arguments is not None else {},
            "status": status,
            "result": result if status == "ok" else None,
            "error": error,
        }
    )


def _sim(
    recorded: list[RecordedCall] | None = None,
    *,
    classifications: dict[str, ToolClassification] | None = None,
    fakes: Mapping[str, Callable[..., Any]] | None = None,
    policy: UnmatchedPolicy = "fail",
    strategy: Any = "exact",
    sink: Callable[[ToolCallEvent], None] | None = None,
) -> ToolSimulator:
    return ToolSimulator(
        recorded_calls=recorded or [],
        classifications=classifications or {},
        fakes=fakes,
        unmatched_policy=policy,
        strategy=strategy,
        sink=sink,
    )


def test_recorded_replay_matches_args_and_consumes_calls_in_order() -> None:
    events: list[ToolCallEvent] = []
    recorded = [
        _recorded("get_order", {"order_id": "ORD-1001"}, result={"id": "ORD-1001"}),
        _recorded("get_order", {"order_id": "ORD-1002"}, result={"id": "ORD-1002"}),
    ]
    simulator = _sim(recorded, sink=events.append)
    handlers = simulator.handlers()

    assert handlers["get_order"](order_id="ORD-1002") == {"id": "ORD-1002"}
    assert handlers["get_order"](order_id="ORD-1001") == {"id": "ORD-1001"}
    with pytest.raises(UnmatchedToolCallError):
        handlers["get_order"](order_id="ORD-1001")

    assert len(events) == 3
    assert events[0].name == "get_order"
    assert events[0].ok is True
    assert events[0].error is None
    assert events[0].result == {"id": "ORD-1002"}
    assert events[1].ok is True
    assert events[2].ok is False
    assert events[2].error is not None
    assert "UnmatchedToolCallError" in events[2].error
    # The caller's list is not mutated; only the simulator's copy is consumed.
    assert len(recorded) == 2


def test_recorded_replay_strategies() -> None:
    recorded = [_recorded("get_order", {"order_id": "ORD-1001"}, result={"ok": 1})]

    fuzzy = _sim(recorded, strategy="fuzzy")
    assert fuzzy.handler("get_order")(order_id=" ord-1001 ") == {"ok": 1}

    exact = _sim(recorded, strategy="exact")
    assert exact.handler("get_order")(order_id=" ORD-1001 ") == {"ok": 1}

    strict = _sim(recorded, strategy="strict")
    with pytest.raises(UnmatchedToolCallError):
        strict.handler("get_order")(order_id=" ORD-1001 ")


def test_replayed_result_is_deep_copied() -> None:
    payload = {"id": "ORD-1001", "items": [1, 2]}
    recorded = [
        _recorded("get_order", {"order_id": "ORD-1001"}, result=payload),
        _recorded("get_order", {"order_id": "ORD-1001"}, result={"id": "second"}),
    ]
    simulator = _sim(recorded)
    first = simulator.handler("get_order")(order_id="ORD-1001")
    first["items"].append(3)
    assert payload["items"] == [1, 2]
    assert simulator.handler("get_order")(order_id="ORD-1001") == {"id": "second"}


def test_recorded_error_raises_simulated_tool_error() -> None:
    events: list[ToolCallEvent] = []
    recorded = [
        _recorded(
            "refund_order",
            {"order_id": "ORD-9"},
            status="error",
            error="ToolError: Order ORD-9 was not found.",
        )
    ]
    simulator = _sim(recorded, sink=events.append)
    with pytest.raises(SimulatedToolError, match="Order ORD-9 was not found"):
        simulator.handler("refund_order")(order_id="ORD-9")
    assert simulator.fatal_errors == []
    assert len(events) == 1
    assert events[0].ok is False
    assert events[0].error is not None
    assert "Order ORD-9 was not found" in events[0].error


def test_stateful_fake_takes_precedence_and_mutates_its_own_state() -> None:
    class CounterFake(StatefulFake):
        def tools(self) -> Mapping[str, Callable[..., Any]]:
            return {"increment": self.increment}

        def increment(self, by: int) -> dict[str, int]:
            self.state["count"] = int(self.state.get("count", 0)) + by
            return {"count": self.state["count"]}

    initial = {"count": 0}
    fake = CounterFake(initial)
    recorded = [_recorded("increment", {"by": 1}, result={"count": 999})]
    simulator = _sim(recorded, fakes=fake.tools(), classifications={"increment": "write"})

    assert simulator.handler("increment")(by=2) == {"count": 2}
    assert simulator.handler("increment")(by=3) == {"count": 5}
    assert fake.state == {"count": 5}
    assert initial == {"count": 0}
    # Recorded call was not consumed because the fake handled the tool.
    assert simulator.fatal_errors == []


def test_stateful_fake_exception_is_recorded_and_reraised() -> None:
    events: list[ToolCallEvent] = []

    def broken(order_id: str) -> dict[str, Any]:
        raise ValueError(f"bad order {order_id}")

    simulator = _sim(
        fakes={"refund_order": broken},
        classifications={"refund_order": "write"},
        sink=events.append,
    )
    with pytest.raises(ValueError, match="bad order ORD-1"):
        simulator.handler("refund_order")(order_id="ORD-1")
    assert len(events) == 1
    assert events[0].ok is False
    assert events[0].error == "ValueError: bad order ORD-1"


def test_unmatched_policy_fail() -> None:
    events: list[ToolCallEvent] = []
    simulator = _sim(
        [_recorded("get_order", {"order_id": "ORD-1001"}, result={})],
        sink=events.append,
    )
    with pytest.raises(UnmatchedToolCallError, match="no stateful fake and no matching"):
        simulator.handler("get_order")(order_id="ORD-1002")
    assert len(simulator.fatal_errors) == 1
    assert simulator.flags == []
    assert events[0].ok is False


def test_unmatched_policy_flag_returns_error_result_and_records_flag() -> None:
    events: list[ToolCallEvent] = []
    simulator = _sim(
        [_recorded("get_order", {"order_id": "ORD-1001"}, result={})],
        policy="flag",
        sink=events.append,
    )
    result = simulator.handler("get_order")(order_id="ORD-1002")
    assert isinstance(result, dict)
    assert "Unmatched simulated call" in result["error"]
    assert simulator.fatal_errors == []
    assert simulator.flags == [
        {
            "tool": "get_order",
            "arguments": {"order_id": "ORD-1002"},
            "reason": "unmatched",
            "policy": "flag",
        }
    ]
    assert events[0].ok is True
    assert events[0].result == result


def test_unmatched_policy_fallback_allows_reads_but_never_writes() -> None:
    simulator = _sim(
        [],
        classifications={"get_order": "read", "refund_order": "write"},
        policy="fallback",
    )
    read_result = simulator.handler("get_order")(order_id="ORD-1001")
    assert isinstance(read_result, dict)
    assert "Unmatched simulated call" in read_result["error"]
    assert simulator.flags[0]["policy"] == "fallback"
    assert simulator.fatal_errors == []

    with pytest.raises(RealSideEffectError, match="write-classified"):
        simulator.handler("refund_order")(order_id="ORD-1001", amount_cents=4999)
    assert len(simulator.fatal_errors) == 1
    assert "refund_order" in simulator.fatal_errors[0]

    # Unclassified tools are conservatively treated as writes.
    with pytest.raises(RealSideEffectError, match="write-classified"):
        simulator.handler("mystery_tool")(x=1)
    assert len(simulator.fatal_errors) == 2


def test_write_tool_without_fake_never_reaches_a_real_implementation() -> None:
    real_side_effect = {"called": False}

    def real_refund(order_id: str, amount_cents: int) -> dict[str, Any]:
        real_side_effect["called"] = True
        return {"refunded": amount_cents}

    simulator = _sim(
        [],
        classifications={"refund_order": "write"},
        policy="fallback",
    )
    handlers = simulator.handlers()
    # Even though a real implementation exists in the process, the handler map
    # only ever resolves to simulated handlers and raises before any fallback.
    with pytest.raises(RealSideEffectError):
        handlers.get("refund_order")(order_id="ORD-1001", amount_cents=4999)
    assert real_side_effect["called"] is False
    assert callable(real_refund)


def test_invalid_configuration_and_positional_arguments() -> None:
    with pytest.raises(ValueError, match="Unknown unmatched-call policy"):
        _sim(policy="explode")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Unknown match strategy"):
        _sim(strategy="loose")
    with pytest.raises(TypeError, match="not callable"):
        _sim(fakes={"t": "not callable"})  # type: ignore[dict-item]

    events: list[ToolCallEvent] = []
    simulator = _sim(fakes={"t": lambda x: {"x": x}}, sink=events.append)
    with pytest.raises(TypeError, match="keyword arguments only"):
        simulator.handler("t")("positional")
    assert events[0].ok is False
    assert events[0].arguments == {}


def test_handler_map_behaviour() -> None:
    recorded = [_recorded("rec", {})]
    simulator = _sim(
        recorded,
        classifications={"classified": "read"},
        fakes={"faked": lambda: None},
    )
    handlers = simulator.handlers()
    assert isinstance(handlers, ToolHandlerMap)
    assert list(handlers) == ["rec", "classified", "faked"]
    assert len(handlers) == 3
    assert "anything" in handlers
    assert "" not in handlers
    assert callable(handlers["dynamic"])
    assert callable(handlers.get("dynamic"))
    assert handlers.get("") is None
    with pytest.raises(KeyError):
        handlers[""]
    assert simulator.classify("classified") == "read"
    assert simulator.classify("unknown") == "write"
    # Handlers are cached per tool name.
    assert handlers["dynamic"] is handlers["dynamic"]


def test_simulator_without_sink_still_works() -> None:
    simulator = _sim([_recorded("t", {}, result={"v": 1})])
    assert simulator.handlers()["t"]() == {"v": 1}


def test_recorded_arguments_are_not_mutated_by_flagging() -> None:
    initial = {"nested": {"a": 1}}
    simulator = _sim([], policy="flag")
    original = deepcopy(initial)
    result = simulator.handler("t")(**initial)
    assert isinstance(result, dict)
    simulator.flags[0]["arguments"]["nested"]["a"] = 999
    assert initial == original
