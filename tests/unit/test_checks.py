"""World-state helpers and YAML success-check evaluation."""

from typing import Any

import pytest

from blackvariant.schemas.scenario import (
    AnswerMatchesCheck,
    MaxStepsCheck,
    PythonCheck,
    StateEqualsCheck,
    ToolCalledCheck,
    ToolNotCalledCheck,
)
from blackvariant.sim.checks import (
    CheckContext,
    CheckResult,
    PythonPredicateError,
    evaluate_checks,
    import_predicate,
)
from blackvariant.sim.state import (
    StatePathError,
    json_contains,
    json_equal,
    lookup_path,
)

STEPS: list[dict[str, Any]] = [
    {"type": "model_call", "index": 0},
    {
        "type": "tool_call",
        "index": 1,
        "name": "get_order",
        "arguments": {"order_id": "ORD-1001", "meta": {"a": 1, "b": 2}},
        "status": "ok",
        "result": {"order_id": "ORD-1001"},
    },
    {
        "type": "tool_call",
        "index": 2,
        "name": "refund_order",
        "arguments": {"order_id": "ORD-1001", "amount_cents": 4999},
        "status": "error",
        "error": "ToolError: refused",
    },
    {"type": "model_call", "index": 3},
    {"type": "model_call", "index": 4},
]

WORLD: dict[str, Any] = {
    "orders": {
        "ORD-1001": {"refunded_cents": 4999, "status": "refunded"},
        "ORD-1002": {"refunded_cents": 0, "status": "shipped"},
    },
    "items": [{"id": "a"}, {"id": "b"}],
    "count": 2,
}


def test_lookup_path_resolves_dicts_lists_and_missing() -> None:
    assert lookup_path(WORLD, "orders.ORD-1001.refunded_cents") == (True, 4999)
    assert lookup_path(WORLD, "items.0.id") == (True, "a")
    assert lookup_path(WORLD, "items.1") == (True, {"id": "b"})
    assert lookup_path(WORLD, "orders.ORD-9999") == (False, None)
    assert lookup_path(WORLD, "items.5") == (False, None)
    assert lookup_path(WORLD, "items.abc") == (False, None)
    assert lookup_path(WORLD, "items.01") == (False, None)
    assert lookup_path(WORLD, "count.sub") == (False, None)
    assert lookup_path({}, "anything") == (False, None)
    with pytest.raises(StatePathError):
        lookup_path(WORLD, "bad..path")
    with pytest.raises(StatePathError):
        lookup_path(WORLD, "")
    with pytest.raises(StatePathError):
        lookup_path(WORLD, "has space")


def test_json_equal_semantics() -> None:
    assert json_equal(1, 1.0)
    assert json_equal({"a": [1, 2]}, {"a": [1.0, 2]})
    assert not json_equal(True, 1)
    assert not json_equal(False, 0)
    assert json_equal(True, True)
    assert not json_equal(None, 0)
    assert not json_equal("1", 1)
    assert not json_equal({"a": 1}, {"a": 1, "b": 2})
    assert not json_equal([1, 2], [2, 1])
    assert json_equal((1, 2), [1, 2])


def test_json_contains_partial_nested() -> None:
    actual = {"a": {"b": 1, "c": 2}, "list": [{"x": 1, "y": 2}], "extra": True}
    assert json_contains({"a": {"b": 1}}, actual)
    assert json_contains({"list": [{"x": 1}]}, actual)
    assert not json_contains({"a": {"b": 1, "missing": 0}}, actual)
    assert not json_contains({"list": [{"x": 1}, {"x": 2}]}, actual)
    assert not json_contains({"a": 1}, actual)
    assert json_contains({}, actual)


def _context(
    *,
    steps: list[dict[str, Any]] | None = None,
    final_answer: str | None = "Refunded $49.99 (USD) for order ORD-1001.",
    world_state: dict[str, Any] | None = None,
    run_error: str | None = None,
) -> CheckContext:
    return CheckContext(
        steps=steps if steps is not None else STEPS,
        final_answer=final_answer,
        world_state=world_state if world_state is not None else WORLD,
        run_error=run_error,
    )


def _one(check: Any, context: CheckContext | None = None, resolver: Any = None) -> CheckResult:
    kwargs: dict[str, Any] = {
        "steps": (context or _context()).steps,
        "final_answer": (context or _context()).final_answer,
        "world_state": (context or _context()).world_state,
        "run_error": (context or _context()).run_error,
    }
    if resolver is not None:
        kwargs["predicate_resolver"] = resolver
    results = evaluate_checks([check], **kwargs)
    assert len(results) == 1
    return results[0]


def test_tool_called_with_and_without_args() -> None:
    passed = _one(ToolCalledCheck(type="tool_called", name="get_order"))
    assert passed.passed
    assert "step 1" in passed.detail

    partial = _one(
        ToolCalledCheck(
            type="tool_called", name="get_order", args={"meta": {"a": 1}}, mode="partial"
        )
    )
    assert partial.passed

    exact = _one(
        ToolCalledCheck(
            type="tool_called",
            name="get_order",
            args={"meta": {"a": 1, "b": 2}, "order_id": "ORD-1001"},
            mode="exact",
        )
    )
    assert exact.passed

    exact_superset = _one(
        ToolCalledCheck(
            type="tool_called",
            name="get_order",
            args={"order_id": "ORD-1001"},
            mode="exact",
        )
    )
    assert not exact_superset.passed
    assert "exact" in exact_superset.detail

    exact_subset = _one(
        ToolCalledCheck(
            type="tool_called",
            name="get_order",
            args={"order_id": "ORD-1001", "meta": {"a": 1, "b": 2, "c": 3}},
            mode="exact",
        )
    )
    assert not exact_subset.passed

    wrong_args = _one(
        ToolCalledCheck(type="tool_called", name="get_order", args={"order_id": "ORD-1002"})
    )
    assert not wrong_args.passed
    assert "no call matched" in wrong_args.detail

    absent = _one(ToolCalledCheck(type="tool_called", name="delete_account"))
    assert not absent.passed
    assert "was not called" in absent.detail

    # Calls that errored still count as calls.
    errored = _one(
        ToolCalledCheck(type="tool_called", name="refund_order", args={"amount_cents": 4999})
    )
    assert errored.passed


def test_tool_not_called() -> None:
    passed = _one(ToolNotCalledCheck(type="tool_not_called", name="refund_order_extra"))
    assert passed.passed
    failed = _one(ToolNotCalledCheck(type="tool_not_called", name="refund_order"))
    assert not failed.passed
    assert "step(s) 2" in failed.detail


def test_state_equals() -> None:
    passed = _one(
        StateEqualsCheck(type="state_equals", path="orders.ORD-1001.refunded_cents", value=4999)
    )
    assert passed.passed
    numeric = _one(
        StateEqualsCheck(type="state_equals", path="orders.ORD-1001.refunded_cents", value=4999.0)
    )
    assert numeric.passed
    list_item = _one(StateEqualsCheck(type="state_equals", path="items.1.id", value="b"))
    assert list_item.passed
    whole = _one(
        StateEqualsCheck(
            type="state_equals",
            path="orders.ORD-1002",
            value={"refunded_cents": 0, "status": "shipped"},
        )
    )
    assert whole.passed

    mismatch = _one(
        StateEqualsCheck(type="state_equals", path="orders.ORD-1001.refunded_cents", value=0)
    )
    assert not mismatch.passed
    assert "expected 0" in mismatch.detail

    missing = _one(StateEqualsCheck(type="state_equals", path="orders.nope", value=1))
    assert not missing.passed
    assert "not found" in missing.detail

    null_value = _one(StateEqualsCheck(type="state_equals", path="orders", value=None))
    assert not null_value.passed


def test_max_steps_boundary() -> None:
    assert _one(MaxStepsCheck(type="max_steps", value=5)).passed
    assert not _one(MaxStepsCheck(type="max_steps", value=4)).passed
    assert "exceeding the limit of 4" in _one(MaxStepsCheck(type="max_steps", value=4)).detail
    assert _one(MaxStepsCheck(type="max_steps", value=100), _context(steps=[])).passed


def test_answer_matches() -> None:
    passed = _one(
        AnswerMatchesCheck(
            type="answer_matches", pattern=r"^Refunded \$49\.99 \(USD\) for order ORD-1001\.$"
        )
    )
    assert passed.passed
    searched = _one(AnswerMatchesCheck(type="answer_matches", pattern="ORD-1001"))
    assert searched.passed
    failed = _one(AnswerMatchesCheck(type="answer_matches", pattern="^Refunded \\$10"))
    assert not failed.passed
    assert "did not match" in failed.detail
    no_answer = _one(
        AnswerMatchesCheck(type="answer_matches", pattern=".*"),
        _context(final_answer=None),
    )
    assert not no_answer.passed
    assert "no final answer" in no_answer.detail


def test_python_predicate_outcomes() -> None:
    def resolver(spec: str) -> Any:
        table = {
            "ok:true": lambda ctx: True,
            "ok:false": lambda ctx: False,
            "ok:detail": lambda ctx: (False, "custom detail"),
            "ok:bad": lambda ctx: "yes",
            "ok:tuple_bad": lambda ctx: (1, "x"),
            "ok:raises": lambda ctx: (_ for _ in ()).throw(ValueError("boom")),
            "ok:inspect": lambda ctx: (
                ctx.final_answer is not None and len(ctx.steps) == 5 and ctx.world_state == WORLD,
                "inspected",
            ),
        }
        if spec == "ok:missing":
            raise PythonPredicateError("no such predicate")
        return table[spec]

    check = PythonCheck(type="python", predicate="ok:true")
    assert _one(check, resolver=resolver).passed
    assert not _one(PythonCheck(type="python", predicate="ok:false"), resolver=resolver).passed
    detail = _one(PythonCheck(type="python", predicate="ok:detail"), resolver=resolver)
    assert not detail.passed
    assert detail.detail == "custom detail"
    inspected = _one(PythonCheck(type="python", predicate="ok:inspect"), resolver=resolver)
    assert inspected.passed
    assert inspected.detail == "inspected"

    bad = _one(PythonCheck(type="python", predicate="ok:bad"), resolver=resolver)
    assert not bad.passed
    assert "must return bool" in bad.detail
    tuple_bad = _one(PythonCheck(type="python", predicate="ok:tuple_bad"), resolver=resolver)
    assert not tuple_bad.passed
    assert "must return bool" in tuple_bad.detail

    raises = _one(PythonCheck(type="python", predicate="ok:raises"), resolver=resolver)
    assert not raises.passed
    assert "ValueError: boom" in raises.detail

    missing = _one(PythonCheck(type="python", predicate="ok:missing"), resolver=resolver)
    assert not missing.passed
    assert "could not be loaded" in missing.detail


def test_import_predicate_resolves_and_reports_errors() -> None:
    predicate = import_predicate("builtins:bool")
    assert predicate(_context()) is True

    with pytest.raises(PythonPredicateError, match="could not import"):
        import_predicate("blackvariant_missing_module_xyz:fn")
    with pytest.raises(PythonPredicateError, match="no attribute"):
        import_predicate("builtins:not_a_real_attribute_xyz")
    with pytest.raises(PythonPredicateError, match="not callable"):
        import_predicate("sys:version_info.major")


def test_evaluate_checks_preserves_order_indices_and_serialises() -> None:
    checks: list[Any] = [
        ToolCalledCheck(type="tool_called", name="get_order"),
        ToolNotCalledCheck(type="tool_not_called", name="refund_order"),
        MaxStepsCheck(type="max_steps", value=10),
        AnswerMatchesCheck(type="answer_matches", pattern="Refunded"),
    ]
    results = evaluate_checks(
        checks,
        steps=STEPS,
        final_answer="Refunded $49.99 (USD) for order ORD-1001.",
        world_state=WORLD,
        run_error=None,
    )
    assert [result.index for result in results] == [0, 1, 2, 3]
    assert [result.type for result in results] == [
        "tool_called",
        "tool_not_called",
        "max_steps",
        "answer_matches",
    ]
    assert [result.passed for result in results] == [True, False, True, True]
    dumped = results[0].to_dict()
    assert dumped == {
        "index": 0,
        "type": "tool_called",
        "passed": True,
        "detail": results[0].detail,
    }
