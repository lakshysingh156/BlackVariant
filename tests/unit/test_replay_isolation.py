"""Replay safety: local replay and compare must never make an outbound network call."""

import socket
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

import pytest

from blackvariant.compare import compare_scenario
from blackvariant.examples.refund_agent import replay_entrypoint
from blackvariant.examples.refund_fakes import make_fake_world
from blackvariant.replay import run_scenario
from blackvariant.scenarios import parse_scenario_yaml
from blackvariant.schemas.scenario import ScenarioDocument
from blackvariant.schemas.trace import Message

EXAMPLES = Path(__file__).resolve().parents[2] / "src" / "blackvariant" / "examples"


def _refund_scenario() -> ScenarioDocument:
    return parse_scenario_yaml((EXAMPLES / "refund_scenario.yaml").read_bytes())


def _network_attempt(address: object) -> AssertionError:
    return AssertionError(f"Outbound network call attempted during local replay: {address!r}")


@pytest.fixture
def deny_network(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    attempts: list[str] = []

    def deny_connect(self: socket.socket, address: Any, *args: Any, **kwargs: Any) -> None:
        del self, args, kwargs
        attempts.append(f"connect:{address!r}")
        raise _network_attempt(address)

    def deny_getaddrinfo(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        del args, kwargs
        attempts.append(f"dns:{host!r}:{port!r}")
        raise _network_attempt((host, port))

    monkeypatch.setattr(socket.socket, "connect", deny_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", deny_connect)
    monkeypatch.setattr(socket, "getaddrinfo", deny_getaddrinfo)
    return attempts


def test_network_guard_fails_on_real_outbound_attempt(deny_network: list[str]) -> None:
    with pytest.raises(AssertionError, match="Outbound network call attempted"):
        socket.create_connection(("example.com", 80), timeout=0.01)

    assert deny_network


def test_local_replay_makes_no_outbound_network_calls(deny_network: list[str]) -> None:
    scenario = _refund_scenario()

    def agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
        return cast("Callable[..., str]", replay_entrypoint)(messages, tools=tools)

    result = run_scenario(
        scenario,
        agent=agent,
        fakes_factory=cast("Any", make_fake_world),
    )

    assert result.passed is True
    assert result.status == "ok"
    assert deny_network == []


def test_local_compare_makes_no_outbound_network_calls(deny_network: list[str]) -> None:
    comparison = compare_scenario(
        _refund_scenario(),
        baseline_agent=replay_entrypoint,
        candidate_agent=replay_entrypoint,
        baseline_fakes_factory=make_fake_world,
        candidate_fakes_factory=make_fake_world,
        repeats=2,
    )

    assert comparison.verdict.verdict == "pass"
    assert len(comparison.baseline) == 2
    assert len(comparison.candidate) == 2
    assert deny_network == []
