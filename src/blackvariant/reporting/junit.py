"""JUnit XML report rendering for CI test reporters."""

import re
from typing import cast
from xml.etree import ElementTree as ET

from blackvariant.reporting.suite import ScenarioReport, SuiteReport, safe_http_url

_XML_INVALID = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _xml_safe(value: object) -> str:
    return _XML_INVALID.sub("\ufffd", str(value))


def _scenario_seconds(report: ScenarioReport) -> float:
    milliseconds = sum(record.latency_ms for record in report.comparison.baseline) + sum(
        record.latency_ms for record in report.comparison.candidate
    )
    return milliseconds / 1000.0


def _detail(report: ScenarioReport) -> str:
    verdict = report.comparison.verdict
    return (
        f"Verdict: {verdict.verdict}\n"
        f"Baseline: {verdict.baseline_passed}/{verdict.baseline_repeats} passes\n"
        f"Candidate: {verdict.candidate_passed}/{verdict.candidate_repeats} passes\n"
        f"Flakiness score: {verdict.flakiness_score:.2f}\n"
        f"Noise margin: {verdict.noise_margin:.2f}\n"
        f"Reason: {verdict.reason}"
    )


def _add_property(parent: ET.Element, name: str, value: str) -> None:
    ET.SubElement(parent, "property", {"name": name, "value": _xml_safe(value)})


def render_junit(suite: SuiteReport) -> str:
    counts = suite.counts
    seconds = sum(_scenario_seconds(report) for report in suite.scenarios)
    time_text = f"{seconds:.3f}"
    root = ET.Element(
        "testsuites",
        {
            "tests": str(counts["total"]),
            "failures": str(counts["regression"]),
            "skipped": str(counts["flaky"]),
            "time": time_text,
        },
    )
    testsuite = ET.SubElement(
        root,
        "testsuite",
        {
            "name": _xml_safe(suite.context.run_name or "Blackvariant"),
            "tests": str(counts["total"]),
            "failures": str(counts["regression"]),
            "errors": "0",
            "skipped": str(counts["flaky"]),
            "time": time_text,
        },
    )
    properties = ET.SubElement(testsuite, "properties")
    _add_property(properties, "verdict", suite.verdict)
    _add_property(properties, "candidate", suite.context.candidate_name)
    if suite.context.run_name:
        _add_property(properties, "run_name", suite.context.run_name)
    link = safe_http_url(suite.context.run_url)
    if link is not None:
        _add_property(properties, "run_url", link)
    if suite.context.upload_error:
        _add_property(properties, "upload_error", suite.context.upload_error)

    for report in suite.scenarios:
        comparison = report.comparison
        verdict = comparison.verdict
        testcase = ET.SubElement(
            testsuite,
            "testcase",
            {
                "classname": "blackvariant",
                "name": _xml_safe(comparison.scenario_name),
                "time": f"{_scenario_seconds(report):.3f}",
            },
        )
        detail = _xml_safe(_detail(report))
        if verdict.verdict == "regression":
            failure = ET.SubElement(
                testcase,
                "failure",
                {"message": _xml_safe(verdict.reason), "type": "regression"},
            )
            failure.text = detail
        elif verdict.quarantined:
            skipped = ET.SubElement(
                testcase,
                "skipped",
                {"message": _xml_safe(verdict.reason)},
            )
            skipped.text = detail
        else:
            output = ET.SubElement(testcase, "system-out")
            output.text = detail

    ET.indent(root, space="  ")
    raw = cast(bytes, ET.tostring(root, encoding="utf-8", xml_declaration=True))
    return raw.decode("utf-8") + "\n"
