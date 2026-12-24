"""Repeat a scenario N times for baseline and candidate, then compute a verdict.

Each repeat calls :func:`blackvariant.replay.runner.run_scenario` afresh: a new
fake world is built from the scenario's initial state, a new recorder is opened
and the agent is invoked on a clean conversation. Agent callables are reused
across repeats, so they must not keep mutable state between calls (the example
agents construct their scripted model inside each call).
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from time import perf_counter
from typing import Any

from blackvariant.compare.verdict import VerdictResult, decide_verdict
from blackvariant.replay.runner import (
    FakesFactory,
    ReplayAgent,
    ReplayResult,
    run_scenario,
)
from blackvariant.schemas.run import (
    DEFAULT_REPEATS,
    MAX_RUN_REPEATS,
    RUN_SCHEMA_VERSION,
)
from blackvariant.schemas.scenario import ScenarioDocument
from blackvariant.schemas.trace import JsonValue
from blackvariant.sim.checks import PredicateResolver, import_predicate


def _cost_from_steps(steps: Sequence[Mapping[str, Any]]) -> float | None:
    costs: list[float] = []
    for step in steps:
        if step.get("type") != "model_call":
            continue
        usage = step.get("usage")
        if not isinstance(usage, Mapping):
            continue
        cost = usage.get("cost_usd")
        if isinstance(cost, (int, float)) and not isinstance(cost, bool):
            costs.append(float(cost))
    return round(sum(costs), 6) if costs else None


@dataclass(frozen=True, slots=True)
class RepeatRecord:
    index: int
    result: ReplayResult
    latency_ms: float
    cost_usd: float | None = None

    def to_wire(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "status": self.result.status,
            "passed": self.result.passed,
            "error": self.result.error,
            "final_answer": self.result.final_answer,
            "steps": self.result.steps,
            "checks": [check.to_dict() for check in self.result.checks],
            "flags": self.result.flags,
            "latency_ms": round(self.latency_ms, 3),
        }
        if self.cost_usd is not None:
            payload["cost_usd"] = self.cost_usd
        return payload

    def to_dict(self) -> dict[str, Any]:
        payload = self.to_wire()
        payload["repeat"] = self.index
        return payload


@dataclass(frozen=True, slots=True)
class ScenarioComparisonResult:
    scenario: ScenarioDocument
    baseline: list[RepeatRecord]
    candidate: list[RepeatRecord]
    verdict: VerdictResult

    @property
    def scenario_name(self) -> str:
        return self.scenario.name

    def to_dict(self) -> dict[str, Any]:
        return {
            "scenario": self.scenario_name,
            "verdict": self.verdict.verdict,
            "blocks_release": self.verdict.blocks_release,
            "quarantined": self.verdict.quarantined,
            "reason": self.verdict.reason,
            "stats": {
                "baseline_repeats": self.verdict.baseline_repeats,
                "candidate_repeats": self.verdict.candidate_repeats,
                "baseline_passed": self.verdict.baseline_passed,
                "candidate_passed": self.verdict.candidate_passed,
                "baseline_pass_rate": self.verdict.baseline_pass_rate,
                "candidate_pass_rate": self.verdict.candidate_pass_rate,
                "flakiness_score": self.verdict.flakiness_score,
                "noise_margin": self.verdict.noise_margin,
            },
            "baseline": [record.to_dict() for record in self.baseline],
            "candidate": [record.to_dict() for record in self.candidate],
        }

    def to_scenario_payload(
        self,
        *,
        scenario_id: uuid.UUID,
        scenario_version: int | None = None,
    ) -> dict[str, Any]:
        scenario_payload: dict[str, Any] = {
            "scenario_id": str(scenario_id),
            "baseline": [record.to_wire() for record in self.baseline],
            "candidate": [record.to_wire() for record in self.candidate],
        }
        if scenario_version is not None:
            scenario_payload["scenario_version"] = scenario_version
        return scenario_payload

    def to_run_payload(
        self,
        *,
        scenario_id: uuid.UUID,
        name: str,
        candidate_name: str,
        candidate_description: str | None = None,
        candidate_metadata: Mapping[str, JsonValue] | None = None,
        metadata: Mapping[str, JsonValue] | None = None,
        scenario_version: int | None = None,
    ) -> dict[str, Any]:
        candidate_payload: dict[str, Any] = {
            "name": candidate_name,
            "metadata": dict(candidate_metadata or {}),
        }
        if candidate_description is not None:
            candidate_payload["description"] = candidate_description
        return {
            "schema_version": RUN_SCHEMA_VERSION,
            "name": name,
            "candidate": candidate_payload,
            "metadata": dict(metadata or {}),
            "scenarios": [
                self.to_scenario_payload(
                    scenario_id=scenario_id,
                    scenario_version=scenario_version,
                )
            ],
        }


def run_repeats(
    scenario: ScenarioDocument,
    *,
    agent: ReplayAgent,
    fakes_factory: FakesFactory | None = None,
    repeats: int = DEFAULT_REPEATS,
    predicate_resolver: PredicateResolver = import_predicate,
) -> list[RepeatRecord]:
    """Run one agent against one scenario ``repeats`` times with fresh fakes."""
    if repeats < 1 or repeats > MAX_RUN_REPEATS:
        raise ValueError(f"repeats must be between 1 and {MAX_RUN_REPEATS}, got {repeats}.")
    records: list[RepeatRecord] = []
    for index in range(repeats):
        started = perf_counter()
        result = run_scenario(
            scenario,
            agent=agent,
            fakes_factory=fakes_factory,
            predicate_resolver=predicate_resolver,
        )
        latency_ms = (perf_counter() - started) * 1000.0
        records.append(
            RepeatRecord(
                index=index,
                result=result,
                latency_ms=latency_ms,
                cost_usd=_cost_from_steps(result.steps),
            )
        )
    return records


def compare_scenario(
    scenario: ScenarioDocument,
    *,
    baseline_agent: ReplayAgent,
    candidate_agent: ReplayAgent,
    baseline_fakes_factory: FakesFactory | None = None,
    candidate_fakes_factory: FakesFactory | None = None,
    repeats: int = DEFAULT_REPEATS,
    predicate_resolver: PredicateResolver = import_predicate,
) -> ScenarioComparisonResult:
    """Replay baseline and candidate ``repeats`` times and return the verdict."""
    baseline = run_repeats(
        scenario,
        agent=baseline_agent,
        fakes_factory=baseline_fakes_factory,
        repeats=repeats,
        predicate_resolver=predicate_resolver,
    )
    candidate = run_repeats(
        scenario,
        agent=candidate_agent,
        fakes_factory=candidate_fakes_factory,
        repeats=repeats,
        predicate_resolver=predicate_resolver,
    )
    verdict = decide_verdict(
        [record.result.passed for record in baseline],
        [record.result.passed for record in candidate],
    )
    return ScenarioComparisonResult(
        scenario=scenario,
        baseline=baseline,
        candidate=candidate,
        verdict=verdict,
    )
