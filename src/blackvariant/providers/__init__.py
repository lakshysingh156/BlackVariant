"""LLM provider adapters for deterministic and live agent replay.

Adapters return :class:`blackvariant.sdk.recorder.ModelResponse` so they plug
directly into ``bv.model_call(...)`` or :func:`invoke_recorded`.
"""

from blackvariant.providers.base import (
    PinnedParams,
    ProviderAdapter,
    ProviderError,
    invoke_recorded,
)
from blackvariant.providers.http import AnthropicAdapter, OpenAIAdapter
from blackvariant.providers.mock import MockProviderAdapter

__all__ = [
    "AnthropicAdapter",
    "MockProviderAdapter",
    "OpenAIAdapter",
    "PinnedParams",
    "ProviderAdapter",
    "ProviderError",
    "invoke_recorded",
]
