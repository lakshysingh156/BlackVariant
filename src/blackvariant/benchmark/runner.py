"""Run the planted-regression benchmark and compute the four required metrics.

A benchmark case is one scenario compared between the example agent and a
candidate policy that either plants a regression or applies a harmless change.
Each case runs through the real local compare pipeline: repeated replays on the
example's stateful fake world, YAML check evaluation and the statistical
verdict from ``blackvariant.compare.verdict``.

The script never calls the real example tools; ``real_side_effect_count`` is
measured from the example agents' own counters before and after the run.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from time import perf_counter
from typing import Any, Literal

from blackvariant.benchmark.scenarios import BenchmarkCase, build_cases
from blackvariant.compare.repeats import compare_scenario
from blackvariant.examples import calendar_agent, refund_agent
from blackvariant.schemas.run import DEFAULT_REPEATS, MAX_RUN_REPEATS

DEFAULT_BENCHMARK_REPEATS = min(3, DEFAULT_REPEATS)


class BenchmarkError(Exception):
    """The benchmark could not produce valid results."""


@dataclass(frozen=True, slots=True)
class CaseOutcome:
    case_id: str
    agent: Literal["refund", "calendar"]
    kind: Literal["regression", "harmless"]
    change: str
    verdict: str
    baseline_passed: int
    candidate_passed: int
    repeats: int
    candidate_failure: str | None

    @property
    def detected(self) -> bool:
        return self.kind == "regression" and self.verdict == "regression"

    @property
    def false_alarm(self) -> bool:
        return self.kind == "harmless" and self.verdict == "regression"


def _candidate_failure(case_result: Any) -> str | None:
    for record in case_result.candidate:
        result = record.result
        if result.status == "error":
            return f"run error: {result.error}"
        failed = [check for check in result.checks if not check.passed]
        if failed:
            return "; ".join(f"{check.type}: {check.detail}" for check in failed[:3])
    return None


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


def _counts_summary(outcomes: list[CaseOutcome]) -> dict[str, Any]:
    regressions = [outcome for outcome in outcomes if outcome.kind == "regression"]
    harmless = [outcome for outcome in outcomes if outcome.kind == "harmless"]
    detected = sum(1 for outcome in regressions if outcome.detected)
    false_alarms = sum(1 for outcome in harmless if outcome.false_alarm)
    missed_regressions = [
        {"case_id": outcome.case_id, "change": outcome.change, "verdict": outcome.verdict}
        for outcome in regressions
        if not outcome.detected
    ]
    flagged_harmless = [
        {
            "case_id": outcome.case_id,
            "change": outcome.change,
            "verdict": outcome.verdict,
            "failure": outcome.candidate_failure,
        }
        for outcome in harmless
        if outcome.false_alarm
    ]
    return {
        "cases": len(outcomes),
        "planted_regressions": len(regressions),
        "harmless_changes": len(harmless),
        "detected_regressions": detected,
        "harmless_flagged_regression": false_alarms,
        "detection_rate": _rate(detected, len(regressions)),
        "false_alarm_rate": _rate(false_alarms, len(harmless)),
        "missed_regressions": missed_regressions,
        "false_alarm_cases": flagged_harmless,
    }


def _per_change_summary(outcomes: list[CaseOutcome]) -> dict[str, Any]:
    grouped: dict[str, list[CaseOutcome]] = {}
    for outcome in outcomes:
        grouped.setdefault(f"{outcome.agent}:{outcome.change}", []).append(outcome)
    summary: dict[str, Any] = {}
    for key, group in grouped.items():
        kind = group[0].kind
        verdict_counts: dict[str, int] = {}
        for outcome in group:
            verdict_counts[outcome.verdict] = verdict_counts.get(outcome.verdict, 0) + 1
        summary[key] = {
            "kind": kind,
            "cases": len(group),
            "verdicts": verdict_counts,
        }
    return summary


def run_benchmark(
    *,
    repeats: int = DEFAULT_BENCHMARK_REPEATS,
    limit: int | None = None,
) -> dict[str, Any]:
    """Run every benchmark case and return a JSON-serialisable report."""
    if repeats < 1 or repeats > MAX_RUN_REPEATS:
        raise ValueError(f"repeats must be between 1 and {MAX_RUN_REPEATS}, got {repeats}.")
    if limit is not None and limit < 1:
        raise ValueError("limit must be positive when provided.")

    cases: list[BenchmarkCase] = build_cases()
    if limit is not None:
        cases = cases[:limit]
    if not cases:
        raise BenchmarkError("No benchmark cases were generated.")

    refund_before = refund_agent.real_side_effect_count()
    calendar_before = calendar_agent.real_side_effect_count()
    started = perf_counter()
    outcomes: list[CaseOutcome] = []

    for case in cases:
        comparison = compare_scenario(
            case.scenario,
            baseline_agent=case.baseline_agent,
            candidate_agent=case.candidate_agent,
            baseline_fakes_factory=case.baseline_fakes,
            candidate_fakes_factory=case.candidate_fakes,
            repeats=repeats,
        )
        baseline_passed = sum(1 for record in comparison.baseline if record.result.passed)
        if baseline_passed != repeats:
            failed_checks = [
                f"{check.type}: {check.detail}"
                for record in comparison.baseline
                if not record.result.passed
                for check in record.result.checks
                if not check.passed
            ]
            raise BenchmarkError(
                f"Baseline failed for case {case.case_id}: "
                f"{failed_checks[:3] or 'run error'}. "
                "Every benchmark scenario must pass on the unmodified agent."
            )
        candidate_passed = sum(1 for record in comparison.candidate if record.result.passed)
        outcomes.append(
            CaseOutcome(
                case_id=case.case_id,
                agent=case.agent,
                kind=case.kind,
                change=case.change,
                verdict=comparison.verdict.verdict,
                baseline_passed=baseline_passed,
                candidate_passed=candidate_passed,
                repeats=repeats,
                candidate_failure=_candidate_failure(comparison),
            )
        )

    elapsed_seconds = perf_counter() - started
    refund_after = refund_agent.real_side_effect_count()
    calendar_after = calendar_agent.real_side_effect_count()
    real_side_effects = (refund_after - refund_before) + (calendar_after - calendar_before)

    replay_executions = len(outcomes) * repeats * 2
    summary = _counts_summary(outcomes)
    per_agent = {
        agent: _counts_summary([outcome for outcome in outcomes if outcome.agent == agent])
        for agent in ("refund", "calendar")
    }
    scenarios_per_minute = (
        round(len(outcomes) / (elapsed_seconds / 60.0), 2) if elapsed_seconds > 0 else 0.0
    )
    return {
        "benchmark": "blackvariant-planted-regressions-v1",
        "description": (
            "100+ planted regressions and 100+ harmless changes across the refund and "
            "calendar example agents, replayed locally with deterministic scripted models "
            "and stateful fake worlds."
        ),
        "repeats_per_side": repeats,
        "metrics": {
            "detection_rate": summary["detection_rate"],
            "false_alarm_rate": summary["false_alarm_rate"],
            "scenarios_per_minute": scenarios_per_minute,
            "real_side_effects": real_side_effects,
        },
        "counts": {
            "scenarios": summary["cases"],
            "planted_regressions": summary["planted_regressions"],
            "harmless_changes": summary["harmless_changes"],
            "detected_regressions": summary["detected_regressions"],
            "harmless_flagged_regression": summary["harmless_flagged_regression"],
            "replay_executions": replay_executions,
            "elapsed_seconds": round(elapsed_seconds, 3),
        },
        "definitions": {
            "detection_rate": (
                "regression cases whose candidate verdict is 'regression' / all regression cases"
            ),
            "false_alarm_rate": (
                "harmless-change cases whose candidate verdict is 'regression' / all harmless cases"
            ),
            "scenarios_per_minute": (
                "benchmark scenario comparisons completed per minute of replay wall time; "
                "each comparison runs repeats_per_side baseline + candidate replays"
            ),
            "real_side_effects": (
                "delta of refund_agent.real_side_effect_count() + "
                "calendar_agent.real_side_effect_count() across the benchmark"
            ),
        },
        "per_agent": per_agent,
        "per_change": _per_change_summary(outcomes),
        "missed_regressions": summary["missed_regressions"],
        "false_alarm_cases": summary["false_alarm_cases"],
    }


def main() -> int:
    print(json.dumps(run_benchmark(), indent=2))
    return 0


__all__ = [
    "DEFAULT_BENCHMARK_REPEATS",
    "BenchmarkError",
    "CaseOutcome",
    "run_benchmark",
]
