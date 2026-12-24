"""HTTP adapters for OpenAI-compatible and Anthropic chat completion APIs."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from typing import Any

import httpx

from blackvariant.providers.base import PinnedParams, ProviderError
from blackvariant.schemas.trace import JsonValue, Message, ToolCallRequest, Usage
from blackvariant.sdk.recorder import ModelResponse


def _parse_tool_arguments(raw: Any) -> dict[str, JsonValue]:
    if isinstance(raw, dict):
        return {str(k): v for k, v in raw.items()}
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return {}
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            return {"_raw": raw}
        return (
            {str(k): v for k, v in parsed.items()}
            if isinstance(parsed, dict)
            else {"value": parsed}
        )
    return {}


class OpenAIAdapter:
    """OpenAI Chat Completions API adapter using ``httpx``."""

    provider_name = "openai"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str = "https://api.openai.com/v1",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        resolved_key = api_key if api_key is not None else os.environ.get("OPENAI_API_KEY", "")
        if not resolved_key:
            raise ProviderError(
                "OPENAI_API_KEY is required for OpenAIAdapter.",
                provider=self.provider_name,
            )
        self._api_key = resolved_key
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    def complete(
        self,
        *,
        model: str,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]] | None = None,
        params: PinnedParams | None = None,
    ) -> ModelResponse:
        resolved = params if params is not None else PinnedParams()
        payload: dict[str, Any] = {
            "model": model,
            "messages": [dict(m) for m in messages],
            "temperature": resolved.temperature,
            "max_tokens": resolved.max_tokens,
        }
        if resolved.seed is not None:
            payload["seed"] = resolved.seed
        if tools:
            payload["tools"] = [dict(t) for t in tools]

        with httpx.Client(
            base_url=self._base_url,
            timeout=resolved.timeout_seconds,
            transport=self._transport,
        ) as client:
            resp = client.post(
                "/chat/completions",
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )

        if resp.status_code >= 400:
            raise ProviderError(
                f"OpenAI returned HTTP {resp.status_code}: {resp.text[:240]}",
                provider=self.provider_name,
                status_code=resp.status_code,
            )

        data = resp.json()
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ProviderError("OpenAI response missing choices", provider=self.provider_name)
        msg = choices[0].get("message") or {}
        raw_calls = msg.get("tool_calls") or []
        tool_calls = [
            ToolCallRequest(
                id=str(call.get("id") or f"call_{idx}"),
                name=str((call.get("function") or {}).get("name", "")),
                arguments=_parse_tool_arguments((call.get("function") or {}).get("arguments")),
            )
            for idx, call in enumerate(raw_calls)
            if isinstance(call, dict)
        ]
        raw_usage = data.get("usage") or {}
        usage = Usage(
            input_tokens=int(raw_usage.get("prompt_tokens", 0) or 0),
            output_tokens=int(raw_usage.get("completion_tokens", 0) or 0),
        )
        return ModelResponse(
            message=Message(
                role="assistant",
                content=msg.get("content") or "",
                tool_calls=tool_calls,
            ),
            usage=usage,
        )


class AnthropicAdapter:
    """Anthropic Messages API adapter using ``httpx``."""

    provider_name = "anthropic"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str = "https://api.anthropic.com/v1",
        anthropic_version: str = "2023-06-01",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        resolved_key = api_key if api_key is not None else os.environ.get("ANTHROPIC_API_KEY", "")
        if not resolved_key:
            raise ProviderError(
                "ANTHROPIC_API_KEY is required for AnthropicAdapter.",
                provider=self.provider_name,
            )
        self._api_key = resolved_key
        self._base_url = base_url.rstrip("/")
        self._anthropic_version = anthropic_version
        self._transport = transport

    def complete(
        self,
        *,
        model: str,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]] | None = None,
        params: PinnedParams | None = None,
    ) -> ModelResponse:
        resolved = params if params is not None else PinnedParams()
        system_parts: list[str] = []
        chat_messages: list[dict[str, Any]] = []
        for msg in messages:
            role = str(msg.get("role", "user"))
            if role == "system":
                system_parts.append(str(msg.get("content", "")))
            else:
                chat_messages.append({"role": role, "content": msg.get("content", "")})

        payload: dict[str, Any] = {
            "model": model,
            "messages": chat_messages,
            "max_tokens": resolved.max_tokens,
            "temperature": resolved.temperature,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)
        if tools:
            payload["tools"] = [dict(t) for t in tools]

        with httpx.Client(
            base_url=self._base_url,
            timeout=resolved.timeout_seconds,
            transport=self._transport,
        ) as client:
            resp = client.post(
                "/messages",
                headers={
                    "x-api-key": self._api_key,
                    "anthropic-version": self._anthropic_version,
                    "Content-Type": "application/json",
                },
                json=payload,
            )

        if resp.status_code >= 400:
            raise ProviderError(
                f"Anthropic returned HTTP {resp.status_code}: {resp.text[:240]}",
                provider=self.provider_name,
                status_code=resp.status_code,
            )

        data = resp.json()
        blocks = data.get("content") or []
        text_parts: list[str] = []
        tool_calls: list[ToolCallRequest] = []
        for idx, block in enumerate(blocks):
            if not isinstance(block, dict):
                continue
            block_type = block.get("type")
            if block_type == "text":
                text_parts.append(str(block.get("text", "")))
            elif block_type == "tool_use":
                tool_calls.append(
                    ToolCallRequest(
                        id=str(block.get("id") or f"toolu_{idx}"),
                        name=str(block.get("name", "")),
                        arguments=_parse_tool_arguments(block.get("input")),
                    )
                )

        raw_usage = data.get("usage") or {}
        usage = Usage(
            input_tokens=int(raw_usage.get("input_tokens", 0) or 0),
            output_tokens=int(raw_usage.get("output_tokens", 0) or 0),
        )
        return ModelResponse(
            message=Message(
                role="assistant",
                content="\n".join(part for part in text_parts if part),
                tool_calls=tool_calls,
            ),
            usage=usage,
        )
