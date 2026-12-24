"""Base protocol, pinned sampling parameters, and recorder integration."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from blackvariant.sdk.recorder import ModelResponse, model_call


class ProviderError(Exception):
    """Raised when an upstream LLM provider returns an error or malformed payload."""

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code


@dataclass(frozen=True)
class PinnedParams:
    """Sampling parameters pinned for reproducible replay comparisons."""

    temperature: float = 0.0
    seed: int | None = 42
    max_tokens: int = 1024
    timeout_seconds: float = 30.0

    def as_model_params(self) -> dict[str, Any]:
        params: dict[str, Any] = {
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if self.seed is not None:
            params["seed"] = self.seed
        return params


@runtime_checkable
class ProviderAdapter(Protocol):
    """Synchronous chat-completion adapter returning a Blackvariant ModelResponse."""

    provider_name: str

    def complete(
        self,
        *,
        model: str,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]] | None = None,
        params: PinnedParams | None = None,
    ) -> ModelResponse: ...


def invoke_recorded(
    adapter: ProviderAdapter,
    *,
    model: str,
    messages: Sequence[Mapping[str, Any]],
    tools: Sequence[Mapping[str, Any]] | None = None,
    params: PinnedParams | None = None,
) -> ModelResponse:
    """Invoke *adapter* inside ``bv.model_call`` so the step is captured in the active trace."""
    resolved = params if params is not None else PinnedParams()
    normalized_messages = [dict(msg) for msg in messages]
    return model_call(
        provider=adapter.provider_name,
        model=model,
        messages=normalized_messages,
        params=resolved.as_model_params(),
        call=lambda: adapter.complete(
            model=model,
            messages=normalized_messages,
            tools=tools,
            params=resolved,
        ),
    )
