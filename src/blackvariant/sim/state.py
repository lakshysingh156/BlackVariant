"""Dotted-path lookup into world state plus JSON equality/containment helpers."""

import re
from collections.abc import Mapping
from typing import Any

from blackvariant.schemas.scenario import MAX_STATE_PATH_LENGTH, STATE_PATH_PATTERN

_LIST_INDEX = re.compile(r"^(?:0|[1-9][0-9]*)$")


class StatePathError(ValueError):
    """A state path is syntactically invalid."""


def split_state_path(path: str) -> tuple[str, ...]:
    if not path or len(path) > MAX_STATE_PATH_LENGTH or STATE_PATH_PATTERN.fullmatch(path) is None:
        raise StatePathError(f"Invalid state path {path!r}.")
    return tuple(path.split("."))


def lookup_path(state: Mapping[str, Any], path: str) -> tuple[bool, Any]:
    """Resolve ``path`` in ``state``; returns ``(found, value)``."""
    current: Any = state
    for segment in split_state_path(path):
        if isinstance(current, Mapping):
            if segment not in current:
                return False, None
            current = current[segment]
        elif isinstance(current, list):
            if _LIST_INDEX.fullmatch(segment) is None:
                return False, None
            index = int(segment)
            if index >= len(current):
                return False, None
            current = current[index]
        else:
            return False, None
    return True, current


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def json_equal(left: object, right: object) -> bool:
    """JSON equality: bools never equal numbers, ints and floats compare numerically."""
    if left is None or right is None:
        return left is None and right is None
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left is right
    if _is_number(left) and _is_number(right):
        return bool(left == right)
    if isinstance(left, str) and isinstance(right, str):
        return left == right
    if isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)):
        return len(left) == len(right) and all(
            json_equal(a, b) for a, b in zip(left, right, strict=True)
        )
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        return set(left.keys()) == set(right.keys()) and all(
            json_equal(left[key], right[key]) for key in left
        )
    return False


def json_contains(expected: object, actual: object) -> bool:
    """Partial match: every key in expected mappings must exist in actual.

    Nested mappings are contained recursively; lists must match in length and
    order with each element contained.
    """
    if isinstance(expected, Mapping) and isinstance(actual, Mapping):
        return all(
            key in actual and json_contains(value, actual[key]) for key, value in expected.items()
        )
    if isinstance(expected, (list, tuple)) and isinstance(actual, (list, tuple)):
        return len(expected) == len(actual) and all(
            json_contains(a, b) for a, b in zip(expected, actual, strict=True)
        )
    return json_equal(expected, actual)
