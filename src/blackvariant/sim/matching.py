"""Tool-call matching for recorded-result replay.

The simulator calls :func:`match_tool_call` with an agent's tool name and
arguments plus the recorded calls that have not been consumed yet. The first
recorded call with the same tool name whose arguments match under the chosen
strategy wins; the outcome's ``index`` refers to the position in the sequence
that was passed in.

Strategy semantics
------------------
``strict``
    Raw JSON equality: same keys and types at every level, no normalisation.
    ``1`` and ``1.0`` differ, ``True`` and ``1`` differ, whitespace is
    significant.
``exact``
    Same keys at every dict level, same list lengths and order, strings
    compared after trimming and collapsing whitespace runs (case-sensitive),
    numbers compared numerically across int/float. Dict key order is ignored.
``fuzzy``
    Every key present in the invoked arguments must exist in the recorded
    arguments; extra recorded keys are allowed at every nested dict level.
    Strings are whitespace-collapsed and case-folded, numbers are compared
    numerically. Lists must still match in length and order.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from blackvariant.schemas.scenario import MatchStrategy, RecordedCall


@dataclass(frozen=True, slots=True)
class MatchOutcome:
    matched: bool
    index: int | None
    strategy: MatchStrategy
    reason: str


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _collapse(value: str) -> str:
    return " ".join(value.split())


def _strict_equal(left: Any, right: Any) -> bool:
    if left is None or right is None:
        return left is None and right is None
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left is right
    if _is_number(left) and _is_number(right):
        return type(left) is type(right) and left == right
    if isinstance(left, str) and isinstance(right, str):
        return left == right
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _strict_equal(a, b) for a, b in zip(left, right, strict=True)
        )
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        return set(left.keys()) == set(right.keys()) and all(
            _strict_equal(left[key], right[key]) for key in left
        )
    return False


def _exact_equal(left: Any, right: Any) -> bool:
    if left is None or right is None:
        return left is None and right is None
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left is right
    if _is_number(left) and _is_number(right):
        return bool(left == right)
    if isinstance(left, str) and isinstance(right, str):
        return _collapse(left) == _collapse(right)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _exact_equal(a, b) for a, b in zip(left, right, strict=True)
        )
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        return set(left.keys()) == set(right.keys()) and all(
            _exact_equal(left[key], right[key]) for key in left
        )
    return False


def _fuzzy_match(invoked: Any, recorded: Any) -> bool:
    if invoked is None or recorded is None:
        return invoked is None and recorded is None
    if isinstance(invoked, bool) or isinstance(recorded, bool):
        return isinstance(invoked, bool) and isinstance(recorded, bool) and invoked is recorded
    if _is_number(invoked) and _is_number(recorded):
        return bool(invoked == recorded)
    if isinstance(invoked, str) and isinstance(recorded, str):
        return _collapse(invoked).casefold() == _collapse(recorded).casefold()
    if isinstance(invoked, list) and isinstance(recorded, list):
        return len(invoked) == len(recorded) and all(
            _fuzzy_match(a, b) for a, b in zip(invoked, recorded, strict=True)
        )
    if isinstance(invoked, Mapping) and isinstance(recorded, Mapping):
        if not set(invoked.keys()) <= set(recorded.keys()):
            return False
        return all(_fuzzy_match(value, recorded[key]) for key, value in invoked.items())
    return False


def _arguments_match(
    invoked: Mapping[str, Any], recorded: Mapping[str, Any], strategy: MatchStrategy
) -> bool:
    if strategy == "strict":
        return _strict_equal(invoked, recorded)
    if strategy == "exact":
        return _exact_equal(invoked, recorded)
    return _fuzzy_match(invoked, recorded)


def match_tool_call(
    name: str,
    arguments: Mapping[str, Any],
    recorded: Sequence[RecordedCall],
    *,
    strategy: MatchStrategy = "exact",
) -> MatchOutcome:
    """Find the first recorded call for ``name`` whose arguments match.

    ``index`` is the position in ``recorded`` (not in a name-filtered view) or
    ``None`` when nothing matched. Inputs are never mutated.
    """
    if strategy not in ("strict", "exact", "fuzzy"):
        raise ValueError(f"Unknown match strategy: {strategy!r}")
    saw_name = False
    for index, call in enumerate(recorded):
        if call.name != name:
            continue
        saw_name = True
        if _arguments_match(arguments, call.arguments, strategy):
            return MatchOutcome(
                matched=True,
                index=index,
                strategy=strategy,
                reason=f"matched recorded call #{index} for tool '{name}' under '{strategy}'.",
            )
    if saw_name:
        reason = f"no recorded call for tool '{name}' matched the arguments under '{strategy}'."
    else:
        reason = f"no recorded call exists for tool '{name}'."
    return MatchOutcome(matched=False, index=None, strategy=strategy, reason=reason)
