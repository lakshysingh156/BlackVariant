"""Report rendering: suite aggregation, Markdown escaping, JUnit XML and run payloads."""

import csv
import io
import json
import uuid
from dataclasses import replace
from typing import Any
from xml.etree import ElementTree as ET

import pytest

from blackvariant.compare import ScenarioComparisonResult
from blackvariant.compare.repeats import RepeatRecord
from blackvariant.compare.verdict import VerdictResult, decide_from_counts
from blackvariant.replay.runner import ReplayResult
from blackvariant.reporting import (
    CSV_COLUMNS,
    ReportContext,
    ScenarioReport,
    SuiteReport,
    build_run_payload,
    describe_counts,
    escape_markdown,
    normalize_http_url,
    render_csv,
    render_junit,
    render_markdown,
    sanitize_csv_cell,
)
from blackvariant.scenarios import parse_scenario_yaml
from blackvariant.schemas.run import RunCreate


def _scenario(name: str) -> Any:
    scenario = parse_scenario_yaml(
        (f"name: {json.dumps('base scenario')}\nuser_turns:\n  - hello\n").encode()
    )
    return scenario.model_copy(update={"name": name})


def _repeat(name: str, index: int, passed: bool, latency_ms: float = 12.5) -> RepeatRecord:
    result = ReplayResult(
        scenario_name=name,
        status="ok" if passed else "error",
        error=None if passed else "failed",
        final_answer="ok" if passed else None,
        steps=[],
        checks=[],
        flags=[],
        world_state={},
    )
    return RepeatRecord(index=index, result=result, latency_ms=latency_ms, cost_usd=None)


def _comparison(
    name: str,
    *,
    baseline_passed: int = 2,
    baseline_total: int = 2,
    candidate_passed: int = 2,
    candidate_total: int = 2,
    latency_ms: float = 12.5,
    reason_override: str | None = None,
) -> ScenarioComparisonResult:
    scenario = _scenario(name)
    baseline = [
        _repeat(name, index, index < baseline_passed, latency_ms) for index in range(baseline_total)
    ]
    candidate = [
        _repeat(name, index, index < candidate_passed, latency_ms)
        for index in range(candidate_total)
    ]
    verdict = decide_from_counts(
        baseline_passed=baseline_passed,
        baseline_total=baseline_total,
        candidate_passed=candidate_passed,
        candidate_total=candidate_total,
    )
    if reason_override is not None:
        verdict = replace(verdict, reason=reason_override)
    return ScenarioComparisonResult(
        scenario=scenario,
        baseline=baseline,
        candidate=candidate,
        verdict=verdict,
    )


def _suite(
    *comparisons: ScenarioComparisonResult,
    candidate_name: str = "prompt-v2",
    run_name: str | None = "PR 42",
    run_url: str | None = "https://bv.example/runs/run-1",
    upload_error: str | None = None,
    uploaded: bool = False,
    scenario_ids: tuple[uuid.UUID | None, ...] | None = None,
) -> SuiteReport:
    reports = []
    for index, comparison in enumerate(comparisons):
        scenario_id = scenario_ids[index] if scenario_ids is not None else None
        reports.append(
            ScenarioReport(
                comparison=comparison,
                scenario_id=scenario_id,
                scenario_version=2 if scenario_id is not None else None,
            )
        )
    return SuiteReport(
        scenarios=tuple(reports),
        context=ReportContext(
            candidate_name=candidate_name,
            run_name=run_name,
            run_url=run_url,
            upload_error=upload_error,
            uploaded=uploaded,
        ),
    )


def test_markdown_report_contains_verdict_counts_table_and_link() -> None:
    suite = _suite(
        _comparison("Refund ORD-1001"),
        _comparison("Refund ORD-1002", candidate_passed=1),
        uploaded=True,
    )
    markdown = render_markdown(suite)
    assert markdown.startswith("## Blackvariant regression report\n")
    assert "**Verdict: REGRESSION** — 2 scenarios: 1 regression, 1 pass." in markdown
    assert "- **Candidate:** prompt-v2" in markdown
    assert "- **Run:** PR 42" in markdown
    assert "- **Run link:** [Open run in Blackvariant](<https://bv.example/runs/run-1>)" in markdown
    assert "| Scenario | Verdict | Baseline | Candidate | Flakiness | Reason |" in markdown
    assert (
        "| Refund ORD-1001 | **PASS** | 2/2 | 2/2 | 0.00 | "
        "Pass rate unchanged at 2/2 against a stable baseline. |"
    ) in markdown
    assert "| Refund ORD-1002 | **REGRESSION** | 2/2 | 1/2 | 0.00 |" in markdown
    assert "local only" not in markdown


def test_markdown_escapes_untrusted_names_links_and_markup() -> None:
    name = "<script>alert('x')</script> | [link](https://evil.test) *bold*\nnext"
    reason = "bad | <img src=x> & *reason*"
    suite = _suite(
        _comparison(name, reason_override=reason),
        candidate_name="<b>candidate</b>",
        run_name="line1\nline2 | x",
        run_url="javascript:alert(1)",
        uploaded=True,
    )
    markdown = render_markdown(suite)
    assert "<script>" not in markdown
    assert "<img" not in markdown
    assert "<b>" not in markdown
    assert "javascript:" not in markdown
    assert "&lt;script&gt;alert('x')&lt;/script&gt;" in markdown
    assert "\\[link\\](https://evil.test)" in markdown
    assert "[link](" not in markdown
    assert "\\*bold\\*" in markdown
    assert "\\|" in markdown
    assert "&lt;img src=x&gt; &amp; \\*reason\\*" in markdown
    assert "- **Candidate:** &lt;b&gt;candidate&lt;/b&gt;" in markdown
    assert "- **Run:** line1 line2 \\| x" in markdown
    assert "- **Run:** uploaded (link unavailable)" in markdown


def test_markdown_labels_flaky_quarantined_and_improved() -> None:
    flaky = _comparison("Flaky", baseline_passed=1, candidate_passed=1, baseline_total=2)
    improved = _comparison("Fixed", baseline_passed=0, candidate_passed=2)
    markdown = render_markdown(_suite(flaky, improved, run_url=None))
    assert "**Verdict: FLAKY** — 2 scenarios: 1 flaky, 1 improved." in markdown
    assert "| Flaky | **FLAKY (quarantined)** |" in markdown
    assert "| Fixed | **IMPROVED** |" in markdown
    assert "- **Run:** local only (not uploaded)" in markdown


def test_markdown_reports_upload_failure() -> None:
    suite = _suite(
        _comparison("Refund ORD-1001"),
        run_url=None,
        upload_error="upload failed (HTTP 500): boom | <x>",
        uploaded=True,
    )
    markdown = render_markdown(suite)
    assert "- **Upload failed:** upload failed (HTTP 500): boom \\| &lt;x&gt;" in markdown
    assert "local only" not in markdown


def test_csv_report_contains_header_rows_and_neutralizes_formulas() -> None:
    first_id = uuid.uuid4()
    suite = _suite(
        _comparison("=cmd|' /C calc'!A0", candidate_passed=1),
        _comparison('Refund, "quoted"\nsecond line'),
        scenario_ids=(first_id, None),
        uploaded=True,
    )
    text = render_csv(suite)
    assert text.endswith("\n")
    rows = list(csv.reader(io.StringIO(text)))
    assert tuple(rows[0]) == CSV_COLUMNS
    assert len(rows) == 3
    header = rows[0]
    regression = dict(zip(header, rows[1], strict=True))
    passed = dict(zip(header, rows[2], strict=True))
    assert regression["run_name"] == "PR 42"
    assert regression["run_id"] == ""
    assert regression["candidate_name"] == "prompt-v2"
    assert regression["scenario_id"] == str(first_id)
    assert regression["scenario_version"] == "2"
    assert regression["scenario_name"] == "'=cmd|' /C calc'!A0"
    assert regression["verdict"] == "regression"
    assert regression["blocks_release"] == "true"
    assert regression["quarantined"] == "false"
    assert regression["baseline_passed"] == "2"
    assert regression["baseline_repeats"] == "2"
    assert regression["baseline_pass_rate"] == "1.0000"
    assert regression["candidate_passed"] == "1"
    assert regression["candidate_pass_rate"] == "0.5000"
    assert regression["flakiness_score"] == "0.0000"
    assert regression["noise_margin"] == "0.0000"
    assert regression["run_url"] == "https://bv.example/runs/run-1"
    assert "stable baseline" in regression["reason"]
    assert passed["scenario_name"] == 'Refund, "quoted"\nsecond line'
    assert passed["verdict"] == "pass"
    assert passed["run_url"] == "https://bv.example/runs/run-1"
    assert passed["scenario_id"] == ""


def test_sanitize_csv_cell_neutralizes_formula_starters() -> None:
    assert sanitize_csv_cell("=1+1") == "'=1+1"
    assert sanitize_csv_cell("  +SUM(A1)") == "'  +SUM(A1)"
    assert sanitize_csv_cell("-2") == "'-2"
    assert sanitize_csv_cell("@cmd") == "'@cmd"
    assert sanitize_csv_cell("\tcmd") == "'\tcmd"
    assert sanitize_csv_cell("safe value") == "safe value"


def test_csv_report_handles_flaky_and_improved_rows() -> None:
    suite = _suite(
        _comparison("Flaky", baseline_passed=1, candidate_passed=1, baseline_total=2),
        _comparison("Fixed", baseline_passed=0, candidate_passed=2),
        run_url=None,
    )
    rows = list(csv.DictReader(io.StringIO(render_csv(suite))))
    assert rows[0]["verdict"] == "flaky"
    assert rows[0]["quarantined"] == "true"
    assert rows[0]["blocks_release"] == "false"
    assert rows[0]["baseline_pass_rate"] == "0.5000"
    assert rows[0]["run_url"] == ""
    assert rows[1]["verdict"] == "improved"
    assert rows[1]["quarantined"] == "false"


def test_escape_markdown_collapses_whitespace() -> None:
    assert escape_markdown(" a\n b\tc ") == "a b c"
    assert escape_markdown("`code` _under_ [x](y)") == "\\`code\\` \\_under\\_ \\[x\\](y)"


def test_junit_report_maps_verdicts_and_escapes_xml() -> None:
    suite = _suite(
        _comparison('Pass <ok> & "quoted"'),
        _comparison("Regressed \x01", candidate_passed=0),
        _comparison("Flaky", baseline_passed=1, candidate_passed=1, baseline_total=2),
        _comparison("Fixed", baseline_passed=0, candidate_passed=2),
        candidate_name="cand <&>",
        run_name="Run <42>",
        uploaded=True,
    )
    xml_text = render_junit(suite)
    assert xml_text.startswith("<?xml version='1.0' encoding='utf-8'?>")
    root = ET.fromstring(xml_text)  # noqa: S314
    assert root.tag == "testsuites"
    assert root.attrib["tests"] == "4"
    assert root.attrib["failures"] == "1"
    assert root.attrib["skipped"] == "1"
    testsuite = root.find("testsuite")
    assert testsuite is not None
    assert testsuite.attrib["name"] == "Run <42>"
    assert testsuite.attrib["tests"] == "4"
    assert testsuite.attrib["failures"] == "1"
    assert testsuite.attrib["errors"] == "0"
    assert testsuite.attrib["skipped"] == "1"
    assert testsuite.attrib["time"] == "0.200"

    props = {
        prop.attrib["name"]: prop.attrib["value"]
        for prop in testsuite.findall("./properties/property")
    }
    assert props["verdict"] == "regression"
    assert props["candidate"] == "cand <&>"
    assert props["run_url"] == "https://bv.example/runs/run-1"
    cases = testsuite.findall("testcase")
    assert len(cases) == 4
    assert cases[0].attrib["name"] == 'Pass <ok> & "quoted"'
    assert cases[0].attrib["time"] == "0.050"
    assert cases[0].find("system-out") is not None
    assert cases[1].attrib["name"] == "Regressed \ufffd"
    failure = cases[1].find("failure")
    assert failure is not None
    assert failure.attrib["type"] == "regression"
    assert "stable baseline" in failure.attrib["message"]
    assert failure.text is not None
    assert "Candidate: 0/2 passes" in failure.text
    skipped = cases[2].find("skipped")
    assert skipped is not None
    assert "Quarantined" in skipped.attrib["message"]
    assert cases[3].find("system-out") is not None
    assert cases[3].find("failure") is None


def test_suite_to_dict_and_combined_run_payload_validate() -> None:
    first_id = uuid.uuid4()
    second_id = uuid.uuid4()
    suite = _suite(
        _comparison("Refund ORD-1001"),
        _comparison("Refund ORD-1002", candidate_passed=1),
        scenario_ids=(first_id, second_id),
        uploaded=True,
    )
    data = suite.to_dict()
    assert data["verdict"] == "regression"
    assert data["blocks_release"] is True
    assert data["counts"] == {
        "total": 2,
        "regression": 1,
        "flaky": 0,
        "improved": 0,
        "pass": 1,
    }
    assert data["uploaded"] is True
    assert data["run_url"] == "https://bv.example/runs/run-1"
    assert data["upload_error"] is None
    assert data["scenarios"][0]["scenario_id"] == str(first_id)
    assert data["scenarios"][0]["scenario_version"] == 2
    assert data["scenarios"][1]["scenario_id"] == str(second_id)

    payload = build_run_payload(
        suite,
        name="PR 42",
        candidate_description="Tighter prompt",
    )
    RunCreate.model_validate(payload)
    assert payload["name"] == "PR 42"
    assert payload["candidate"] == {
        "name": "prompt-v2",
        "metadata": {},
        "description": "Tighter prompt",
    }
    assert [item["scenario_id"] for item in payload["scenarios"]] == [
        str(first_id),
        str(second_id),
    ]
    assert all(len(item["baseline"]) == 2 for item in payload["scenarios"])
    assert describe_counts(suite.counts) == "2 scenarios: 1 regression, 1 pass"


def test_suite_and_url_validation_rules() -> None:
    with pytest.raises(ValueError, match="at least one scenario"):
        SuiteReport(scenarios=())
    comparison = _comparison("Only")
    with pytest.raises(ValueError, match="requires scenario_id"):
        ScenarioReport(comparison=comparison, scenario_version=1)
    with pytest.raises(ValueError, match="at least 1"):
        ScenarioReport(comparison=comparison, scenario_id=uuid.uuid4(), scenario_version=0)
    suite = _suite(comparison)
    with pytest.raises(ValueError, match="scenario_id"):
        build_run_payload(suite, name="Local")
    assert normalize_http_url("https://api.example/") == "https://api.example"
    assert normalize_http_url("", allow_empty=True) == ""
    with pytest.raises(ValueError, match="http\\(s\\) URL"):
        normalize_http_url("ftp://api.example")
    with pytest.raises(ValueError, match="http\\(s\\) URL"):
        normalize_http_url("https://api.example/a b")
    with pytest.raises(ValueError, match="http\\(s\\) URL"):
        normalize_http_url("not a url")


def test_verdict_result_fields_are_exposed_in_json() -> None:
    comparison = _comparison("Refund ORD-1001", candidate_passed=1)
    assert isinstance(comparison.verdict, VerdictResult)
    suite = _suite(comparison)
    data = suite.to_dict()
    assert data["scenarios"][0]["reason"] == comparison.verdict.reason
    assert data["scenarios"][0]["stats"]["candidate_passed"] == 1
