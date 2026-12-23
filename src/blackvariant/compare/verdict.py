"""Statistical verdict for repeated scenario replays.

One scenario is replayed N times at baseline and N times with the candidate
change. Only pass/fail outcomes matter here; this module has no I/O and makes
no assumptions about checks, tools or models.

Decision rules
--------------
``flakiness_score`` is the baseline Bernoulli pass/fail variance ``p(1-p)``
scaled by 4 so it lies in ``[0, 1]``. It is zero when every baseline repeat
agrees (all pass or all fail) and one when baseline passes exactly half the
time.

- A stable baseline (all repeats agree) is a deterministic contract: any
  candidate pass-rate change is a regression (lower) or an improvement
  (higher), and no change is a pass.
- A mixed baseline is flaky. Changes are only called regressions or
  improvements when the pass-rate difference exceeds the approximate 95%
  sampling margin of two independent proportions. Otherwise the verdict is
  ``flaky`` and the scenario is quarantined instead of blocking the release.

Only ``regression`` blocks a release. Flaky scenarios are reported and
quarantined so baseline noise cannot fail a change.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import sqrt
from typing import Literal

Verdict = Literal["pass", "regression", "flaky", "improved"]

DEFAULT_Z = 1.96
_FLAKY_VERDICTS: frozenset[Verdict] = frozenset({"flaky"})
_BLOCKING_VERDICTS: frozenset[Verdict] = frozenset({"regression"})


@dataclass(frozen=True, slots=True)
class VerdictResult:
    verdict: Verdict
    baseline_repeats: int
    candidate_repeats: int
    baseline_passed: int
    candidate_passed: int
    baseline_pass_rate: float
    candidate_pass_rate: float
    flakiness_score: float
    noise_margin: float
    reason: str

    @property
    def blocks_release(self) -> bool:
        return self.verdict in _BLOCKING_VERDICTS

    @property
    def quarantined(self) -> bool:
        return self.verdict in _FLAKY_VERDICTS


def _validate_counts(passed: int, total: int, label: str) -> None:
    if total < 1:
        raise ValueError(f"{label} repeats must be at least 1.")
    if passed < 0 or passed > total:
        raise ValueError(f"{label} passed count must be between 0 and {total}.")


def flakiness_score(baseline_passed: int, baseline_total: int) -> float:
    """Baseline variance p(1-p), scaled to [0, 1] and rounded to 4 decimals."""
    _validate_counts(baseline_passed, baseline_total, "baseline")
    p = baseline_passed / baseline_total
    return round(4.0 * p * (1.0 - p), 4)


def decide_from_counts(
    *,
    baseline_passed: int,
    baseline_total: int,
    candidate_passed: int,
    candidate_total: int,
    z: float = DEFAULT_Z,
) -> VerdictResult:
    """Compute the statistical verdict from pass counts."""
    _validate_counts(baseline_passed, baseline_total, "baseline")
    _validate_counts(candidate_passed, candidate_total, "candidate")
    if z <= 0:
        raise ValueError("z must be positive.")

    p_b = baseline_passed / baseline_total
    p_c = candidate_passed / candidate_total
    delta = p_c - p_b
    score = flakiness_score(baseline_passed, baseline_total)
    baseline_stable = baseline_passed in (0, baseline_total)

    if baseline_stable:
        margin = 0.0
        if delta < 0:
            verdict: Verdict = "regression"
            reason = (
                f"Pass rate fell from {baseline_passed}/{baseline_total} to "
                f"{candidate_passed}/{candidate_total} against a stable baseline."
            )
        elif delta > 0:
            verdict = "improved"
            reason = (
                f"Pass rate rose from {baseline_passed}/{baseline_total} to "
                f"{candidate_passed}/{candidate_total}."
            )
        else:
            verdict = "pass"
            reason = (
                f"Pass rate unchanged at {candidate_passed}/{candidate_total} "
                "against a stable baseline."
            )
    else:
        variance = p_b * (1.0 - p_b) / baseline_total + p_c * (1.0 - p_c) / candidate_total
        margin = z * sqrt(variance)
        baseline_label = (
            f"Baseline is flaky ({baseline_passed}/{baseline_total} passes, score {score:.2f}); "
        )
        if delta < -margin:
            verdict = "regression"
            reason = (
                f"{baseline_label}pass rate fell to {candidate_passed}/"
                f"{candidate_total}, beyond noise margin {margin:.2f}."
            )
        elif delta > margin:
            verdict = "improved"
            reason = (
                f"{baseline_label}pass rate rose to {candidate_passed}/"
                f"{candidate_total}, beyond noise margin {margin:.2f}."
            )
        else:
            verdict = "flaky"
            reason = (
                f"{baseline_label}{candidate_passed}/{candidate_total} is within "
                f"noise margin {margin:.2f}. Quarantined."
            )

    return VerdictResult(
        verdict=verdict,
        baseline_repeats=baseline_total,
        candidate_repeats=candidate_total,
        baseline_passed=baseline_passed,
        candidate_passed=candidate_passed,
        baseline_pass_rate=p_b,
        candidate_pass_rate=p_c,
        flakiness_score=score,
        noise_margin=margin,
        reason=reason,
    )


def decide_verdict(
    baseline: Sequence[bool],
    candidate: Sequence[bool],
    *,
    z: float = DEFAULT_Z,
) -> VerdictResult:
    """Compute the verdict from per-repeat pass/fail outcomes."""
    if not baseline:
        raise ValueError("baseline must contain at least one repeat.")
    if not candidate:
        raise ValueError("candidate must contain at least one repeat.")
    return decide_from_counts(
        baseline_passed=sum(1 for passed in baseline if passed),
        baseline_total=len(baseline),
        candidate_passed=sum(1 for passed in candidate if passed),
        candidate_total=len(candidate),
        z=z,
    )


def aggregate_verdict(verdicts: Iterable[Verdict]) -> Verdict:
    """Roll scenario verdicts up into one run verdict.

    Severity order: regression, flaky, improved, pass. Empty input is rejected
    because a run must contain at least one scenario.
    """
    seen: set[Verdict] = set()
    for verdict in verdicts:
        if verdict not in ("pass", "regression", "flaky", "improved"):
            raise ValueError(f"Unknown verdict: {verdict!r}.")
        seen.add(verdict)
    if not seen:
        raise ValueError("At least one scenario verdict is required.")
    if "regression" in seen:
        return "regression"
    if "flaky" in seen:
        return "flaky"
    if "improved" in seen:
        return "improved"
    return "pass"
