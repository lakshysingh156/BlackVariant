import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from blackvariant.benchmark import (
    DEFAULT_BENCHMARK_REPEATS,
    BenchmarkError,
    run_benchmark,
)
from blackvariant.benchmark import runner as benchmark_runner
from blackvariant.benchmark.policies import (
    CALENDAR_HARMLESS,
    CALENDAR_REGRESSIONS,
    REFUND_HARMLESS,
    REFUND_REGRESSIONS,
)
from blackvariant.benchmark.scenarios import build_cases
from blackvariant.cli import app

runner = CliRunner()


def _report() -> dict[str, Any]:
    return run_benchmark()


def test_dataset_has_120_planted_regressions_and_120_harmless_changes() -> None:
    cases = build_cases()
    regressions = [case for case in cases if case.kind == "regression"]
    harmless = [case for case in cases if case.kind == "harmless"]
    assert len(cases) == 240
    assert len(regressions) == 120
    assert len(harmless) == 120
    assert len(regressions) >= 100
    assert len(harmless) >= 100
    assert len({case.case_id for case in cases}) == len(cases)
    for agent in ("refund", "calendar"):
        assert len([case for case in regressions if case.agent == agent]) == 60
        assert len([case for case in harmless if case.agent == agent]) == 60
    assert {case.change for case in regressions if case.agent == "refund"} == set(
        REFUND_REGRESSIONS
    )
    assert {case.change for case in harmless if case.agent == "refund"} == set(REFUND_HARMLESS)
    assert {case.change for case in regressions if case.agent == "calendar"} == set(
        CALENDAR_REGRESSIONS
    )
    assert {case.change for case in harmless if case.agent == "calendar"} == set(CALENDAR_HARMLESS)
    for case in cases:
        assert case.scenario.checks
        assert case.scenario.simulation.strategy == "exact"
        assert case.scenario.simulation.unmatched == "fail"


def test_full_benchmark_metrics_come_from_replayed_cases() -> None:
    report = _report()
    assert report["repeats_per_side"] == DEFAULT_BENCHMARK_REPEATS
    counts = report["counts"]
    metrics = report["metrics"]
    assert counts["scenarios"] == 240
    assert counts["planted_regressions"] == 120
    assert counts["harmless_changes"] == 120
    assert counts["detected_regressions"] == 120
    assert counts["harmless_flagged_regression"] == 0
    assert counts["replay_executions"] == 240 * DEFAULT_BENCHMARK_REPEATS * 2
    assert metrics["detection_rate"] == 1.0
    assert metrics["false_alarm_rate"] == 0.0
    assert metrics["real_side_effects"] == 0
    assert metrics["scenarios_per_minute"] > 0
    assert report["missed_regressions"] == []
    assert report["false_alarm_cases"] == []
    for agent in ("refund", "calendar"):
        agent_counts = report["per_agent"][agent]
        assert agent_counts["planted_regressions"] == 60
        assert agent_counts["harmless_changes"] == 60
        assert agent_counts["detection_rate"] == 1.0
        assert agent_counts["false_alarm_rate"] == 0.0
        assert len([key for key in report["per_change"] if key.startswith(f"{agent}:")]) == 24


def test_benchmark_limit_and_argument_validation() -> None:
    limited = run_benchmark(repeats=1, limit=3)
    assert limited["counts"]["scenarios"] == 3
    assert limited["counts"]["replay_executions"] == 3 * 1 * 2
    with pytest.raises(ValueError, match="repeats"):
        run_benchmark(repeats=0)
    with pytest.raises(ValueError, match="limit"):
        run_benchmark(limit=0)


def test_benchmark_rejects_a_case_whose_baseline_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = build_cases()[0]
    broken = replace(case, case_id="broken-baseline", baseline_agent=case.candidate_agent)
    monkeypatch.setattr(benchmark_runner, "build_cases", lambda: [broken])
    with pytest.raises(BenchmarkError, match="Baseline failed for case broken-baseline"):
        run_benchmark(repeats=1)


def test_benchmark_cli_prints_json_and_writes_output_file(tmp_path: Path) -> None:
    output = tmp_path / "benchmark.json"
    result = runner.invoke(
        app,
        ["benchmark", "--limit", "2", "--repeats", "1", "--output", str(output)],
    )
    assert result.exit_code == 0, result.output
    parsed = json.loads(result.output)
    assert parsed["counts"]["scenarios"] == 2
    assert parsed["counts"]["replay_executions"] == 4
    stored = json.loads(output.read_text(encoding="utf-8"))
    assert stored == parsed


def test_benchmark_cli_rejects_invalid_limit() -> None:
    result = runner.invoke(app, ["benchmark", "--limit", "0"])
    assert result.exit_code != 0
