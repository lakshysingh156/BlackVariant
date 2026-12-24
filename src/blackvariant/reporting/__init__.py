"""Report rendering, GitHub PR comments and run-payload helpers."""

from blackvariant.reporting.csv import (
    CSV_COLUMNS,
    ScenarioCsvRow,
    render_csv,
    render_csv_rows,
    sanitize_csv_cell,
)
from blackvariant.reporting.github import (
    COMMENT_MARKER,
    GitHubCommentError,
    PostedComment,
    upsert_pr_comment,
    validate_github_api_url,
    validate_pr_comment_target,
)
from blackvariant.reporting.junit import render_junit
from blackvariant.reporting.markdown import escape_markdown, render_markdown
from blackvariant.reporting.suite import (
    ReportContext,
    ScenarioReport,
    SuiteReport,
    build_run_payload,
    describe_counts,
    normalize_http_url,
    safe_http_url,
)

__all__ = [
    "COMMENT_MARKER",
    "CSV_COLUMNS",
    "GitHubCommentError",
    "PostedComment",
    "ReportContext",
    "ScenarioCsvRow",
    "ScenarioReport",
    "SuiteReport",
    "build_run_payload",
    "describe_counts",
    "escape_markdown",
    "normalize_http_url",
    "render_csv",
    "render_csv_rows",
    "render_junit",
    "render_markdown",
    "safe_http_url",
    "sanitize_csv_cell",
    "upsert_pr_comment",
    "validate_github_api_url",
    "validate_pr_comment_target",
]
