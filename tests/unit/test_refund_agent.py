from collections.abc import Iterator
from typing import Any

import pytest

from blackvariant.examples import refund_agent
from blackvariant.examples.refund_agent import (
    ToolError,
    get_order,
    refund_order,
    reset_fake_data,
    run_refund_agent,
)


@pytest.fixture(autouse=True)
def _fresh_fake_data() -> Iterator[None]:
    reset_fake_data()
    yield
    reset_fake_data()


def _recorded_steps(request: str) -> tuple[str, dict[str, Any]]:
    recorder = refund_agent.make_recorder()
    with recorder.record(name="refund request") as run:
        outcome = run_refund_agent(request)
    result = recorder.finish(run)
    assert result.trace is not None
    return str(outcome["answer"]), result.trace


def test_happy_path_refunds_full_amount_and_records_steps() -> None:
    answer, trace = _recorded_steps("Please refund order ORD-1001")
    assert answer == "Refunded $49.99 (USD) for order ORD-1001."
    assert trace["final_answer"] == answer
    steps = trace["steps"]
    assert [step["type"] for step in steps] == [
        "model_call",
        "tool_call",
        "model_call",
        "tool_call",
        "model_call",
    ]
    assert [step["index"] for step in steps] == [0, 1, 2, 3, 4]
    assert steps[1]["name"] == "get_order"
    assert steps[1]["arguments"] == {"order_id": "ORD-1001"}
    assert steps[1]["result"]["refundable_cents"] == 4999
    assert steps[3]["name"] == "refund_order"
    assert steps[3]["arguments"] == {
        "order_id": "ORD-1001",
        "amount_cents": 4999,
        "reason": "customer request",
    }
    assert steps[3]["result"]["status"] == "refunded"
    assert steps[4]["response"]["content"] == answer
    assert steps[0]["provider"] == "scripted"
    assert steps[0]["model"] == "scripted-refund-v1"
    # Running again now finds nothing left to refund: the fake store really changed.
    second_answer = run_refund_agent("Please refund order ORD-1001")["answer"]
    assert second_answer == "Order ORD-1001 has nothing left to refund (status: delivered)."


def test_already_refunded_order_does_not_call_refund_tool() -> None:
    answer, trace = _recorded_steps("refund order ORD-1003 please")
    assert "nothing left to refund" in answer
    tool_steps = [step for step in trace["steps"] if step["type"] == "tool_call"]
    assert [step["name"] for step in tool_steps] == ["get_order"]


def test_unknown_order_records_tool_error_and_recovers() -> None:
    answer, trace = _recorded_steps("refund order ORD-9999")
    assert answer == "I could not complete that: Order ORD-9999 was not found."
    tool_steps = [step for step in trace["steps"] if step["type"] == "tool_call"]
    assert len(tool_steps) == 1
    assert tool_steps[0]["status"] == "error"
    assert "not found" in tool_steps[0]["error"]
    assert trace["status"] == "ok"


def test_request_without_order_id_gets_guidance() -> None:
    answer, trace = _recorded_steps("hello there")
    assert "Tell me which order to refund" in answer
    assert [step["type"] for step in trace["steps"]] == ["model_call"]


def test_tool_business_rules() -> None:
    order = get_order("ORD-1002")
    assert order["refundable_cents"] == 12500

    with pytest.raises(ToolError, match="not found"):
        get_order("ORD-0000")
    with pytest.raises(ToolError, match="positive"):
        refund_order("ORD-1002", 0, "test")
    with pytest.raises(ToolError, match="exceeds"):
        refund_order("ORD-1002", 12501, "test")

    partial = refund_order("ORD-1002", 2500, "partial")
    assert partial["total_refunded_cents"] == 2500
    assert get_order("ORD-1002")["refundable_cents"] == 10000


def test_reset_restores_fake_data() -> None:
    refund_order("ORD-1001", 4999, "test")
    reset_fake_data()
    assert get_order("ORD-1001")["refunded_cents"] == 0


def test_real_side_effect_counter_counts_real_tool_mutations() -> None:
    before = refund_agent.real_side_effect_count()
    refund_order("ORD-1001", 100, "test")
    assert refund_agent.real_side_effect_count() == before + 1
