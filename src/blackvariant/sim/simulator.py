"""Simulated tools for replay: stateful fakes, recorded-result replay, safety guard.

Resolution order for a tool call:

1. A stateful fake registered for the tool name handles the call.
2. Otherwise, a recorded call for the same tool name that matches the invoked
   arguments under the configured strategy is replayed (consumed once).
3. Otherwise the unmatched-call policy applies: ``fail`` raises
   :class:`UnmatchedToolCallError`, ``fallback`` raises
   :class:`RealSideEffectError` for write-classified tools and otherwise flags
   the call, and ``flag`` records the call and returns an explicit error result
   to the agent.

Write-classified tools (and tools without a classification) are never allowed
to fall back to a real implementation: the simulator has no real tools and
raises :class:`RealSideEffectError` if one would be needed.
"""

import json
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from blackvariant.schemas.scenario import (
    MatchStrategy,
    RecordedCall,
    ToolClassification,
    UnmatchedPolicy,
)
from blackvariant.sim.matching import match_tool_call


class SimulatedToolError(Exception):
    """A replayed recorded tool call failed (the trace recorded an error)."""


class UnmatchedToolCallError(Exception):
    """An agent tool call matched neither a stateful fake nor a recorded call."""


class RealSideEffectError(RuntimeError):
    """A write-classified tool would have required a real implementation."""


@dataclass(frozen=True, slots=True)
class ToolCallEvent:
    name: str
    arguments: dict[str, Any]
    result: Any
    ok: bool
    error: str | None
    duration_ms: float
    started_at: datetime


type ToolSink = Callable[[ToolCallEvent], None]


def _describe(arguments: Mapping[str, Any]) -> str:
    try:
        text = json.dumps(arguments, sort_keys=True, default=str)
    except (TypeError, ValueError):
        text = repr(dict(arguments))
    if len(text) > 200:
        return text[:197] + "..."
    return text


class ToolHandlerMap(Mapping[str, Callable[..., Any]]):
    """Mapping handed to the agent: resolves every tool name to its simulated handler.

    ``__iter__`` and ``__len__`` report the declared tools, while ``get`` and
    ``__getitem__`` accept any non-empty name so even unexpected tool calls
    reach the simulator and its unmatched-call policy.
    """

    def __init__(self, simulator: "ToolSimulator", names: Iterable[str]) -> None:
        self._simulator = simulator
        self._names = tuple(dict.fromkeys(names))
        self._handlers: dict[str, Callable[..., Any]] = {}

    def _resolve(self, name: str) -> Callable[..., Any]:
        handler = self._handlers.get(name)
        if handler is None:
            handler = self._simulator.handler(name)
            self._handlers[name] = handler
        return handler

    def __getitem__(self, name: str) -> Callable[..., Any]:
        if not isinstance(name, str) or not name:
            raise KeyError(name)
        return self._resolve(name)

    def get(self, key: str, default: Any = None) -> Any:
        if not isinstance(key, str) or not key:
            return default
        return self._resolve(key)

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and bool(key)

    def __iter__(self) -> Iterator[str]:
        return iter(self._names)

    def __len__(self) -> int:
        return len(self._names)


class ToolSimulator:
    def __init__(
        self,
        *,
        recorded_calls: Sequence[RecordedCall],
        classifications: Mapping[str, ToolClassification],
        fakes: Mapping[str, Callable[..., Any]] | None = None,
        unmatched_policy: UnmatchedPolicy = "fail",
        strategy: MatchStrategy = "exact",
        sink: ToolSink | None = None,
    ) -> None:
        if unmatched_policy not in ("fail", "fallback", "flag"):
            raise ValueError(f"Unknown unmatched-call policy: {unmatched_policy!r}")
        if strategy not in ("strict", "exact", "fuzzy"):
            raise ValueError(f"Unknown match strategy: {strategy!r}")
        self._remaining: list[RecordedCall] = list(recorded_calls)
        self._classifications = dict(classifications)
        self._fakes: dict[str, Callable[..., Any]] = {}
        for name, handler in (fakes or {}).items():
            if not callable(handler):
                raise TypeError(f"Fake for tool '{name}' is not callable.")
            self._fakes[name] = handler
        self._policy: UnmatchedPolicy = unmatched_policy
        self._strategy: MatchStrategy = strategy
        self._sink = sink
        self._declared_names: tuple[str, ...] = tuple(
            dict.fromkeys(
                [call.name for call in self._remaining]
                + list(self._classifications)
                + list(self._fakes)
            )
        )
        self._handlers: dict[str, Callable[..., Any]] = {}
        self.flags: list[dict[str, Any]] = []
        self.fatal_errors: list[str] = []

    def handlers(self) -> ToolHandlerMap:
        return ToolHandlerMap(self, self._declared_names)

    def classify(self, name: str) -> ToolClassification:
        return self._classifications.get(name, "write")

    def handler(self, name: str) -> Callable[..., Any]:
        existing = self._handlers.get(name)
        if existing is None:
            existing = self._make_handler(name)
            self._handlers[name] = existing
        return existing

    def _make_handler(self, name: str) -> Callable[..., Any]:
        def handler(*args: Any, **kwargs: Any) -> Any:
            started_at = datetime.now(UTC)
            start = time.perf_counter()
            arguments: dict[str, Any] = {}
            result: Any = None
            ok = False
            error: str | None = None
            try:
                if args:
                    raise TypeError(f"Simulated tool '{name}' accepts keyword arguments only.")
                arguments = dict(kwargs)
                result = self._invoke(name, arguments)
                ok = True
                return result
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"[:2000]
                raise
            finally:
                if self._sink is not None:
                    self._sink(
                        ToolCallEvent(
                            name=name,
                            arguments=arguments,
                            result=result if ok else None,
                            ok=ok,
                            error=error,
                            duration_ms=(time.perf_counter() - start) * 1000,
                            started_at=started_at,
                        )
                    )

        return handler

    def _invoke(self, name: str, arguments: dict[str, Any]) -> Any:
        fake = self._fakes.get(name)
        if fake is not None:
            return fake(**arguments)
        if any(call.name == name for call in self._remaining):
            outcome = match_tool_call(name, arguments, self._remaining, strategy=self._strategy)
            if outcome.matched and outcome.index is not None:
                call = self._remaining.pop(outcome.index)
                if call.status == "error":
                    raise SimulatedToolError(call.error or f"Recorded tool call '{name}' failed.")
                return deepcopy(call.result)
        return self._handle_unmatched(name, arguments)

    def _handle_unmatched(self, name: str, arguments: dict[str, Any]) -> Any:
        description = f"tool '{name}' with arguments {_describe(arguments)}"
        if self._policy == "fail":
            error = UnmatchedToolCallError(
                f"Unmatched tool call: {description} has no stateful fake and no matching "
                "recorded call."
            )
            self.fatal_errors.append(str(error))
            raise error
        if self._policy == "fallback" and self.classify(name) == "write":
            side_effect_error = RealSideEffectError(
                f"Refusing to run a real implementation for write-classified {description}: "
                "register a stateful fake or record the call."
            )
            self.fatal_errors.append(str(side_effect_error))
            raise side_effect_error
        self.flags.append(
            {
                "tool": name,
                "arguments": deepcopy(arguments),
                "reason": "unmatched",
                "policy": self._policy,
            }
        )
        return {"error": f"Unmatched simulated call: {description}."}
