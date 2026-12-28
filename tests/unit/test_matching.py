"""Tool-call matching: strategy semantics, selection order and property tests."""

from copy import deepcopy
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from blackvariant.schemas.scenario import MatchStrategy, RecordedCall
from blackvariant.sim.matching import MatchOutcome, match_tool_call

JSON_SCALARS = (
    st.none()
    | st.booleans()
    | st.integers(min_value=-1000, max_value=1000)
    | st.floats(allow_nan=False, allow_infinity=False, width=32)
    | st.text(max_size=8)
)
JSON_VALUES = st.recursive(
    JSON_SCALARS,
    lambda children: (
        st.lists(children, max_size=4)
        | st.dictionaries(st.text(alphabet="abcxyz_", min_size=1, max_size=5), children, max_size=4)
    ),
    max_leaves=12,
)
ARGUMENT_DICTS = st.dictionaries(
    st.text(alphabet="abcxyz_", min_size=1, max_size=5), JSON_VALUES, max_size=4
)
NAMES = st.text(alphabet="ab", min_size=1, max_size=2)
STRATEGIES: tuple[MatchStrategy, ...] = ("strict", "exact", "fuzzy")


def _call(name: str = "get_order", arguments: dict[str, Any] | None = None) -> RecordedCall:
    return RecordedCall(name=name, arguments=arguments or {}, result={"ok": True})


def test_strict_requires_raw_equality() -> None:
    recorded = [_call(arguments={"order_id": "ORD-1001", "amount": 4999})]
    same = match_tool_call(
        "get_order", {"order_id": "ORD-1001", "amount": 4999}, recorded, strategy="strict"
    )
    assert same.matched
    assert same.index == 0
    assert same.strategy == "strict"

    # Key order does not matter for any of the strategies.
    assert match_tool_call(
        "get_order", {"amount": 4999, "order_id": "ORD-1001"}, recorded, strategy="strict"
    ).matched
    assert (
        match_tool_call(
            "get_order", {"order_id": " ORD-1001 ", "amount": 4999}, recorded, strategy="strict"
        ).matched
        is False
    )
    assert (
        match_tool_call(
            "get_order", {"order_id": "ORD-1001", "amount": 4999.0}, recorded, strategy="strict"
        ).matched
        is False
    )
    assert (
        match_tool_call("get_order", {"order_id": "ORD-1001"}, recorded, strategy="strict").matched
        is False
    )
    assert (
        match_tool_call(
            "get_order",
            {"order_id": "ORD-1001", "amount": 4999, "extra": 1},
            recorded,
            strategy="strict",
        ).matched
        is False
    )


def test_exact_normalises_whitespace_and_numbers_both_ways() -> None:
    recorded = [_call(arguments={"reason": "  customer   request\n", "amount": 4999, "ok": True})]
    assert match_tool_call(
        "get_order",
        {"reason": "customer request", "amount": 4999.0, "ok": True},
        recorded,
        strategy="exact",
    ).matched
    assert match_tool_call(
        "get_order",
        {"reason": "  customer request ", "amount": 4999, "ok": True},
        recorded,
        strategy="exact",
    ).matched
    # Case still matters for exact.
    assert not match_tool_call(
        "get_order",
        {"reason": "Customer request", "amount": 4999, "ok": True},
        recorded,
        strategy="exact",
    ).matched
    # Missing or extra keys do not match.
    assert not match_tool_call(
        "get_order",
        {"reason": "customer request", "amount": 4999},
        recorded,
        strategy="exact",
    ).matched


def test_bool_is_never_equal_to_a_number() -> None:
    for strategy in STRATEGIES:
        assert (
            match_tool_call("t", {"n": 1}, [_call("t", {"n": True})], strategy=strategy).matched
            is False
        )
        assert (
            match_tool_call("t", {"n": False}, [_call("t", {"n": 0})], strategy=strategy).matched
            is False
        )
        assert (
            match_tool_call("t", {"n": True}, [_call("t", {"n": True})], strategy=strategy).matched
            is True
        )


def test_fuzzy_allows_supersets_case_and_whitespace() -> None:
    recorded = [
        _call(
            "refund_order",
            {
                "order_id": "ORD-1001",
                "amount_cents": 4999,
                "reason": "Customer   Request",
                "meta": {"source": "web", "priority": 2},
            },
        )
    ]
    partial = {
        "order_id": " ord-1001 ",
        "reason": "customer request",
        "meta": {"source": "WEB"},
    }
    matched = match_tool_call("refund_order", partial, recorded, strategy="fuzzy")
    assert matched.matched
    assert matched.index == 0
    assert match_tool_call("refund_order", {}, recorded, strategy="fuzzy").matched
    # Extra invoked keys are not allowed by fuzzy.
    assert not match_tool_call(
        "refund_order", {**partial, "unexpected": 1}, recorded, strategy="fuzzy"
    ).matched
    # Nested lists still require equal length and order.
    nested = [_call("t", {"items": ["a", "b"]})]
    assert not match_tool_call("t", {"items": ["a"]}, nested, strategy="fuzzy").matched
    assert match_tool_call("t", {"items": ["A", " b "]}, nested, strategy="fuzzy").matched
    assert not match_tool_call("t", {"items": ["b", "a"]}, nested, strategy="fuzzy").matched


def test_nested_dicts_exact_and_strict_require_same_keys() -> None:
    recorded = [_call("t", {"meta": {"a": 1, "b": 2}})]
    for strategy in ("strict", "exact"):
        assert match_tool_call("t", {"meta": {"a": 1, "b": 2}}, recorded, strategy=strategy).matched
        assert (
            match_tool_call("t", {"meta": {"a": 1}}, recorded, strategy=strategy).matched is False
        )
    assert match_tool_call("t", {"meta": {"a": 1}}, recorded, strategy="fuzzy").matched


def test_selection_returns_first_matching_index_in_original_sequence() -> None:
    recorded = [
        _call("other", {"x": 1}),
        _call("t", {"x": 1}),
        _call("t", {"x": 2}),
        _call("t", {"x": 1}),
    ]
    outcome = match_tool_call("t", {"x": 1}, recorded, strategy="exact")
    assert outcome.matched
    assert outcome.index == 1
    second = match_tool_call("t", {"x": 2}, recorded, strategy="exact")
    assert second.index == 2


def test_no_match_outcomes_and_reasons() -> None:
    recorded = [_call("t", {"x": 1})]
    wrong_name = match_tool_call("other", {"x": 1}, recorded)
    assert wrong_name == MatchOutcome(
        matched=False,
        index=None,
        strategy="exact",
        reason="no recorded call exists for tool 'other'.",
    )
    wrong_args = match_tool_call("t", {"x": 2}, recorded, strategy="fuzzy")
    assert not wrong_args.matched
    assert wrong_args.index is None
    assert "did not match" in wrong_args.reason or "no recorded call" in wrong_args.reason

    empty = match_tool_call("t", {"x": 1}, [])
    assert not empty.matched
    assert empty.index is None


def test_unknown_strategy_is_a_value_error() -> None:
    with pytest.raises(ValueError, match="Unknown match strategy"):
        match_tool_call("t", {}, [], strategy="loose")  # type: ignore[arg-type]


def test_inputs_are_not_mutated() -> None:
    recorded_args = {"nested": {"items": [1, 2, 3]}, "x": "a"}
    invoked = {"nested": {"items": [1, 2, 3]}, "x": "a"}
    recorded_before = deepcopy(recorded_args)
    invoked_before = deepcopy(invoked)
    calls = [_call("t", recorded_args)]
    match_tool_call("t", invoked, calls, strategy="fuzzy")
    assert recorded_args == recorded_before
    assert invoked == invoked_before
    assert calls[0].arguments == recorded_before


@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(ARGUMENT_DICTS, NAMES, st.sampled_from(list(STRATEGIES)))
def test_identical_arguments_always_match_at_any_strategy(
    arguments: dict[str, Any], name: str, strategy: Any
) -> None:
    calls = [_call("other-tool", {"x": 1}), _call(name, arguments)]
    outcome = match_tool_call(name, deepcopy(arguments), calls, strategy=strategy)
    assert outcome.matched
    assert outcome.index == 1
    assert outcome.strategy == strategy


@given(ARGUMENT_DICTS, st.sampled_from(STRATEGIES))
def test_determinism_and_index_bounds(arguments: dict[str, Any], strategy: Any) -> None:
    calls = [_call("a", arguments), _call("b", {"x": 1}), _call("a", arguments)]
    first = match_tool_call("a", arguments, calls, strategy=strategy)
    second = match_tool_call("a", arguments, calls, strategy=strategy)
    assert first == second
    if first.matched:
        assert first.index is not None
        assert 0 <= first.index < len(calls)
        assert calls[first.index].name == "a"
    else:
        assert first.index is None


@given(ARGUMENT_DICTS, st.sampled_from(STRATEGIES))
def test_tool_name_must_match_exactly(arguments: dict[str, Any], strategy: Any) -> None:
    calls = [_call("right", arguments)]
    assert match_tool_call("wrong", arguments, calls, strategy=strategy).matched is False


@given(ARGUMENT_DICTS, JSON_VALUES)
def test_fuzzy_accepts_supersets_where_exact_and_strict_do_not(
    arguments: dict[str, Any], extra: Any
) -> None:
    recorded_args = {"__extra__": extra, **arguments}
    calls = [_call("t", recorded_args)]
    assert match_tool_call("t", arguments, calls, strategy="fuzzy").matched
    if "__extra__" not in arguments:
        assert match_tool_call("t", arguments, calls, strategy="exact").matched is False
        assert match_tool_call("t", arguments, calls, strategy="strict").matched is False


@given(st.text(max_size=20), st.text(max_size=20), st.sampled_from(list(STRATEGIES)))
def test_string_matching_properties_for_exact_and_fuzzy(
    left: str, right: str, strategy: Any
) -> None:
    calls = [_call("t", {"s": left})]
    outcome = match_tool_call("t", {"s": right}, calls, strategy=strategy)
    if strategy in ("exact", "fuzzy") and " ".join(left.split()) == " ".join(right.split()):
        assert outcome.matched
    if strategy == "strict" and left == right:
        assert outcome.matched
    if strategy == "strict" and left != right:
        assert not outcome.matched
