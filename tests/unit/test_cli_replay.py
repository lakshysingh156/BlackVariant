"""`bv replay` CLI: exit codes, human summary and JSON output without database access."""

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from blackvariant.cli import app

runner = CliRunner()
EXAMPLES = Path(__file__).resolve().parents[2] / "src" / "blackvariant" / "examples"
AGENT = "blackvariant.examples.refund_agent:replay_entrypoint"
FAKES = "blackvariant.examples.refund_fakes:make_fake_world"


def _text(result: Any) -> str:
    stderr = getattr(result, "stderr", "") or ""
    return f"{result.output}{stderr}"


def _scenario_file(name: str) -> str:
    return str(EXAMPLES / name)


def test_replay_prints_human_summary_and_exits_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BV_DATABASE_URL", raising=False)
    result = runner.invoke(
        app,
        [
            "replay",
            _scenario_file("refund_scenario.yaml"),
            "--agent",
            AGENT,
            "--fakes",
            FAKES,
        ],
    )
    assert result.exit_code == 0, _text(result)
    output = _text(result)
    assert "PASS  Refund ORD-1001" in output
    assert "status: ok" in output
    assert "answer: Refunded $49.99 (USD) for order ORD-1001." in output
    assert "steps: 5" in output
    assert "checks:" in output
    assert "[PASS] #0 tool_called" in output
    assert "[PASS] #4 answer_matches" in output
    assert "flags:" not in output


def test_replay_json_output_is_complete_and_machine_readable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("BV_DATABASE_URL", raising=False)
    result = runner.invoke(
        app,
        [
            "replay",
            _scenario_file("refund_scenario.yaml"),
            "--agent",
            AGENT,
            "--fakes",
            FAKES,
            "--json",
        ],
    )
    assert result.exit_code == 0, _text(result)
    payload = json.loads(result.output)
    assert payload["scenario"] == "Refund ORD-1001"
    assert payload["passed"] is True
    assert payload["status"] == "ok"
    assert payload["error"] is None
    assert payload["final_answer"] == "Refunded $49.99 (USD) for order ORD-1001."
    assert len(payload["steps"]) == 5
    assert [step["type"] for step in payload["steps"]] == [
        "model_call",
        "tool_call",
        "model_call",
        "tool_call",
        "model_call",
    ]
    assert [check["type"] for check in payload["checks"]] == [
        "tool_called",
        "tool_called",
        "state_equals",
        "max_steps",
        "answer_matches",
    ]
    assert all(check["passed"] is True for check in payload["checks"])
    assert payload["flags"] == []
    assert payload["world_state"]["orders"]["ORD-1001"]["refunded_cents"] == 4999


def test_replay_already_refunded_scenario_passes_without_fakes() -> None:
    result = runner.invoke(
        app,
        [
            "replay",
            _scenario_file("refund_scenario_already_refunded.yaml"),
            "--agent",
            AGENT,
        ],
    )
    assert result.exit_code == 0, _text(result)
    assert "PASS  Refund ORD-1003 (already refunded)" in _text(result)


def test_failed_check_exits_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BV_DATABASE_URL", raising=False)
    result = runner.invoke(
        app,
        ["replay", _scenario_file("refund_scenario.yaml"), "--agent", AGENT],
    )
    assert result.exit_code == 1, _text(result)
    output = _text(result)
    assert "FAIL  Refund ORD-1001" in output
    assert "[FAIL]" in output
    assert "state_equals" in output
    assert "expected 4999" in output


def test_runtime_error_exits_one_with_status_error(tmp_path: Path) -> None:
    scenario_file = tmp_path / "unknown_order.yaml"
    scenario_file.write_text(
        """
name: Unknown order
user_turns:
  - Please refund order ORD-9999
tools:
  get_order: read
  refund_order: write
simulation:
  strategy: exact
  unmatched: fail
""",
        encoding="utf-8",
    )
    result = runner.invoke(
        app,
        ["replay", str(scenario_file), "--agent", AGENT],
    )
    assert result.exit_code == 1, _text(result)
    output = _text(result)
    assert "FAIL  Unknown order" in output
    assert "status: error" in output
    assert "UnmatchedToolCallError" in output


@pytest.mark.parametrize(
    ("yaml_text", "expected"),
    [
        ("name: [broken", "invalid scenario (invalid_yaml)"),
        ("name: Missing user turns", "invalid scenario (validation)"),
        (
            "name: Too large\nuser_turns: [hi]\n#" + "x" * (128 * 1024 + 1),
            "invalid scenario (too_large)",
        ),
    ],
)
def test_invalid_scenario_file_exits_two(tmp_path: Path, yaml_text: str, expected: str) -> None:
    scenario_file = tmp_path / "invalid.yaml"
    scenario_file.write_text(yaml_text, encoding="utf-8")
    result = runner.invoke(app, ["replay", str(scenario_file), "--agent", AGENT])
    assert result.exit_code == 2, _text(result)
    assert expected in _text(result)


def test_missing_scenario_file_exits_two(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        ["replay", str(tmp_path / "missing.yaml"), "--agent", AGENT],
    )
    assert result.exit_code == 2


@pytest.mark.parametrize(
    ("extra_args", "expected"),
    [
        (["--agent", "not-an-entrypoint"], "must look like 'package.module:function'"),
        (["--agent", "no.such.module:agent"], "Could not import module 'no.such.module'"),
        (
            ["--agent", AGENT, "--fakes", "no.such.module:factory"],
            "Could not import module 'no.such.module'",
        ),
        (
            ["--agent", AGENT, "--fakes", "builtins:str"],
            "Fakes factory must return a StatefulFake",
        ),
    ],
)
def test_bad_entrypoints_exit_two(extra_args: list[str], expected: str) -> None:
    result = runner.invoke(
        app,
        ["replay", _scenario_file("refund_scenario_already_refunded.yaml"), *extra_args],
    )
    assert result.exit_code == 2, _text(result)
    assert expected in _text(result)
