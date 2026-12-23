import random
from typing import Any

import pytest

import blackvariant.sdk as bv
from blackvariant.schemas.trace import MAX_STRING_LENGTH, Message, Usage


@bv.tool
def add(a: int, b: int = 2) -> int:
    return a + b


@bv.tool(name="failing")
def failing_tool(x: int) -> int:
    raise ValueError("boom")


@bv.tool
async def async_echo(text: str) -> str:
    return text


@bv.tool
def secret_tool(api_key: str, note: str) -> dict[str, Any]:
    return {"password": "hunter2", "authorization": "Bearer abcdefgh12345678", "note": note}


@bv.tool
def huge_tool() -> str:
    return "y" * (MAX_STRING_LENGTH + 5000)


class Greeter:
    @bv.tool
    def greet(self, name: str) -> str:
        return f"hello {name}"


def _recorder(**kwargs: Any) -> bv.Recorder:
    return bv.Recorder(agent_name="test-agent", agent_version="1.0.0", **kwargs)


def test_tool_records_arguments_and_result() -> None:
    rec = _recorder()
    with rec.record(name="run", tags=["unit"], metadata={"k": "v"}) as run:
        assert add(1) == 3
    result = rec.finish(run)
    assert result.sampled is True
    assert result.skipped_reason is None
    assert result.trace is not None
    trace = result.trace
    assert trace["schema_version"] == 1
    assert trace["agent"] == {"name": "test-agent", "version": "1.0.0"}
    assert trace["tags"] == ["unit"]
    assert trace["metadata"] == {"k": "v"}
    assert trace["status"] == "ok"
    assert trace["ended_at"] is not None
    steps = trace["steps"]
    assert len(steps) == 1
    step = steps[0]
    assert step["type"] == "tool_call"
    assert step["index"] == 0
    assert step["name"] == "add"
    assert step["arguments"] == {"a": 1, "b": 2}
    assert step["result"] == 3
    assert step["status"] == "ok"
    assert step["duration_ms"] >= 0
    int(result.idempotency_key.split("-")[0], 16)


def test_tool_error_is_recorded_and_reraised() -> None:
    rec = _recorder()
    with pytest.raises(ValueError, match="boom"), rec.record(name="failing run") as run:
        failing_tool(5)
    result = rec.finish(run)
    assert result.trace is not None
    trace = result.trace
    assert trace["status"] == "error"
    assert "ValueError: boom" in trace["error"]
    step = trace["steps"][0]
    assert step["name"] == "failing"
    assert step["status"] == "error"
    assert step["error"] == "ValueError: boom"
    assert step.get("result") is None


async def test_async_tool_is_recorded() -> None:
    rec = _recorder()
    with rec.record(name="async run") as run:
        assert await async_echo("hi") == "hi"
    trace = rec.finish(run).trace
    assert trace is not None
    assert trace["steps"][0]["name"] == "async_echo"
    assert trace["steps"][0]["result"] == "hi"


def test_method_self_is_not_recorded_as_argument() -> None:
    rec = _recorder()
    with rec.record(name="method run") as run:
        assert Greeter().greet("maya") == "hello maya"
    trace = rec.finish(run).trace
    assert trace is not None
    assert trace["steps"][0]["arguments"] == {"name": "maya"}


def test_tools_still_work_without_active_run() -> None:
    assert add(1, 2) == 3
    with pytest.raises(ValueError, match="boom"):
        failing_tool(1)


def test_model_call_records_messages_response_and_usage() -> None:
    rec = _recorder()
    response = bv.ModelResponse(
        message=Message(role="assistant", content="final answer"),
        usage=Usage(input_tokens=11, output_tokens=7, cost_usd=0.001),
    )
    with rec.record(name="model run") as run:
        got = bv.model_call(
            provider="scripted",
            model="scripted-v1",
            params={"temperature": 0},
            messages=[{"role": "user", "content": "hello"}],
            call=lambda: response,
        )
        assert got is response
    trace = rec.finish(run).trace
    assert trace is not None
    assert trace["final_answer"] == "final answer"
    step = trace["steps"][0]
    assert step["type"] == "model_call"
    assert step["provider"] == "scripted"
    assert step["model"] == "scripted-v1"
    assert step["params"] == {"temperature": 0}
    assert step["messages"] == [{"role": "user", "content": "hello", "tool_calls": []}]
    assert step["response"]["content"] == "final answer"
    assert step["usage"] == {"input_tokens": 11, "output_tokens": 7, "cost_usd": 0.001}
    assert step["latency_ms"] >= 0


def test_model_call_without_run_passes_through() -> None:
    response = bv.ModelResponse(message=Message(role="assistant", content="x"))
    assert bv.model_call(provider="p", model="m", messages=[], call=lambda: response) is response


def test_model_call_rejects_bad_return_type() -> None:
    rec = _recorder()
    with rec.record(name="bad model"), pytest.raises(TypeError):
        bv.model_call(
            provider="p",
            model="m",
            messages=[],
            call=lambda: "not a ModelResponse",  # type: ignore[arg-type,return-value]
        )


def test_redaction_masks_sensitive_keys_and_tokens_but_keeps_usage() -> None:
    rec = _recorder(redact=True)
    response = bv.ModelResponse(
        message=Message(role="assistant", content="use sk-ant-abcdefghijklmnopqrstuvwx now"),
        usage=Usage(input_tokens=42, output_tokens=3),
    )
    with rec.record(name="secret run") as run:
        secret_tool(api_key="my-secret", note="Bearer abcdefgh12345678")
        bv.model_call(
            provider="p",
            model="m",
            params={"api_key": "should-hide"},
            messages=[{"role": "user", "content": "password=hunter2"}],
            call=lambda: response,
        )
    trace = rec.finish(run).trace
    assert trace is not None
    tool_step, model_step = trace["steps"]
    assert tool_step["arguments"]["api_key"] == "[REDACTED]"
    assert tool_step["arguments"]["note"] == "[REDACTED]"
    assert tool_step["result"]["password"] == "[REDACTED]"
    assert tool_step["result"]["authorization"] == "[REDACTED]"
    assert model_step["params"]["api_key"] == "[REDACTED]"
    assert model_step["messages"][0]["content"] == "password=[REDACTED]"
    assert model_step["response"]["content"] == "use [REDACTED] now"
    assert model_step["usage"] == {"input_tokens": 42, "output_tokens": 3}


def test_redaction_can_be_disabled() -> None:
    rec = _recorder(redact=False)
    with rec.record(name="raw run") as run:
        secret_tool(api_key="my-secret", note="plain")
    trace = rec.finish(run).trace
    assert trace is not None
    assert trace["steps"][0]["arguments"]["api_key"] == "my-secret"
    assert trace["steps"][0]["result"]["password"] == "hunter2"


def test_long_strings_are_truncated_to_schema_limit() -> None:
    rec = _recorder()
    with rec.record(name="huge run") as run:
        huge_tool()
    trace = rec.finish(run).trace
    assert trace is not None
    result = trace["steps"][0]["result"]
    assert len(result) == MAX_STRING_LENGTH
    assert result.endswith("... [truncated]")


def test_sample_rate_zero_skips_recording() -> None:
    rec = _recorder(sample_rate=0.0)
    with rec.record(name="unsampled") as run:
        assert add(1, 1) == 2
    assert run.steps == []
    result = rec.finish(run)
    assert result.sampled is False
    assert result.trace is None
    assert result.skipped_reason == "not_sampled"


def test_sampling_uses_injected_rng() -> None:
    rec_one = _recorder(sample_rate=0.5, rng=random.Random(0))  # noqa: S311
    outcomes = []
    for _ in range(20):
        with rec_one.record(name="run") as run:
            pass
        outcomes.append(run.sampled)
    assert any(outcomes)
    assert not all(outcomes)


def test_invalid_recorder_configuration_rejected() -> None:
    with pytest.raises(ValueError, match="sample_rate"):
        _recorder(sample_rate=1.5)
    with pytest.raises(ValueError, match="on_oversize"):
        _recorder(on_oversize="ignore")


def test_oversize_trace_is_skipped_by_default() -> None:
    rec = _recorder(max_trace_bytes=200)
    with rec.record(name="big run") as run:
        add(1, 2)
    result = rec.finish(run)
    assert result.trace is None
    assert result.skipped_reason == "too_large"


def test_oversize_trace_can_raise() -> None:
    rec = _recorder(max_trace_bytes=200, on_oversize="error")
    with rec.record(name="big run") as run:
        add(1, 2)
    with pytest.raises(bv.TraceTooLargeError):
        rec.finish(run)


def test_invalid_trace_step_is_skipped() -> None:
    @bv.tool(name="x" * 200)
    def too_long_name() -> int:
        return 1

    rec = _recorder()
    with rec.record(name="invalid run") as run:
        too_long_name()
    result = rec.finish(run)
    assert result.trace is None
    assert result.skipped_reason == "invalid_trace"
