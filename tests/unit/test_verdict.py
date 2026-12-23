"""Example tests for the verdict interface and edge cases."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from blackvariant.compare.verdict import (
    aggregate_verdict,
    decide_from_counts,
    decide_verdict,
    flakiness_score,
)


@pytest.mark.parametrize(
    ("baseline", "candidate", "expected"),
    [
        ([True] * 5, [True] * 5, "pass"),
        ([True] * 5, [False] * 5, "regression"),
        ([True] * 5, [True, True, True, True, False], "regression"),
        ([False] * 5, [False] * 5, "pass"),
        ([False] * 5, [True, False, False, False, False], "improved"),
        ([False] * 5, [True] * 5, "improved"),
        ([True, True, True, False, False], [True, True, True, True, True], "flaky"),
        ([True, True, True, False, False], [False, False, False, False, False], "regression"),
        ([True, True, False, False, False], [True] * 5, "improved"),
        ([True, True, True, False, False], [True, True, False, False, False], "flaky"),
        ([True] * 20, [True] * 10 + [False] * 10, "regression"),
    ],
)
def test_verdict_decision_table(baseline: list[bool], candidate: list[bool], expected: str) -> None:
    result = decide_verdict(baseline, candidate)
    assert result.verdict == expected
    assert result.blocks_release is (expected == "regression")
    assert result.quarantined is (expected == "flaky")
    assert result.reason


def test_flakiness_score_is_normalised_baseline_variance() -> None:
    assert flakiness_score(0, 5) == 0.0
    assert flakiness_score(5, 5) == 0.0
    assert flakiness_score(1, 5) == 0.64
    assert flakiness_score(4, 5) == 0.64
    assert flakiness_score(2, 5) == 0.96
    assert flakiness_score(3, 5) == 0.96
    assert flakiness_score(5, 10) == 1.0


def test_flaky_baseline_requires_change_beyond_noise_for_verdict() -> None:
    # 3/5 -> 1/5 differs by 0.4, below the 0.55 margin at N=5.
    flaky = decide_from_counts(
        baseline_passed=3, baseline_total=5, candidate_passed=1, candidate_total=5
    )
    assert flaky.verdict == "flaky"
    assert flaky.noise_margin == pytest.approx(0.5544, abs=1e-3)
    assert "Quarantined" in flaky.reason

    # 3/5 -> 0/5 differs by 0.6, beyond the margin.
    regression = decide_from_counts(
        baseline_passed=3, baseline_total=5, candidate_passed=0, candidate_total=5
    )
    assert regression.verdict == "regression"
    assert regression.baseline_pass_rate == 0.6
    assert regression.candidate_pass_rate == 0.0


def test_stable_baseline_never_reports_flaky() -> None:
    result = decide_from_counts(
        baseline_passed=5, baseline_total=5, candidate_passed=4, candidate_total=5
    )
    assert result.verdict == "regression"
    assert result.flakiness_score == 0.0
    assert result.noise_margin == 0.0
    assert "stable baseline" in result.reason


def test_default_z_matches_95_percent_normal_margin() -> None:
    # p_b = 0.5, p_c = 0.5, n=20 each: se = sqrt(0.25/20 + 0.25/20) = 0.1581
    result = decide_from_counts(
        baseline_passed=10, baseline_total=20, candidate_passed=10, candidate_total=20
    )
    assert result.noise_margin == pytest.approx(1.96 * (0.025**0.5), rel=1e-9)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"baseline_passed": -1, "baseline_total": 5}, "baseline passed count"),
        ({"baseline_passed": 6, "baseline_total": 5}, "baseline passed count"),
        ({"baseline_passed": 0, "baseline_total": 0}, "baseline repeats"),
        ({"candidate_passed": -1, "candidate_total": 5}, "candidate passed count"),
        ({"candidate_passed": 6, "candidate_total": 5}, "candidate passed count"),
        ({"candidate_passed": 0, "candidate_total": 0}, "candidate repeats"),
    ],
)
def test_invalid_counts_are_rejected(kwargs: dict[str, int], message: str) -> None:
    base = {
        "baseline_passed": 2,
        "baseline_total": 5,
        "candidate_passed": 2,
        "candidate_total": 5,
    }
    base.update(kwargs)
    with pytest.raises(ValueError, match=message):
        decide_from_counts(**base)


def test_empty_outcomes_and_non_positive_z_are_rejected() -> None:
    with pytest.raises(ValueError, match="baseline"):
        decide_verdict([], [True])
    with pytest.raises(ValueError, match="candidate"):
        decide_verdict([True], [])
    with pytest.raises(ValueError, match="z must be positive"):
        decide_from_counts(
            baseline_passed=1,
            baseline_total=2,
            candidate_passed=1,
            candidate_total=2,
            z=0,
        )


def test_aggregate_verdict_severity_order() -> None:
    assert aggregate_verdict(["pass", "improved"]) == "improved"
    assert aggregate_verdict(["pass", "improved", "flaky"]) == "flaky"
    assert aggregate_verdict(["flaky", "regression", "improved"]) == "regression"
    assert aggregate_verdict(["pass", "pass"]) == "pass"
    with pytest.raises(ValueError, match="At least one"):
        aggregate_verdict([])
    with pytest.raises(ValueError, match="Unknown verdict"):
        aggregate_verdict(["bogus"])  # type: ignore[list-item]


nonempty_bools = st.lists(st.booleans(), min_size=1, max_size=25)


@given(baseline=nonempty_bools, candidate=nonempty_bools)
def test_verdict_is_deterministic_and_consistent_with_rates(
    baseline: list[bool], candidate: list[bool]
) -> None:
    first = decide_verdict(baseline, candidate)
    second = decide_verdict(baseline, candidate)
    assert first == second
    b_rate = sum(baseline) / len(baseline)
    c_rate = sum(candidate) / len(candidate)
    if first.verdict == "regression":
        assert c_rate < b_rate
    elif first.verdict == "improved":
        assert c_rate > b_rate
    elif first.verdict == "pass":
        assert c_rate == b_rate
        assert first.flakiness_score == 0.0
    else:
        assert 0 < sum(baseline) < len(baseline)
        assert 0.0 < first.flakiness_score <= 1.0


@given(baseline=nonempty_bools)
def test_identical_candidate_never_regresses_and_only_flaky_baseline_is_flaky(
    baseline: list[bool],
) -> None:
    result = decide_verdict(baseline, baseline)
    mixed = 0 < sum(baseline) < len(baseline)
    assert result.verdict == ("flaky" if mixed else "pass")
    assert result.blocks_release is False
    assert result.quarantined is mixed


@given(baseline=nonempty_bools, candidate=nonempty_bools)
def test_swapping_sides_flips_regression_and_improvement(
    baseline: list[bool], candidate: list[bool]
) -> None:
    forward = decide_verdict(baseline, candidate)
    backward = decide_verdict(candidate, baseline)
    opposite = {"regression": "improved", "improved": "regression"}
    if forward.verdict in opposite:
        # A mixed baseline on the reverse side can be quarantined instead.
        if backward.baseline_passed not in (0, backward.baseline_repeats):
            assert backward.verdict in {opposite[forward.verdict], "flaky"}
        else:
            assert backward.verdict == opposite[forward.verdict]


@given(total=st.integers(min_value=1, max_value=50))
def test_flakiness_score_bounds_and_symmetry(total: int) -> None:
    for passed in range(total + 1):
        score = flakiness_score(passed, total)
        assert 0.0 <= score <= 1.0
        assert score == flakiness_score(total - passed, total)
        assert (score == 0.0) == (passed in (0, total))
