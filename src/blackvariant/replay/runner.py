"""Run one scenario locally with simulated tools and evaluate its YAML checks.

The runner owns the simulated tool environment: the agent receives a mapping of
tool handlers backed by :class:`ToolSimulator` (stateful fakes first, then
recorded-result replay, then the unmatched-call policy). It never has access to
real tool implementations.

Agent contract::

    def agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        ...

``messages`` is the conversation so far (starting with the scenario's first
scripted user turn, extended with the previous answer and the next user turn on
multi-turn scenarios). ``tools`` maps any tool name to a simulated keyword-only
handler. Returning anything other than a string fails the run.

Fakes contract::

    def fakes_factory(initial_state: dict[str, Any]) -> StatefulFake:
        ...

The factory receives a deep copy of ``scenario.initial_state`` and must return a
:class:`StatefulFake` whose ``tools()`` mapping provides the fake handlers.
"""

import importlib
from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Literal, Protocol, cast

from blackvariant.schemas.scenario import ScenarioDocument
from blackvariant.schemas.trace import Message
from blackvariant.sdk.recorder import Recorder, Run
from blackvariant.sim.checks import (
    CheckResult,
    PredicateResolver,
    evaluate_checks,
    import_predicate,
)
from blackvariant.sim.fakes import StatefulFake
from blackvariant.sim.simulator import (
    ToolHandlerMap,
    ToolSimulator,
)


class ReplayConfigError(Exception):
    """The replay setup (entry points or fakes) is invalid."""


class ReplayAgent(Protocol):
    def __call__(
        self, messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]
    ) -> str: ...


type FakesFactory = Callable[[Mapping[str, Any]], StatefulFake]


@dataclass(slots=True)
class ReplayResult:
    scenario_name: str
    status: Literal["ok", "error"]
    error: str | None
    final_answer: str | None
    steps: list[dict[str, Any]]
    checks: list[CheckResult]
    flags: list[dict[str, Any]]
    world_state: dict[str, Any]

    @property
    def passed(self) -> bool:
        return self.status == "ok" and all(check.passed for check in self.checks)

    def to_dict(self) -> dict[str, Any]:
        return {
            "scenario": self.scenario_name,
            "passed": self.passed,
            "status": self.status,
            "error": self.error,
            "final_answer": self.final_answer,
            "steps": self.steps,
            "checks": [check.to_dict() for check in self.checks],
            "flags": self.flags,
            "world_state": self.world_state,
        }


def load_callable(spec: str) -> Callable[..., Any]:
    """Import ``package.module:function`` (dotted attributes allowed) and check it is callable."""
    module_name, separator, attr_path = spec.partition(":")
    if not separator or not module_name or not attr_path:
        raise ReplayConfigError(f"Entry point {spec!r} must look like 'package.module:function'.")
    try:
        module = importlib.import_module(module_name)
    except Exception as exc:
        raise ReplayConfigError(
            f"Could not import module '{module_name}': {type(exc).__name__}: {exc}"
        ) from exc
    target: Any = module
    for part in attr_path.split("."):
        if not part:
            raise ReplayConfigError(f"Entry point {spec!r} has an empty attribute segment.")
        try:
            target = getattr(target, part)
        except AttributeError as exc:
            raise ReplayConfigError(
                f"Module '{module_name}' has no attribute '{attr_path}'."
            ) from exc
    if not callable(target):
        raise ReplayConfigError(f"Entry point {spec!r} is not callable.")
    return cast("Callable[..., Any]", target)


def _build_fake(
    fakes_factory: FakesFactory, initial_state: Mapping[str, Any]
) -> tuple[StatefulFake, dict[str, Callable[..., Any]]]:
    try:
        fake = fakes_factory(deepcopy(dict(initial_state)))
    except Exception as exc:
        raise ReplayConfigError(f"Fakes factory raised {type(exc).__name__}: {exc}") from exc
    if not isinstance(fake, StatefulFake):
        raise ReplayConfigError("Fakes factory must return a StatefulFake instance.")
    try:
        tools = fake.tools()
    except Exception as exc:
        raise ReplayConfigError(f"StatefulFake.tools() raised {type(exc).__name__}: {exc}") from exc
    if not isinstance(tools, Mapping):
        raise ReplayConfigError("StatefulFake.tools() must return a mapping of tool handlers.")
    return fake, dict(tools)


def run_scenario(
    scenario: ScenarioDocument,
    *,
    agent: ReplayAgent,
    fakes_factory: FakesFactory | None = None,
    predicate_resolver: PredicateResolver = import_predicate,
) -> ReplayResult:
    """Execute ``agent`` against a scripted user on simulated tools; return checks."""
    fake: StatefulFake | None = None
    fake_tools: dict[str, Callable[..., Any]] = {}
    if fakes_factory is not None:
        fake, fake_tools = _build_fake(fakes_factory, scenario.initial_state)

    recorder = Recorder(agent_name="replay", agent_version=None, redact=False)
    run: Run | None = None
    simulator: ToolSimulator | None = None
    error: str | None = None
    final_answer: str | None = None

    try:
        with recorder.record(name=scenario.name, tags=scenario.tags) as active_run:
            run = active_run
            try:
                simulator = ToolSimulator(
                    recorded_calls=scenario.recorded_calls,
                    classifications=scenario.tools,
                    fakes=fake_tools,
                    unmatched_policy=scenario.simulation.unmatched,
                    strategy=scenario.simulation.strategy,
                    sink=lambda event: active_run.add_tool_call(
                        name=event.name,
                        arguments=event.arguments,
                        result=event.result,
                        ok=event.ok,
                        error=event.error,
                        duration_ms=event.duration_ms,
                        started_at=event.started_at,
                    ),
                )
            except (TypeError, ValueError) as exc:
                raise ReplayConfigError(str(exc)) from exc
            handlers: ToolHandlerMap = simulator.handlers()
            conversation: list[Message] = []
            for turn in scenario.user_turns:
                conversation.append(Message(role="user", content=turn))
                answer = agent(list(conversation), tools=handlers)
                if not isinstance(answer, str):
                    raise TypeError(
                        f"Agent must return a string final answer, got {type(answer).__name__}."
                    )
                final_answer = answer
                active_run.set_final_answer(answer)
                conversation.append(Message(role="assistant", content=answer))
    except ReplayConfigError:
        raise
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"

    steps = deepcopy(list(run.steps)) if run is not None else []
    flags = deepcopy(simulator.flags) if simulator is not None else []
    if simulator is not None:
        for fatal in simulator.fatal_errors:
            if error is None:
                error = fatal
            elif fatal not in error:
                error = f"{error}; {fatal}"
    if run is not None and error is not None:
        run.status = "error"
        run.error = error

    world_state = deepcopy(fake.state) if fake is not None else deepcopy(scenario.initial_state)
    checks = evaluate_checks(
        scenario.checks,
        steps=steps,
        final_answer=final_answer,
        world_state=world_state,
        run_error=error,
        predicate_resolver=predicate_resolver,
    )
    return ReplayResult(
        scenario_name=scenario.name,
        status="error" if error is not None else "ok",
        error=error,
        final_answer=final_answer,
        steps=steps,
        checks=checks,
        flags=flags,
        world_state=world_state,
    )
