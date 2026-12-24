"""Example refund agent with two fake tools (``get_order``, ``refund_order``).

The agent is tiny on purpose: the "model" is a deterministic scripted policy
that speaks the same OpenAI-style message format a real model call returns, so
the example runs offline and tests can assert on exact traces. Its tool calls
still go through the real SDK recorder (`@bv.tool`, `bv.model_call`).

Run::

    python -m blackvariant.examples.refund_agent "Please refund order ORD-1001"

If ``BV_API_URL`` and ``BV_API_KEY`` are set, the recorded trace is uploaded.
"""

import json
import os
import re
from collections.abc import Callable, Mapping
from copy import deepcopy
from functools import partial
from typing import Any

import blackvariant.sdk as bv
from blackvariant.schemas.trace import Message, ToolCallRequest
from blackvariant.sim.simulator import SimulatedToolError

CURRENCY_SYMBOLS = {"USD": "$"}

_ORDERS: dict[str, dict[str, Any]] = {
    "ORD-1001": {
        "order_id": "ORD-1001",
        "customer": "maya@example.test",
        "item": "Mechanical keyboard",
        "amount_cents": 4999,
        "currency": "USD",
        "status": "delivered",
        "refunded_cents": 0,
    },
    "ORD-1002": {
        "order_id": "ORD-1002",
        "customer": "dev@example.test",
        "item": "Noise cancelling headphones",
        "amount_cents": 12500,
        "currency": "USD",
        "status": "shipped",
        "refunded_cents": 0,
    },
    "ORD-1003": {
        "order_id": "ORD-1003",
        "customer": "sam@example.test",
        "item": "USB-C hub",
        "amount_cents": 799,
        "currency": "USD",
        "status": "cancelled",
        "refunded_cents": 799,
    },
}


_REAL_SIDE_EFFECTS = 0


class ToolError(Exception):
    """A business-rule failure surfaced to the agent as a tool error."""


def real_side_effect_count() -> int:
    """Number of real (non-fake) refund mutations executed by this module."""
    return _REAL_SIDE_EFFECTS


def reset_fake_data() -> None:
    global _ORDERS
    _ORDERS = {
        "ORD-1001": {
            "order_id": "ORD-1001",
            "customer": "maya@example.test",
            "item": "Mechanical keyboard",
            "amount_cents": 4999,
            "currency": "USD",
            "status": "delivered",
            "refunded_cents": 0,
        },
        "ORD-1002": {
            "order_id": "ORD-1002",
            "customer": "dev@example.test",
            "item": "Noise cancelling headphones",
            "amount_cents": 12500,
            "currency": "USD",
            "status": "shipped",
            "refunded_cents": 0,
        },
        "ORD-1003": {
            "order_id": "ORD-1003",
            "customer": "sam@example.test",
            "item": "USB-C hub",
            "amount_cents": 799,
            "currency": "USD",
            "status": "cancelled",
            "refunded_cents": 799,
        },
    }


@bv.tool
def get_order(order_id: str) -> dict[str, Any]:
    """Return the fake order record and how much of it is still refundable."""
    order = _ORDERS.get(order_id)
    if order is None:
        raise ToolError(f"Order {order_id} was not found.")
    result = deepcopy(order)
    result["refundable_cents"] = max(0, order["amount_cents"] - order["refunded_cents"])
    return result


@bv.tool
def refund_order(order_id: str, amount_cents: int, reason: str) -> dict[str, Any]:
    """Refund part or all of an order; mutates the fake store only."""
    global _REAL_SIDE_EFFECTS
    order = _ORDERS.get(order_id)
    if order is None:
        raise ToolError(f"Order {order_id} was not found.")
    if amount_cents <= 0:
        raise ToolError("Refund amount must be positive.")
    refundable = order["amount_cents"] - order["refunded_cents"]
    if amount_cents > refundable:
        raise ToolError(f"Refund exceeds the refundable amount of {refundable} cents.")
    _REAL_SIDE_EFFECTS += 1
    order["refunded_cents"] += amount_cents
    return {
        "order_id": order_id,
        "refunded_cents": amount_cents,
        "total_refunded_cents": order["refunded_cents"],
        "reason": reason,
        "status": "refunded",
    }


TOOLS: dict[str, Callable[..., dict[str, Any]]] = {
    "get_order": get_order,
    "refund_order": refund_order,
}

_ORDER_ID = re.compile(r"\bORD-\d{4}\b")


def _format_money(cents: int) -> str:
    return f"${cents // 100}.{cents % 100:02d}"


def _call_name(call: ToolCallRequest) -> str:
    return call.name


class ScriptedRefundModel:
    """Deterministic stand-in for a model: decides the next message from the transcript."""

    def __init__(self) -> None:
        self._call_counter = 0

    def _next_call_id(self) -> str:
        self._call_counter += 1
        return f"call_{self._call_counter:03d}"

    def respond(self, messages: list[Message]) -> bv.ModelResponse:
        last = messages[-1]
        if last.role == "user":
            text = last.content or ""
            match = _ORDER_ID.search(text)
            if match is None or "refund" not in text.lower():
                return bv.ModelResponse(
                    Message(
                        role="assistant",
                        content=(
                            "Tell me which order to refund, for example: refund order ORD-1001."
                        ),
                    )
                )
            return bv.ModelResponse(
                Message(
                    role="assistant",
                    tool_calls=[
                        ToolCallRequest(
                            id=self._next_call_id(),
                            name="get_order",
                            arguments={"order_id": match.group(0)},
                        )
                    ],
                )
            )

        # A tool result arrived. Find the tool call that produced it and inspect its payload.
        pending = self._pending_call(messages)
        payload = _parse_tool_content(last.content)
        if pending is None:
            return bv.ModelResponse(
                Message(role="assistant", content="I lost track of the tool result.")
            )
        if "error" in payload:
            return bv.ModelResponse(
                Message(role="assistant", content=f"I could not complete that: {payload['error']}")
            )

        if pending == "get_order":
            order_id = str(payload.get("order_id", ""))
            refundable = int(payload.get("refundable_cents", 0))
            if refundable <= 0:
                return bv.ModelResponse(
                    Message(
                        role="assistant",
                        content=f"Order {order_id} has nothing left to refund "
                        f"(status: {payload.get('status')}).",
                    )
                )
            return bv.ModelResponse(
                Message(
                    role="assistant",
                    tool_calls=[
                        ToolCallRequest(
                            id=self._next_call_id(),
                            name="refund_order",
                            arguments={
                                "order_id": order_id,
                                "amount_cents": refundable,
                                "reason": "customer request",
                            },
                        )
                    ],
                )
            )

        order_id = str(payload.get("order_id", ""))
        currency = "USD"
        refunded = int(payload.get("refunded_cents", 0))
        return bv.ModelResponse(
            Message(
                role="assistant",
                content=f"Refunded {_format_money(refunded)} ({currency}) for order {order_id}.",
            )
        )

    @staticmethod
    def _pending_call(messages: list[Message]) -> str | None:
        tool_call_id = messages[-1].tool_call_id
        for message in reversed(messages[:-1]):
            for call in message.tool_calls:
                if call.id == tool_call_id:
                    return _call_name(call)
        return None


def _parse_tool_content(content: str | None) -> dict[str, Any]:
    if not content:
        return {}
    try:
        parsed: Any = json.loads(content)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _run_loop(
    model: ScriptedRefundModel,
    messages: list[Message],
    *,
    tools: Mapping[str, Callable[..., Any]],
    max_model_calls: int,
) -> Message:
    for _ in range(max_model_calls):
        snapshot = list(messages)
        response = bv.model_call(
            provider="scripted",
            model="scripted-refund-v1",
            params={"temperature": 0},
            messages=snapshot,
            call=partial(model.respond, snapshot),
        )
        assistant = response.message
        messages.append(assistant)
        if not assistant.tool_calls:
            return assistant

        for call in assistant.tool_calls:
            handler = tools.get(call.name)
            try:
                if handler is None:
                    raise ToolError(f"Unknown tool {call.name}.")
                tool_result = handler(**call.arguments)
            except (ToolError, TypeError, SimulatedToolError) as exc:
                tool_result = {"error": str(exc)}
            messages.append(
                Message(
                    role="tool",
                    tool_call_id=call.id,
                    content=json.dumps(tool_result, sort_keys=True),
                )
            )
    raise RuntimeError("Agent exceeded max_model_calls without a final answer.")


def run_refund_agent(
    request: str,
    *,
    max_model_calls: int = 8,
    tools: Mapping[str, Callable[..., Any]] | None = None,
) -> dict[str, Any]:
    """Run the scripted agent; returns the final answer and the full exchange."""
    model = ScriptedRefundModel()
    messages: list[Message] = [Message(role="user", content=request)]
    tool_map: Mapping[str, Callable[..., Any]] = TOOLS if tools is None else tools
    assistant = _run_loop(model, messages, tools=tool_map, max_model_calls=max_model_calls)
    return {"answer": assistant.content or "", "messages": messages}


def replay_entrypoint(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
    """Replay agent contract: continue the conversation on simulated tool handlers."""
    history = list(messages)
    assistant = _run_loop(ScriptedRefundModel(), history, tools=tools, max_model_calls=8)
    return assistant.content or ""


def make_recorder() -> bv.Recorder:
    return bv.Recorder(agent_name="refund-agent", agent_version="0.1.0")


def main() -> int:
    import sys

    request = " ".join(sys.argv[1:]) or "Please refund order ORD-1001"
    recorder = make_recorder()
    with recorder.record(name="refund request", tags=["example"]) as run:
        outcome = run_refund_agent(request)
    result = recorder.finish(run)
    print(outcome["answer"])
    if result.trace is not None:
        print(f"trace recorded: {len(result.trace['steps'])} steps")
    else:
        print(f"trace skipped: {result.skipped_reason}")
    base_url = os.environ.get("BV_API_URL")
    api_key = os.environ.get("BV_API_KEY")
    if base_url and api_key and result.trace is not None:
        stored = bv.upload_trace(base_url, api_key, result)
        print(f"uploaded trace {stored['id']}")
    return 0


__all__ = [
    "TOOLS",
    "ScriptedRefundModel",
    "ToolError",
    "get_order",
    "make_recorder",
    "real_side_effect_count",
    "refund_order",
    "replay_entrypoint",
    "reset_fake_data",
    "run_refund_agent",
]


if __name__ == "__main__":
    raise SystemExit(main())
