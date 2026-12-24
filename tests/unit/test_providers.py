"""Unit tests for LLM provider adapters and recorder integration."""

from __future__ import annotations

import json

import httpx
import pytest

from blackvariant.providers import (
    AnthropicAdapter,
    MockProviderAdapter,
    OpenAIAdapter,
    PinnedParams,
    ProviderError,
    invoke_recorded,
)
from blackvariant.schemas.trace import Message, ToolCallRequest, Usage
from blackvariant.sdk import Recorder
from blackvariant.sdk.recorder import ModelResponse


def test_mock_adapter_replays_responses_and_records_step() -> None:
    adapter = MockProviderAdapter(
        [
            ModelResponse(
                message=Message(
                    role="assistant",
                    content="",
                    tool_calls=[
                        ToolCallRequest(id="c1", name="get_order", arguments={"order_id": "ORD-1"})
                    ],
                ),
                usage=Usage(input_tokens=12, output_tokens=6, cost_usd=0.0001),
            ),
            ModelResponse(
                message=Message(role="assistant", content="Order ORD-1 is confirmed."),
                usage=Usage(input_tokens=20, output_tokens=10, cost_usd=0.0002),
            ),
        ]
    )
    rec = Recorder(agent_name="test-agent", agent_version="1.0.0")
    with rec.record(name="mock-run") as run:
        first = invoke_recorded(
            adapter,
            model="mock-v1",
            messages=[{"role": "user", "content": "Check ORD-1"}],
            params=PinnedParams(temperature=0.0, seed=7, max_tokens=256),
        )
        second = invoke_recorded(
            adapter,
            model="mock-v1",
            messages=[{"role": "user", "content": "Summarize"}],
        )
    result = rec.finish(run)

    assert first.message.tool_calls[0].name == "get_order"
    assert second.message.content == "Order ORD-1 is confirmed."
    assert result.trace is not None
    steps = result.trace["steps"]
    assert len(steps) == 2
    assert steps[0]["provider"] == "mock"
    assert steps[0]["params"]["temperature"] == 0.0
    assert steps[0]["params"]["seed"] == 7


def test_openai_adapter_parses_tool_calls_and_usage() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("Authorization")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_abc",
                                    "type": "function",
                                    "function": {
                                        "name": "refund_order",
                                        "arguments": '{"order_id": "ORD-9", "amount": 12.5}',
                                    },
                                }
                            ],
                        }
                    }
                ],
                "usage": {"prompt_tokens": 42, "completion_tokens": 11},
            },
        )

    adapter = OpenAIAdapter(api_key="sk-test-key", transport=httpx.MockTransport(handler))
    resp = adapter.complete(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": "Refund ORD-9"}],
        params=PinnedParams(temperature=0.0, seed=42, max_tokens=512),
    )
    assert captured["auth"] == "Bearer sk-test-key"
    assert resp.message.tool_calls[0].name == "refund_order"
    assert resp.message.tool_calls[0].arguments == {"order_id": "ORD-9", "amount": 12.5}
    assert resp.usage is not None
    assert resp.usage.input_tokens == 42
    assert resp.usage.output_tokens == 11


def test_anthropic_adapter_extracts_system_and_tool_use() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["key"] = request.headers.get("x-api-key")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "content": [
                    {"type": "text", "text": "Checking availability."},
                    {
                        "type": "tool_use",
                        "id": "toolu_1",
                        "name": "get_availability",
                        "input": {"date": "2026-01-06"},
                    },
                ],
                "usage": {"input_tokens": 30, "output_tokens": 15},
            },
        )

    adapter = AnthropicAdapter(api_key="ant-test-key", transport=httpx.MockTransport(handler))
    resp = adapter.complete(
        model="claude-3-5-sonnet-latest",
        messages=[
            {"role": "system", "content": "Be concise."},
            {"role": "user", "content": "Book 9am"},
        ],
    )
    assert captured["key"] == "ant-test-key"
    body = captured["body"]
    assert isinstance(body, dict)
    assert body["system"] == "Be concise."
    assert len(body["messages"]) == 1
    assert resp.message.content == "Checking availability."
    assert resp.message.tool_calls[0].name == "get_availability"
    assert resp.usage is not None
    assert resp.usage.input_tokens == 30


def test_http_adapters_raise_provider_error_on_http_failure() -> None:
    def fail_handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(429, text="rate limited")

    openai = OpenAIAdapter(api_key="sk-test", transport=httpx.MockTransport(fail_handler))
    with pytest.raises(ProviderError) as exc_info:
        openai.complete(model="gpt-4o", messages=[{"role": "user", "content": "hi"}])
    assert exc_info.value.status_code == 429
    assert exc_info.value.provider == "openai"
