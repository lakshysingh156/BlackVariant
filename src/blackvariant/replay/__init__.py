"""Local replay runner: executes an agent against simulated tools and evaluates checks.

The server never imports or executes agent code; everything in this package runs
in the user's own process (laptop or CI).
"""

from blackvariant.replay.runner import (
    FakesFactory,
    ReplayAgent,
    ReplayConfigError,
    ReplayResult,
    load_callable,
    run_scenario,
)

__all__ = [
    "FakesFactory",
    "ReplayAgent",
    "ReplayConfigError",
    "ReplayResult",
    "load_callable",
    "run_scenario",
]
