"""Markdown report rendering with escaping for untrusted names and reasons."""

import re

from blackvariant.reporting.suite import SuiteReport, describe_counts, safe_http_url

_WHITESPACE = re.compile(r"\s+")
_MARKDOWN_SPECIAL = re.compile(r"([\\`*_\[\]|])")


def escape_markdown(value: object) -> str:
    text = _WHITESPACE.sub(" ", str(value)).strip()
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return _MARKDOWN_SPECIAL.sub(r"\\\1", text)


def render_markdown(suite: SuiteReport) -> str:
    context = suite.context
    lines = [
        "## Blackvariant regression report",
        "",
        f"**Verdict: {suite.verdict.upper()}** — {describe_counts(suite.counts)}.",
        "",
        f"- **Candidate:** {escape_markdown(context.candidate_name)}",
    ]
    if context.run_name:
        lines.append(f"- **Run:** {escape_markdown(context.run_name)}")
    link = safe_http_url(context.run_url)
    if context.upload_error:
        lines.append(f"- **Upload failed:** {escape_markdown(context.upload_error)}")
    elif link is not None:
        lines.append(f"- **Run link:** [Open run in Blackvariant](<{link}>)")
    elif context.uploaded:
        lines.append("- **Run:** uploaded (link unavailable)")
    else:
        lines.append("- **Run:** local only (not uploaded)")
    lines += [
        "",
        "| Scenario | Verdict | Baseline | Candidate | Flakiness | Reason |",
        "| --- | --- | ---: | ---: | ---: | --- |",
    ]
    for report in suite.scenarios:
        verdict = report.comparison.verdict
        label = verdict.verdict.upper()
        if verdict.quarantined:
            label += " (quarantined)"
        lines.append(
            f"| {escape_markdown(report.comparison.scenario_name)} | **{label}** | "
            f"{verdict.baseline_passed}/{verdict.baseline_repeats} | "
            f"{verdict.candidate_passed}/{verdict.candidate_repeats} | "
            f"{verdict.flakiness_score:.2f} | {escape_markdown(verdict.reason)} |"
        )
    return "\n".join(lines) + "\n"
