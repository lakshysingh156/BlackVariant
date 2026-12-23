"""Repeat orchestration: fresh fake state, comparisons, wire payloads and costs."""

import uuid
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

import blackvariant.sdk as bv
from blackvariant.compare import compare_scenario, run_repeats
from blackvariant.examples.refund_agent import replay_entrypoint
from blackvariant.examples.refund_fakes import make_fake_world
from blackvariant.schemas.run import DEFAULT_REPEATS, MAX_RUN_REPEATS, RunCreate
from blackvariant.schemas.scenario import ScenarioDocument
from blackvariant.schemas.trace import Message, Usage

EXAMPLES = Path(__file__).resolve().parents[2] / "src" / "blackvariant" / "examples"


def _refund_scenario() -> ScenarioDocument:
    from blackvariant.scenarios import parse_scenario_yaml

    return parse_scenario_yaml((EXAMPLES / "refund_scenario.yaml").read_bytes())


def _minimal_scenario() -> ScenarioDocument:
    return ScenarioDocument.model_validate(
        {
            "name": "Minimal",
            "user_turns": ["hello"],
            "tools": {},
            "recorded_calls": [],
            "checks": [],
        }
    )


def _failing_agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
    del messages, tools
    return "Sorry, I cannot help with that."


class _AlternatingAgent:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        self.calls += 1
        if self.calls % 2 == 0:
            return _failing_agent(messages, tools=tools)
        return replay_entrypoint(messages, tools=tools)


def _costed_agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
    del tools
    snapshot = list(messages)
    response = bv.model_call(
        provider="test",
        model="costed-v1",
        messages=snapshot,
        call=lambda: bv.ModelResponse(
            Message(role="assistant", content="ok"),
            Usage(cost_usd=0.25),
        ),
    )
    return response.message.content or ""


def test_compare_identical_agents_passes_and_isolates_fake_state_per_repeat() -> None:
    scenario = _refund_scenario()
    result = compare_scenario(
        scenario,
        baseline_agent=replay_entrypoint,
        candidate_agent=replay_entrypoint,
        baseline_fakes_factory=make_fake_world,
        candidate_fakes_factory=make_fake_world,
        repeats=3,
    )
    assert result.scenario_name == "Refund ORD-1001"
    assert result.verdict.verdict == "pass"
    assert result.verdict.blocks_release is False
    assert len(result.baseline) == 3
    assert len(result.candidate) == 3
    # If fake state leaked between repeats, repeats after the first would see an
    # already-refunded order and fail the answer/check expectations.
    for record in (*result.baseline, *result.candidate):
        assert record.result.passed is True
        assert record.result.final_answer == "Refunded $49.99 (USD) for order ORD-1001."
        assert record.result.world_state["orders"]["ORD-1001"]["refunded_cents"] == 4999
        assert record.latency_ms >= 0
    assert result.verdict.baseline_passed == 3
    assert result.verdict.candidate_passed == 3


def test_compare_detects_regression_and_improvement() -> None:
    scenario = _refund_scenario()
    regressed = compare_scenario(
        scenario,
        baseline_agent=replay_entrypoint,
        candidate_agent=_failing_agent,
        baseline_fakes_factory=make_fake_world,
        candidate_fakes_factory=make_fake_world,
        repeats=3,
    )
    assert regressed.verdict.verdict == "regression"
    assert regressed.verdict.blocks_release is True
    assert regressed.verdict.baseline_passed == 3
    assert regressed.verdict.candidate_passed == 0
    assert "stable baseline" in regressed.verdict.reason

    improved = compare_scenario(
        scenario,
        baseline_agent=_failing_agent,
        candidate_agent=replay_entrypoint,
        baseline_fakes_factory=make_fake_world,
        candidate_fakes_factory=make_fake_world,
        repeats=3,
    )
    assert improved.verdict.verdict == "improved"
    assert improved.verdict.baseline_passed == 0
    assert improved.verdict.candidate_passed == 3


def test_flaky_baseline_is_quarantined_against_within_noise_change() -> None:
    scenario = _refund_scenario()
    result = compare_scenario(
        scenario,
        baseline_agent=_AlternatingAgent(),
        candidate_agent=replay_entrypoint,
        baseline_fakes_factory=make_fake_world,
        candidate_fakes_factory=make_fake_world,
        repeats=5,
    )
    assert result.verdict.verdict == "flaky"
    assert result.verdict.quarantined is True
    assert result.verdict.blocks_release is False
    assert result.verdict.baseline_passed == 3
    assert result.verdict.candidate_passed == 5
    assert result.verdict.flakiness_score > 0


def test_repeat_cost_and_latency_are_recorded_in_wire_payload() -> None:
    scenario = _minimal_scenario()
    result = compare_scenario(
        scenario,
        baseline_agent=_costed_agent,
        candidate_agent=_costed_agent,
        repeats=2,
    )
    assert [record.cost_usd for record in result.baseline] == [0.25, 0.25]
    payload = result.to_run_payload(
        scenario_id=uuid.uuid4(),
        name="PR 7",
        candidate_name="prompt-v2",
        candidate_description="Tighter prompt",
        candidate_metadata={"commit": "abc123"},
        metadata={"branch": "feature/x"},
        scenario_version=1,
    )
    parsed = RunCreate.model_validate(payload)
    assert parsed.name == "PR 7"
    assert parsed.candidate.description == "Tighter prompt"
    assert parsed.candidate.metadata == {"commit": "abc123"}
    assert parsed.metadata == {"branch": "feature/x"}
    item = parsed.scenarios[0]
    assert item.scenario_version == 1
    assert len(item.baseline) == 2
    assert item.baseline[0].cost_usd == 0.25
    assert item.baseline[0].latency_ms is not None
    assert item.baseline[0].steps[0].type == "model_call"
    assert item.baseline[0].steps[0].usage is not None
    assert item.baseline[0].steps[0].usage.cost_usd == 0.25


def test_comparison_to_dict_reports_stats_and_repeats() -> None:
    scenario = _refund_scenario()
    result = compare_scenario(
        scenario,
        baseline_agent=replay_entrypoint,
        candidate_agent=replay_entrypoint,
        baseline_fakes_factory=make_fake_world,
        candidate_fakes_factory=make_fake_world,
        repeats=2,
    )
    data = result.to_dict()
    assert data["scenario"] == "Refund ORD-1001"
    assert data["verdict"] == "pass"
    assert data["blocks_release"] is False
    assert data["quarantined"] is False
    assert data["stats"]["baseline_passed"] == 2
    assert data["stats"]["candidate_passed"] == 2
    assert [record["repeat"] for record in data["baseline"]] == [0, 1]
    assert all(record["passed"] for record in data["candidate"])


def test_run_repeats_uses_default_and_rejects_out_of_range_counts() -> None:
    scenario = _minimal_scenario()
    assert DEFAULT_REPEATS == 5
    records = run_repeats(scenario, agent=_failing_agent, repeats=2)
    assert len(records) == 2
    assert [record.index for record in records] == [0, 1]
    assert all(record.cost_usd is None for record in records)
    with pytest.raises(ValueError, match="between 1 and"):
        run_repeats(scenario, agent=_failing_agent, repeats=0)
    with pytest.raises(ValueError, match="between 1 and"):
        run_repeats(scenario, agent=_failing_agent, repeats=MAX_RUN_REPEATS + 1)
