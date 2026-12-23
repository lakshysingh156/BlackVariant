"""Comparison primitives: verdict logic and repeated baseline/candidate runs."""

from blackvariant.compare.repeats import (
    RepeatRecord,
    ScenarioComparisonResult,
    compare_scenario,
    run_repeats,
)
from blackvariant.compare.verdict import (
    DEFAULT_Z,
    Verdict,
    VerdictResult,
    aggregate_verdict,
    decide_from_counts,
    decide_verdict,
    flakiness_score,
)

__all__ = [
    "DEFAULT_Z",
    "RepeatRecord",
    "ScenarioComparisonResult",
    "Verdict",
    "VerdictResult",
    "aggregate_verdict",
    "compare_scenario",
    "decide_from_counts",
    "decide_verdict",
    "flakiness_score",
    "run_repeats",
]
