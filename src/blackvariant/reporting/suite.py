"""Suite-level reports for CI, Markdown, JUnit XML and JSON output."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from blackvariant.compare import ScenarioComparisonResult
from blackvariant.compare.verdict import Verdict, aggregate_verdict
from blackvariant.schemas.run import RUN_SCHEMA_VERSION

_COUNT_ORDER: tuple[Verdict, ...] = ("regression", "flaky", "improved", "pass")


def normalize_http_url(value: str, *, allow_empty: bool = False) -> str:
    """Validate an http(s) base URL and return it without trailing slashes."""
    url = value.strip()
    if not url and allow_empty:
        return ""
    if not url or any(ch.isspace() for ch in url):
        raise ValueError("must be an http(s) URL.")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError("must be an http(s) URL.")
    return url.rstrip("/")


def safe_http_url(value: str | None) -> str | None:
    """Return a URL that is safe to embed in Markdown/XML, or None."""
    if value is None:
        return None
    try:
        url = normalize_http_url(value)
    except ValueError:
        return None
    if any(ch in url for ch in "()<>\\"):
        return None
    return url


@dataclass(frozen=True, slots=True)
class ScenarioReport:
    comparison: ScenarioComparisonResult
    scenario_id: uuid.UUID | None = None
    scenario_version: int | None = None

    def __post_init__(self) -> None:
        if self.scenario_version is not None:
            if self.scenario_id is None:
                raise ValueError("scenario_version requires scenario_id.")
            if self.scenario_version < 1:
                raise ValueError("scenario_version must be at least 1.")


@dataclass(frozen=True, slots=True)
class ReportContext:
    candidate_name: str = "local candidate"
    run_name: str | None = None
    run_url: str | None = None
    upload_error: str | None = None
    uploaded: bool = False


@dataclass(frozen=True, slots=True)
class SuiteReport:
    scenarios: tuple[ScenarioReport, ...]
    context: ReportContext = field(default_factory=ReportContext)

    def __post_init__(self) -> None:
        if not self.scenarios:
            raise ValueError("A suite report needs at least one scenario.")

    @property
    def verdict(self) -> Verdict:
        return aggregate_verdict(report.comparison.verdict.verdict for report in self.scenarios)

    @property
    def blocks_release(self) -> bool:
        return self.verdict == "regression"

    @property
    def counts(self) -> dict[str, int]:
        counts: dict[str, int] = {"total": len(self.scenarios)}
        for verdict in _COUNT_ORDER:
            counts[verdict] = sum(
                1 for report in self.scenarios if report.comparison.verdict.verdict == verdict
            )
        return counts

    def to_dict(self) -> dict[str, Any]:
        scenario_payloads: list[dict[str, Any]] = []
        for report in self.scenarios:
            item = report.comparison.to_dict()
            if report.scenario_id is not None:
                item["scenario_id"] = str(report.scenario_id)
            if report.scenario_version is not None:
                item["scenario_version"] = report.scenario_version
            scenario_payloads.append(item)
        return {
            "run": self.context.run_name,
            "candidate": self.context.candidate_name,
            "verdict": self.verdict,
            "blocks_release": self.blocks_release,
            "counts": self.counts,
            "uploaded": self.context.uploaded,
            "run_url": self.context.run_url,
            "upload_error": self.context.upload_error,
            "scenarios": scenario_payloads,
        }


def describe_counts(counts: Mapping[str, int]) -> str:
    total = counts.get("total", 0)
    label = "scenario" if total == 1 else "scenarios"
    parts = [f"{counts[verdict]} {verdict}" for verdict in _COUNT_ORDER if counts.get(verdict)]
    detail = ", ".join(parts) if parts else "none"
    return f"{total} {label}: {detail}"


def build_run_payload(
    suite: SuiteReport,
    *,
    name: str,
    candidate_description: str | None = None,
) -> dict[str, Any]:
    scenarios: list[dict[str, Any]] = []
    for report in suite.scenarios:
        if report.scenario_id is None:
            raise ValueError("Every scenario needs a scenario_id before upload.")
        scenarios.append(
            report.comparison.to_scenario_payload(
                scenario_id=report.scenario_id,
                scenario_version=report.scenario_version,
            )
        )
    candidate: dict[str, Any] = {"name": suite.context.candidate_name, "metadata": {}}
    if candidate_description is not None:
        candidate["description"] = candidate_description
    return {
        "schema_version": RUN_SCHEMA_VERSION,
        "name": name,
        "candidate": candidate,
        "metadata": {},
        "scenarios": scenarios,
    }
