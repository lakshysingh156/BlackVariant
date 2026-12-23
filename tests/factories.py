"""Shared builders for test traces."""

from datetime import UTC, datetime, timedelta
from typing import Any


def make_trace_payload(**overrides: Any) -> dict[str, Any]:
    started = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)
    payload: dict[str, Any] = {
        "schema_version": 1,
        "name": "refund request",
        "agent": {"name": "refund-agent", "version": "0.1.0"},
        "status": "ok",
        "tags": ["example"],
        "metadata": {"source": "test"},
        "started_at": started.isoformat(),
        "ended_at": (started + timedelta(seconds=2)).isoformat(),
        "final_answer": "Refunded $49.99 (USD) for order ORD-1001.",
        "steps": [
            {
                "type": "model_call",
                "index": 0,
                "provider": "scripted",
                "model": "scripted-refund-v1",
                "params": {"temperature": 0},
                "messages": [{"role": "user", "content": "Please refund order ORD-1001"}],
                "response": {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "id": "call_001",
                            "name": "get_order",
                            "arguments": {"order_id": "ORD-1001"},
                        }
                    ],
                },
                "usage": {"input_tokens": 12, "output_tokens": 4},
                "latency_ms": 12.5,
                "started_at": started.isoformat(),
            },
            {
                "type": "tool_call",
                "index": 1,
                "tool_call_id": "call_001",
                "name": "get_order",
                "arguments": {"order_id": "ORD-1001"},
                "result": {"order_id": "ORD-1001", "refundable_cents": 4999},
                "status": "ok",
                "duration_ms": 1.2,
                "started_at": (started + timedelta(milliseconds=20)).isoformat(),
            },
            {
                "type": "model_call",
                "index": 2,
                "provider": "scripted",
                "model": "scripted-refund-v1",
                "params": {"temperature": 0},
                "messages": [
                    {"role": "user", "content": "Please refund order ORD-1001"},
                    {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "id": "call_001",
                                "name": "get_order",
                                "arguments": {"order_id": "ORD-1001"},
                            }
                        ],
                    },
                    {
                        "role": "tool",
                        "tool_call_id": "call_001",
                        "content": '{"order_id": "ORD-1001", "refundable_cents": 4999}',
                    },
                ],
                "response": {"role": "assistant", "content": "Refunded $49.99."},
                "usage": {"input_tokens": 30, "output_tokens": 8},
                "latency_ms": 9.0,
            },
        ],
    }
    payload.update(overrides)
    return payload
