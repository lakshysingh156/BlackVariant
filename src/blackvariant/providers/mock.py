"""Deterministic mock provider adapter for offline replay and testing."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from blackvariant.providers.base import PinnedParams
from blackvariant.schemas.trace import Message, Usage
from blackvariant.sdk.recorder import ModelResponse

MockResponder = Callable[[str, Sequence[Mapping[str, Any]], PinnedParams], ModelResponse]


class MockProviderAdapter:
    """Zero-network provider adapter that replays scripted responses in order."""

    provider_name = "mock"

    def __init__(
        self,
        responses: Sequence[ModelResponse] | None = None,
        *,
        responder: MockResponder | None = None,
    ) -> None:
        self._responses = list(responses or [])
        self._responder = responder
        self._cursor = 0

    def reset(self) -> None:
        self._cursor = 0

    def complete(
        self,
        *,
        model: str,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]] | None = None,
        params: PinnedParams | None = None,
    ) -> ModelResponse:
        del tools
        resolved = params if params is not None else PinnedParams()
        if self._responder is not None:
            return self._responder(model, messages, resolved)
        if self._cursor < len(self._responses):
            response = self._responses[self._cursor]
            self._cursor += 1
            return response
        last_content = str(messages[-1].get("content", "")) if messages else ""
        return ModelResponse(
            message=Message(role="assistant", content=f"[mock:{model}] {last_content}"),
            usage=Usage(input_tokens=16, output_tokens=8, cost_usd=0.0),
        )
