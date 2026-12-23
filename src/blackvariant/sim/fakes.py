"""Stateful fake world base class used by the local replay runner.

A fake owns a JSON-serializable ``state`` dict and exposes tool handlers that
mutate or read that state. Each replay receives a fresh deep copy of the
scenario's ``initial_state`` so runs never leak state into each other or into a
real implementation.
"""

from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from copy import deepcopy
from typing import Any


class StatefulFake(ABC):
    def __init__(self, initial_state: Mapping[str, Any]) -> None:
        self.state: dict[str, Any] = deepcopy(dict(initial_state))

    @abstractmethod
    def tools(self) -> Mapping[str, Callable[..., Any]]:
        """Return tool name -> fake handler for this replay."""
