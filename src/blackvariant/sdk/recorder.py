"""SDK recorder: build trace v1 documents from an agent run in the user's process.

Usage::

    import blackvariant.sdk as bv

    @bv.tool
    def get_order(order_id: str) -> dict: ...

    rec = bv.Recorder(agent_name="refund-agent", agent_version="1.0.0")
    with rec.record(name="refund request") as run:
        response = bv.model_call(
            provider="scripted", model="scripted-v1", messages=messages, call=invoke
        )
        ...

    payload = run.trace  # validated, redacted trace v1 dict (or None if skipped)

The recorder never blocks the agent: unsampled runs and runs that exceed the
size cap simply carry a skipped reason instead of uploading.
"""

import inspect
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import wraps
from random import Random
from typing import Any, cast

from pydantic import ValidationError

from blackvariant.ids import uuid7
from blackvariant.logging import get_logger
from blackvariant.redaction import redact_text, redact_value
from blackvariant.schemas.trace import (
    MAX_STRING_LENGTH,
    MAX_TRACE_BYTES,
    SCHEMA_VERSION,
    Message,
    ModelCallStep,
    ToolCallStep,
    TraceCreate,
    Usage,
)

_log = get_logger("blackvariant.sdk")
_TRUNCATION_MARKER = "... [truncated]"


@dataclass(frozen=True)
class ModelResponse:
    message: Message
    usage: Usage | None = None


@dataclass
class TraceResult:
    """Outcome of one recorded run."""

    sampled: bool
    trace: dict[str, Any] | None
    skipped_reason: str | None
    idempotency_key: str


class TraceTooLargeError(Exception):
    """Raised on run exit when the trace exceeds the cap and policy is 'error'."""


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    return str(value)


def _truncate_strings(value: Any, limit: int = MAX_STRING_LENGTH) -> Any:
    if isinstance(value, str):
        if len(value) <= limit:
            return value
        return value[: max(0, limit - len(_TRUNCATION_MARKER))] + _TRUNCATION_MARKER
    if isinstance(value, dict):
        return {key: _truncate_strings(item, limit) for key, item in value.items()}
    if isinstance(value, list):
        return [_truncate_strings(item, limit) for item in value]
    return value


def _redact_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    redacted: list[dict[str, Any]] = []
    for message in messages:
        item = dict(message)
        if isinstance(item.get("content"), str):
            item["content"] = redact_text(item["content"])
        if item.get("tool_calls"):
            calls = []
            for call in item["tool_calls"]:
                call_copy = dict(call)
                call_copy["arguments"] = redact_value(call.get("arguments", {}))
                calls.append(call_copy)
            item["tool_calls"] = calls
        redacted.append(item)
    return redacted


def _redact_trace_document(document: dict[str, Any]) -> dict[str, Any]:
    """Redact user-controlled fields of a trace document, leaving structure and usage intact."""
    result = dict(document)
    for key in ("metadata",):
        if key in result:
            result[key] = redact_value(result[key])
    if isinstance(result.get("final_answer"), str):
        result["final_answer"] = redact_text(result["final_answer"])
    if isinstance(result.get("error"), str):
        result["error"] = redact_text(result["error"])

    steps: list[dict[str, Any]] = []
    for step in document.get("steps", []):
        item = dict(step)
        if item.get("type") == "model_call":
            item["params"] = redact_value(item.get("params", {}))
            item["messages"] = _redact_messages(item.get("messages", []))
            response = item.get("response")
            if isinstance(response, dict):
                item["response"] = _redact_messages([response])[0]
        elif item.get("type") == "tool_call":
            item["arguments"] = redact_value(item.get("arguments", {}))
            item["result"] = redact_value(item.get("result"))
            if isinstance(item.get("error"), str):
                item["error"] = redact_text(item["error"])
        steps.append(item)
    result["steps"] = steps
    return result


@dataclass
class Run:
    """State of one recorded run, exposed inside ``with recorder.record(...)``."""

    name: str
    agent_name: str
    agent_version: str | None
    sampled: bool
    redact: bool
    max_trace_bytes: int
    on_oversize: str
    tags: list[str]
    metadata: dict[str, Any]
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    steps: list[dict[str, Any]] = field(default_factory=list)
    status: str = "ok"
    error: str | None = None
    final_answer: str | None = None
    invalid: bool = False

    def set_final_answer(self, text: str) -> None:
        self.final_answer = text

    def add_model_call(
        self,
        *,
        provider: str,
        model: str,
        params: Mapping[str, Any],
        messages: Sequence[Message | Mapping[str, Any]],
        response: ModelResponse,
        latency_ms: float,
        started_at: datetime,
    ) -> None:
        if not self.sampled:
            return
        try:
            step = ModelCallStep(
                type="model_call",
                index=len(self.steps),
                provider=provider,
                model=model,
                params=_jsonable(dict(params)),
                messages=[self._message(m) for m in messages],
                response=response.message,
                usage=response.usage,
                latency_ms=round(latency_ms, 3),
                started_at=started_at,
            )
        except ValidationError as exc:
            self._mark_invalid(exc)
            return
        self.steps.append(step.model_dump(mode="json", exclude_none=True))
        if response.message.content is not None:
            self.final_answer = response.message.content

    def add_tool_call(
        self,
        *,
        name: str,
        arguments: Mapping[str, Any],
        result: Any,
        ok: bool,
        error: str | None,
        duration_ms: float,
        started_at: datetime,
        tool_call_id: str | None = None,
    ) -> None:
        if not self.sampled:
            return
        try:
            step = ToolCallStep(
                type="tool_call",
                index=len(self.steps),
                tool_call_id=tool_call_id,
                name=name,
                arguments=_jsonable(dict(arguments)),
                result=_jsonable(result) if ok else None,
                status="ok" if ok else "error",
                error=error,
                duration_ms=round(duration_ms, 3),
                started_at=started_at,
            )
        except ValidationError as exc:
            self._mark_invalid(exc)
            return
        self.steps.append(step.model_dump(mode="json", exclude_none=True))

    def _mark_invalid(self, exc: ValidationError) -> None:
        # Never raise mid-agent: flag the run so finalize reports it as skipped.
        self.invalid = True
        _log.warning("sdk.step_invalid", name=self.name, error=str(exc).splitlines()[0])

    @staticmethod
    def _message(message: Message | Mapping[str, Any]) -> Message:
        if isinstance(message, Message):
            return message
        return Message.model_validate(dict(message))

    def build_result(self) -> TraceResult:
        idempotency_key = str(uuid7())
        if not self.sampled:
            return TraceResult(
                sampled=False,
                trace=None,
                skipped_reason="not_sampled",
                idempotency_key=idempotency_key,
            )
        if self.invalid:
            return TraceResult(
                sampled=True,
                trace=None,
                skipped_reason="invalid_trace",
                idempotency_key=idempotency_key,
            )

        document: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "name": self.name,
            "agent": {"name": self.agent_name, "version": self.agent_version},
            "status": self.status,
            "error": self.error,
            "tags": self.tags,
            "metadata": self.metadata,
            "steps": self.steps,
            "final_answer": self.final_answer,
            "started_at": self.started_at.isoformat(),
            "ended_at": datetime.now(UTC).isoformat(),
        }
        if self.redact:
            document = _redact_trace_document(document)
        document = _truncate_strings(document)

        try:
            validated = TraceCreate.model_validate(document)
        except ValidationError as exc:
            _log.warning("sdk.trace_invalid", name=self.name, error=str(exc).splitlines()[0])
            return TraceResult(
                sampled=True,
                trace=None,
                skipped_reason="invalid_trace",
                idempotency_key=idempotency_key,
            )

        payload = validated.model_dump(mode="json", exclude_none=True)
        serialized = validated.model_dump_json(exclude_none=True).encode("utf-8")
        if len(serialized) > self.max_trace_bytes:
            if self.on_oversize == "error":
                raise TraceTooLargeError(
                    f"Recorded trace is {len(serialized)} bytes; limit is {self.max_trace_bytes}."
                )
            _log.warning(
                "sdk.trace_too_large",
                name=self.name,
                size_bytes=len(serialized),
                max_bytes=self.max_trace_bytes,
            )
            return TraceResult(
                sampled=True,
                trace=None,
                skipped_reason="too_large",
                idempotency_key=idempotency_key,
            )
        return TraceResult(
            sampled=True, trace=payload, skipped_reason=None, idempotency_key=idempotency_key
        )


_active_run: ContextVar[Run | None] = ContextVar("blackvariant_active_run", default=None)


class Recorder:
    """Creates runs; one recorder can be reused across many runs."""

    def __init__(
        self,
        *,
        agent_name: str,
        agent_version: str | None = None,
        redact: bool = True,
        sample_rate: float = 1.0,
        max_trace_bytes: int = MAX_TRACE_BYTES,
        on_oversize: str = "skip",
        rng: Random | None = None,
    ) -> None:
        if not 0.0 <= sample_rate <= 1.0:
            raise ValueError("sample_rate must be between 0 and 1")
        if on_oversize not in ("skip", "error"):
            raise ValueError("on_oversize must be 'skip' or 'error'")
        self.agent_name = agent_name
        self.agent_version = agent_version
        self.redact = redact
        self.sample_rate = sample_rate
        self.max_trace_bytes = max_trace_bytes
        self.on_oversize = on_oversize
        self._rng = rng or Random()  # noqa: S311 - sampling is not a security decision

    @contextmanager
    def record(
        self,
        *,
        name: str,
        tags: Sequence[str] = (),
        metadata: Mapping[str, Any] | None = None,
    ) -> Iterator[Run]:
        sampled = self._rng.random() < self.sample_rate
        run = Run(
            name=name,
            agent_name=self.agent_name,
            agent_version=self.agent_version,
            sampled=sampled,
            redact=self.redact,
            max_trace_bytes=self.max_trace_bytes,
            on_oversize=self.on_oversize,
            tags=list(tags),
            metadata=dict(metadata or {}),
        )
        token = _active_run.set(run)
        try:
            try:
                yield run
            except Exception as exc:
                run.status = "error"
                run.error = f"{type(exc).__name__}: {exc}"
                raise
        finally:
            _active_run.reset(token)

    def finish(self, run: Run) -> TraceResult:
        """Finalize a run after the ``record`` block into an uploadable result."""
        return run.build_result()


def tool[**P, R](
    func: Callable[P, R] | None = None,
    *,
    name: str | None = None,
) -> Callable[..., Any]:
    """Record calls to a tool function into the active run (as a trace ``tool_call`` step)."""

    def decorate(fn: Callable[P, R]) -> Callable[P, R]:
        tool_name = name or fn.__name__
        signature = inspect.signature(fn)

        def _arguments(args: tuple[Any, ...], kwargs: dict[str, Any]) -> dict[str, Any]:
            bound = signature.bind_partial(*args, **kwargs)
            bound.apply_defaults()
            return {
                key: value for key, value in bound.arguments.items() if key not in ("self", "cls")
            }

        def _record_success(
            run: Run, arguments: dict[str, Any], result: Any, started: datetime, elapsed: float
        ) -> None:
            run.add_tool_call(
                name=tool_name,
                arguments=arguments,
                result=result,
                ok=True,
                error=None,
                duration_ms=elapsed * 1000,
                started_at=started,
            )

        def _record_failure(
            run: Run, arguments: dict[str, Any], exc: Exception, started: datetime, elapsed: float
        ) -> None:
            run.add_tool_call(
                name=tool_name,
                arguments=arguments,
                result=None,
                ok=False,
                error=f"{type(exc).__name__}: {exc}"[:2000],
                duration_ms=elapsed * 1000,
                started_at=started,
            )

        if inspect.iscoroutinefunction(fn):

            @wraps(fn)
            async def async_wrapper(*args: P.args, **kwargs: P.kwargs) -> Any:
                run = _active_run.get()
                if run is None or not run.sampled:
                    return await fn(*args, **kwargs)
                arguments = _jsonable(_arguments(args, kwargs))
                started_at = datetime.now(UTC)
                start = time.perf_counter()
                try:
                    result: Any = await fn(*args, **kwargs)
                except Exception as exc:
                    _record_failure(run, arguments, exc, started_at, time.perf_counter() - start)
                    raise
                _record_success(
                    run, arguments, _jsonable(result), started_at, time.perf_counter() - start
                )
                return result

            return cast("Callable[P, R]", async_wrapper)

        @wraps(fn)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            run = _active_run.get()
            if run is None or not run.sampled:
                return fn(*args, **kwargs)
            arguments = _jsonable(_arguments(args, kwargs))
            started_at = datetime.now(UTC)
            start = time.perf_counter()
            try:
                result = fn(*args, **kwargs)
            except Exception as exc:
                _record_failure(run, arguments, exc, started_at, time.perf_counter() - start)
                raise
            _record_success(
                run, arguments, _jsonable(result), started_at, time.perf_counter() - start
            )
            return result

        return wrapper

    if func is not None:
        return decorate(func)
    return decorate


def model_call(
    *,
    messages: Sequence[Message | Mapping[str, Any]],
    provider: str,
    model: str,
    params: Mapping[str, Any] | None = None,
    call: Callable[[], ModelResponse],
) -> ModelResponse:
    """Wrap a model invocation so the active run records messages, response and usage."""
    run = _active_run.get()
    if run is None or not run.sampled:
        return call()
    started_at = datetime.now(UTC)
    start = time.perf_counter()
    response = call()
    if not isinstance(response, ModelResponse):
        raise TypeError("model_call callable must return ModelResponse")
    run.add_model_call(
        provider=provider,
        model=model,
        params=params or {},
        messages=messages,
        response=response,
        latency_ms=(time.perf_counter() - start) * 1000,
        started_at=started_at,
    )
    return response
