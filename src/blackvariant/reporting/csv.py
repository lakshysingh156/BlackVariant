"""CSV export for suite and stored run verdicts.

Every untrusted text cell is neutralized so spreadsheet software does not
interpret a scenario name, reason or label as a formula.
"""

import csv
import io
from collections.abc import Iterable
from dataclasses import dataclass

from blackvariant.reporting.suite import ScenarioReport, SuiteReport

CSV_COLUMNS: tuple[str, ...] = (
    "run_name",
    "run_id",
    "candidate_name",
    "scenario_id",
    "scenario_name",
    "scenario_version",
    "verdict",
    "blocks_release",
    "quarantined",
    "baseline_passed",
    "baseline_repeats",
    "baseline_pass_rate",
    "candidate_passed",
    "candidate_repeats",
    "candidate_pass_rate",
    "flakiness_score",
    "noise_margin",
    "reason",
    "run_url",
)

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


@dataclass(frozen=True, slots=True)
class ScenarioCsvRow:
    scenario_name: str
    verdict: str
    blocks_release: bool
    quarantined: bool
    baseline_passed: int
    baseline_repeats: int
    baseline_pass_rate: float
    candidate_passed: int
    candidate_repeats: int
    candidate_pass_rate: float
    flakiness_score: float
    noise_margin: float
    reason: str
    run_name: str | None = None
    run_id: str | None = None
    candidate_name: str | None = None
    scenario_id: str | None = None
    scenario_version: int | None = None
    run_url: str | None = None


def sanitize_csv_cell(value: str) -> str:
    """Prefix spreadsheet formula starters with an apostrophe."""
    if value.lstrip(" ").startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


def _text(value: str | None) -> str:
    return "" if value is None else sanitize_csv_cell(value)


def _flag(value: bool) -> str:
    return "true" if value else "false"


def _rate(value: float) -> str:
    return f"{value:.4f}"


def render_csv_rows(rows: Iterable[ScenarioCsvRow]) -> str:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for row in rows:
        writer.writerow(
            [
                _text(row.run_name),
                _text(row.run_id),
                _text(row.candidate_name),
                _text(row.scenario_id),
                _text(row.scenario_name),
                "" if row.scenario_version is None else str(row.scenario_version),
                row.verdict,
                _flag(row.blocks_release),
                _flag(row.quarantined),
                str(row.baseline_passed),
                str(row.baseline_repeats),
                _rate(row.baseline_pass_rate),
                str(row.candidate_passed),
                str(row.candidate_repeats),
                _rate(row.candidate_pass_rate),
                _rate(row.flakiness_score),
                _rate(row.noise_margin),
                _text(row.reason),
                _text(row.run_url),
            ]
        )
    return stream.getvalue()


def _row_from_report(report: ScenarioReport, suite: SuiteReport) -> ScenarioCsvRow:
    comparison = report.comparison
    verdict = comparison.verdict
    return ScenarioCsvRow(
        run_name=suite.context.run_name,
        candidate_name=suite.context.candidate_name,
        scenario_id=str(report.scenario_id) if report.scenario_id is not None else None,
        scenario_name=comparison.scenario_name,
        scenario_version=report.scenario_version,
        verdict=verdict.verdict,
        blocks_release=verdict.blocks_release,
        quarantined=verdict.quarantined,
        baseline_passed=verdict.baseline_passed,
        baseline_repeats=verdict.baseline_repeats,
        baseline_pass_rate=verdict.baseline_pass_rate,
        candidate_passed=verdict.candidate_passed,
        candidate_repeats=verdict.candidate_repeats,
        candidate_pass_rate=verdict.candidate_pass_rate,
        flakiness_score=verdict.flakiness_score,
        noise_margin=verdict.noise_margin,
        reason=verdict.reason,
        run_url=suite.context.run_url,
    )


def render_csv(suite: SuiteReport) -> str:
    return render_csv_rows(_row_from_report(report, suite) for report in suite.scenarios)
