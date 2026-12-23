"""Example tests for run upload schema validation and untrusted payload caps."""

import json
import uuid
from typing import Any

import pytest
from pydantic import ValidationError

from blackvariant.schemas.run import (
    MAX_RUN_BYTES,
    MAX_RUN_REPEATS,
    RepeatResult,
    RunCreate,
    RunParseError,
    parse_run,
)
from blackvariant.schemas.trace import MAX_JSON_DEPTH


def repeat(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "status": "ok",
        "passed": True,
        "final_answer": "Refunded.",
        "steps": [
            {
                "type": "model_call",
                "index": 0,
                "provider": "scripted",
                "model": "scripted-v1",
                "params": {"temperature": 0},
                "messages": [{"role": "user", "content": "refund ORD-1001"}],
                "response": {"role": "assistant", "content": "Refunded."},
                "latency_ms": 2.5,
            }
        ],
        "checks": [
            {"index": 0, "type": "max_steps", "passed": True, "detail": "1 step"},
        ],
        "flags": [],
        "cost_usd": 0.001,
        "latency_ms": 12.0,
    }
    payload.update(overrides)
    return payload


def scenario_comparison(scenario_id: str | None = None, **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "scenario_id": scenario_id or str(uuid.uuid4()),
        "baseline": [repeat(), repeat()],
        "candidate": [repeat(), repeat()],
    }
    payload.update(overrides)
    return payload


def run_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": 1,
        "name": "PR 42",
        "candidate": {
            "name": "prompt-v2",
            "description": "Tighter refund policy prompt",
            "metadata": {"commit": "abc123"},
        },
        "metadata": {"branch": "feature/refund", "pr": 42},
        "scenarios": [scenario_comparison()],
    }
    payload.update(overrides)
    return payload


def test_valid_payload_round_trips_with_defaults() -> None:
    payload = run_payload()
    parsed = RunCreate.model_validate(payload)
    assert parsed.schema_version == 1
    assert parsed.candidate.name == "prompt-v2"
    assert parsed.candidate.metadata == {"commit": "abc123"}
    assert len(parsed.scenarios) == 1
    assert len(parsed.scenarios[0].baseline) == 2
    assert len(parsed.scenarios[0].candidate) == 2
    assert parsed.scenarios[0].scenario_version is None
    dumped = parsed.model_dump(mode="json", exclude_none=True)
    assert RunCreate.model_validate(dumped).model_dump() == parsed.model_dump()


def test_parse_run_validates_json_bytes_depth_and_schema() -> None:
    raw = json.dumps(run_payload()).encode()
    parsed = parse_run(raw)
    assert parsed.name == "PR 42"

    with pytest.raises(RunParseError) as too_large:
        parse_run(b" " * (MAX_RUN_BYTES + 1))
    assert too_large.value.kind == "too_large"

    with pytest.raises(RunParseError) as invalid:
        parse_run(b"{nope")
    assert invalid.value.kind == "invalid_json"

    with pytest.raises(RunParseError) as not_object:
        parse_run(b"[]")
    assert not_object.value.kind == "validation"

    nested: Any = "leaf"
    for _ in range(MAX_JSON_DEPTH + 2):
        nested = {"n": nested}
    with pytest.raises(RunParseError) as too_deep:
        parse_run(json.dumps(run_payload(metadata={"deep": nested})).encode())
    assert too_deep.value.kind == "too_deep"

    bad = run_payload()
    bad["scenarios"] = []
    with pytest.raises(RunParseError) as validation:
        parse_run(json.dumps(bad).encode())
    assert validation.value.kind == "validation"
    assert validation.value.errors is not None
    assert any("scenarios" in error["location"] for error in validation.value.errors)


@pytest.mark.parametrize("field", ["status", "passed", "steps", "checks", "flags"])
def test_unknown_fields_are_rejected(field: str) -> None:
    payload = run_payload()
    payload["scenarios"][0]["baseline"][0][field + "_extra"] = True
    with pytest.raises(ValidationError):
        RunCreate.model_validate(payload)


def test_repeat_invariants_are_enforced() -> None:
    with pytest.raises(ValidationError, match="error must be absent"):
        RepeatResult.model_validate(repeat(status="ok", error="boom"))

    with pytest.raises(ValidationError, match="error is required"):
        RepeatResult.model_validate(repeat(status="error", passed=False, error=None))

    with pytest.raises(ValidationError, match="passed must equal"):
        RepeatResult.model_validate(repeat(passed=False))

    check_failed = repeat(
        checks=[{"index": 0, "type": "max_steps", "passed": False, "detail": "too many"}],
        passed=False,
    )
    assert RepeatResult.model_validate(check_failed).passed is False

    with pytest.raises(ValidationError, match="passed must equal"):
        RepeatResult.model_validate({**check_failed, "passed": True})

    error_repeat = repeat(status="error", passed=False, error="Agent failed")
    assert RepeatResult.model_validate(error_repeat).status == "error"

    bad_step = repeat(
        steps=[
            {
                "type": "model_call",
                "index": 1,
                "provider": "p",
                "model": "m",
                "messages": [],
                "response": {"role": "assistant", "content": "x"},
            }
        ]
    )
    with pytest.raises(ValidationError, match=r"steps\[0\]\.index"):
        RepeatResult.model_validate(bad_step)

    bad_check = repeat(checks=[{"index": 3, "type": "max_steps", "passed": True}])
    with pytest.raises(ValidationError, match=r"checks\[0\]\.index"):
        RepeatResult.model_validate(bad_check)


def test_run_scenario_and_repeat_limits() -> None:
    with pytest.raises(ValidationError, match="same number of repeats"):
        RunCreate.model_validate(
            run_payload(
                scenarios=[
                    scenario_comparison(candidate=[repeat()]),
                ]
            )
        )

    too_many_baseline = [repeat() for _ in range(MAX_RUN_REPEATS + 1)]
    too_many_candidate = [repeat() for _ in range(MAX_RUN_REPEATS + 1)]
    with pytest.raises(ValidationError):
        RunCreate.model_validate(
            run_payload(
                scenarios=[
                    scenario_comparison(baseline=too_many_baseline, candidate=too_many_candidate)
                ]
            )
        )

    duplicate_id = str(uuid.uuid4())
    with pytest.raises(ValidationError, match="duplicated"):
        RunCreate.model_validate(
            run_payload(
                scenarios=[
                    scenario_comparison(scenario_id=duplicate_id),
                    scenario_comparison(scenario_id=duplicate_id),
                ]
            )
        )

    mixed_repeats = scenario_comparison(baseline=[repeat()], candidate=[repeat()])
    with pytest.raises(ValidationError, match="same number of repeats"):
        RunCreate.model_validate(
            run_payload(
                scenarios=[
                    scenario_comparison(),
                    mixed_repeats,
                ]
            )
        )

    with pytest.raises(ValidationError):
        RunCreate.model_validate(run_payload(scenarios=[]))

    with pytest.raises(ValidationError, match="at most 50 keys"):
        RunCreate.model_validate(run_payload(metadata={f"k{i}": i for i in range(51)}))

    with pytest.raises(ValidationError, match="at most 50 keys"):
        RunCreate.model_validate(
            run_payload(candidate={"name": "c", "metadata": {f"k{i}": i for i in range(51)}})
        )


def test_total_step_cap_is_enforced() -> None:
    many_steps = [
        {
            "type": "model_call",
            "index": index,
            "provider": "p",
            "model": "m",
            "messages": [],
            "response": {"role": "assistant", "content": "x"},
        }
        for index in range(200)
    ]
    baseline = [repeat(steps=many_steps) for _ in range(13)]
    candidate = [repeat(steps=many_steps) for _ in range(13)]
    with pytest.raises(ValidationError, match="maximum is 5000"):
        RunCreate.model_validate(
            run_payload(scenarios=[scenario_comparison(baseline=baseline, candidate=candidate)])
        )
