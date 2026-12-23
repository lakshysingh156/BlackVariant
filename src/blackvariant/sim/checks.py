"""Evaluation of YAML success checks against a replay result.

This module is used by the local replay runner only. Python predicate checks
are imported and executed in the user's process; the server validates their
``package.module:function`` string but never resolves or runs it.
"""

import importlib
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, assert_never, cast

from blackvariant.schemas.scenario import (
    AnswerMatchesCheck,
    CheckSpec,
    MaxStepsCheck,
    PythonCheck,
    StateEqualsCheck,
    ToolCalledCheck,
    ToolNotCalledCheck,
)
from blackvariant.sim.state import (
    StatePathError,
    json_contains,
    json_equal,
    lookup_path,
)


class PythonPredicateError(Exception):
    """A custom Python predicate could not be resolved."""


@dataclass(frozen=True, slots=True)
class CheckResult:
    index: int
    type: str
    passed: bool
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "type": self.type,
            "passed": self.passed,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class CheckContext:
    steps: Sequence[Mapping[str, Any]]
    final_answer: str | None
    world_state: Mapping[str, Any]
    run_error: str | None


type PythonPredicate = Callable[[CheckContext], bool | tuple[bool, str]]
type PredicateResolver = Callable[[str], PythonPredicate]


def import_predicate(spec: str) -> PythonPredicate:
    module_name, _, attr_path = spec.partition(":")
    try:
        module = importlib.import_module(module_name)
    except Exception as exc:
        raise PythonPredicateError(
            f"could not import module '{module_name}': {type(exc).__name__}: {exc}"
        ) from exc
    target: Any = module
    for part in attr_path.split("."):
        try:
            target = getattr(target, part)
        except AttributeError as exc:
            raise PythonPredicateError(
                f"module '{module_name}' has no attribute '{attr_path}'."
            ) from exc
    if not callable(target):
        raise PythonPredicateError(f"predicate '{spec}' is not callable.")
    return cast("PythonPredicate", target)


def _describe(value: Any, limit: int = 160) -> str:
    try:
        text = json.dumps(value, sort_keys=True)
    except (TypeError, ValueError):
        text = repr(value)
    if len(text) > limit:
        return text[: limit - 3] + "..."
    return text


def _tool_steps(
    steps: Sequence[Mapping[str, Any]],
) -> list[tuple[int, Mapping[str, Any]]]:
    found: list[tuple[int, Mapping[str, Any]]] = []
    for position, step in enumerate(steps):
        if step.get("type") == "tool_call":
            raw_index = step.get("index", position)
            step_index = raw_index if isinstance(raw_index, int) else position
            found.append((step_index, step))
    return found


def _evaluate_tool_called(
    check: ToolCalledCheck, tool_steps: Sequence[tuple[int, Mapping[str, Any]]]
) -> tuple[bool, str]:
    matching_name = [(index, step) for index, step in tool_steps if step.get("name") == check.name]
    if check.args is None:
        if matching_name:
            return True, f"tool '{check.name}' was called at step {matching_name[0][0]}."
        return False, f"tool '{check.name}' was not called."
    for index, step in matching_name:
        actual = step.get("arguments", {})
        if not isinstance(actual, Mapping):
            actual = {}
        if check.mode == "exact":
            matched = json_equal(check.args, actual)
        else:
            matched = json_contains(check.args, actual)
        if matched:
            return (
                True,
                f"tool '{check.name}' was called at step {index} with matching arguments.",
            )
    expected = _describe(check.args)
    if not matching_name:
        return False, f"tool '{check.name}' was not called; expected arguments {expected}."
    return (
        False,
        f"tool '{check.name}' was called, but no call matched arguments {expected} "
        f"({check.mode} mode).",
    )


def _evaluate_tool_not_called(
    check: ToolNotCalledCheck, tool_steps: Sequence[tuple[int, Mapping[str, Any]]]
) -> tuple[bool, str]:
    hits = [index for index, step in tool_steps if step.get("name") == check.name]
    if hits:
        listed = ", ".join(str(index) for index in hits)
        return False, f"tool '{check.name}' was called at step(s) {listed}."
    return True, f"tool '{check.name}' was not called."


def _evaluate_state_equals(check: StateEqualsCheck, context: CheckContext) -> tuple[bool, str]:
    try:
        found, actual = lookup_path(context.world_state, check.path)
    except StatePathError as exc:
        return False, str(exc)
    if not found:
        return False, f"state path '{check.path}' was not found in the world state."
    if json_equal(check.value, actual):
        return True, f"state '{check.path}' equals {_describe(actual)}."
    return (
        False,
        f"state '{check.path}' is {_describe(actual)}; expected {_describe(check.value)}.",
    )


def _evaluate_max_steps(check: MaxStepsCheck, context: CheckContext) -> tuple[bool, str]:
    count = len(context.steps)
    if count <= check.value:
        return True, f"run used {count} steps (limit {check.value})."
    return False, f"run used {count} steps, exceeding the limit of {check.value}."


def _evaluate_answer_matches(check: AnswerMatchesCheck, context: CheckContext) -> tuple[bool, str]:
    if context.final_answer is None:
        return False, "the run produced no final answer."
    try:
        matched = re.search(check.pattern, context.final_answer) is not None
    except re.error as exc:
        return False, f"invalid regular expression: {exc}"
    if matched:
        return True, f"final answer matches pattern {_describe(check.pattern)}."
    return False, f"final answer did not match pattern {_describe(check.pattern)}."


def _evaluate_python(
    check: PythonCheck, context: CheckContext, resolver: PredicateResolver
) -> tuple[bool, str]:
    try:
        predicate = resolver(check.predicate)
    except PythonPredicateError as exc:
        return False, f"python predicate '{check.predicate}' could not be loaded: {exc}"
    try:
        outcome: object = predicate(context)
    except Exception as exc:
        return False, f"python predicate '{check.predicate}' raised {type(exc).__name__}: {exc}"
    if isinstance(outcome, bool):
        return outcome, f"python predicate '{check.predicate}' returned {outcome}."
    if (
        isinstance(outcome, tuple)
        and len(outcome) == 2
        and isinstance(outcome[0], bool)
        and isinstance(outcome[1], str)
    ):
        return outcome[0], outcome[1]
    return False, f"python predicate '{check.predicate}' must return bool or (bool, detail)."


def evaluate_checks(
    checks: Sequence[CheckSpec],
    *,
    steps: Sequence[Mapping[str, Any]],
    final_answer: str | None,
    world_state: Mapping[str, Any],
    run_error: str | None,
    predicate_resolver: PredicateResolver = import_predicate,
) -> list[CheckResult]:
    """Evaluate every check in order; each check yields an isolated result."""
    context = CheckContext(
        steps=steps,
        final_answer=final_answer,
        world_state=world_state,
        run_error=run_error,
    )
    tool_steps = _tool_steps(steps)
    results: list[CheckResult] = []
    for index, check in enumerate(checks):
        match check:
            case ToolCalledCheck():
                passed, detail = _evaluate_tool_called(check, tool_steps)
            case ToolNotCalledCheck():
                passed, detail = _evaluate_tool_not_called(check, tool_steps)
            case StateEqualsCheck():
                passed, detail = _evaluate_state_equals(check, context)
            case MaxStepsCheck():
                passed, detail = _evaluate_max_steps(check, context)
            case AnswerMatchesCheck():
                passed, detail = _evaluate_answer_matches(check, context)
            case PythonCheck():
                passed, detail = _evaluate_python(check, context, predicate_resolver)
            case _:
                assert_never(check)
        results.append(CheckResult(index=index, type=check.type, passed=passed, detail=detail))
    return results
