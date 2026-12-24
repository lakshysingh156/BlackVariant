"""`bv ci`: multi-scenario runs, combined upload, reports, PR comments and exit codes."""

import json
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import httpx
import pytest
from typer.testing import CliRunner

from blackvariant import cli as cli_module
from blackvariant.cli import app
from blackvariant.examples.refund_agent import replay_entrypoint
from blackvariant.reporting import GitHubCommentError, PostedComment
from blackvariant.schemas.run import RunCreate
from blackvariant.schemas.trace import Message
from blackvariant.sdk import UploadError

runner = CliRunner()
EXAMPLES = Path(__file__).resolve().parents[2] / "src" / "blackvariant" / "examples"
AGENT = "blackvariant.examples.refund_agent:replay_entrypoint"
FAKES = "blackvariant.examples.refund_fakes:make_fake_world"
ALT_AGENT = "tests.unit.test_cli_ci:alternating_agent"
FAIL_1001 = "tests.unit.test_cli_ci:fail_1001"

_alternating_calls: int = 0


def alternating_agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
    global _alternating_calls
    _alternating_calls += 1
    if _alternating_calls % 2 == 1:
        return replay_entrypoint(messages, tools=tools)
    return "Sorry, I cannot refund this order."


def fail_1001(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
    user_text = " ".join(message.content or "" for message in messages if message.role == "user")
    if "ORD-1001" in user_text:
        return "Sorry, I cannot refund this order."
    return replay_entrypoint(messages, tools=tools)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "BV_API_URL",
        "BV_API_KEY",
        "BV_WEB_URL",
        "GITHUB_TOKEN",
        "GITHUB_REPOSITORY",
        "BV_PR_NUMBER",
        "GITHUB_API_URL",
        "BV_GITHUB_COMMENT_AUTHOR",
    ):
        monkeypatch.delenv(name, raising=False)


def _text(result: Any) -> str:
    stderr = getattr(result, "stderr", "") or ""
    return f"{result.output}{stderr}"


def _scenario_file(name: str = "refund_scenario.yaml") -> str:
    return str(EXAMPLES / name)


def _ci_args(
    specs: list[str],
    *extra: str,
    baseline_agent: str = AGENT,
    candidate_agent: str = AGENT,
    repeats: str = "2",
) -> list[str]:
    return [
        "ci",
        *specs,
        "--baseline-agent",
        baseline_agent,
        "--baseline-fakes",
        FAKES,
        "--candidate-agent",
        candidate_agent,
        "--candidate-fakes",
        FAKES,
        "--repeats",
        repeats,
        *extra,
    ]


def test_ci_local_pass_prints_summary_and_writes_reports(tmp_path: Path) -> None:
    markdown_path = tmp_path / "report.md"
    junit_path = tmp_path / "junit.xml"
    csv_path = tmp_path / "report.csv"
    result = runner.invoke(
        app,
        _ci_args(
            [_scenario_file(), _scenario_file("refund_scenario_already_refunded.yaml")],
            "--markdown",
            str(markdown_path),
            "--junit",
            str(junit_path),
            "--csv",
            str(csv_path),
            "--candidate-name",
            "prompt-v2",
        ),
    )
    assert result.exit_code == 0, _text(result)
    output = _text(result)
    assert "PASS  2 scenarios: 2 pass" in output
    assert "PASS  Refund ORD-1001" in output
    assert "PASS  Refund ORD-1003 (already refunded)" in output
    assert "baseline: 2/2 passes" in output
    assert "candidate: 2/2 passes" in output
    assert "run:" not in output

    markdown = markdown_path.read_text(encoding="utf-8")
    assert "**Verdict: PASS** — 2 scenarios: 2 pass." in markdown
    assert "- **Candidate:** prompt-v2" in markdown
    assert "- **Run:** Blackvariant CI" in markdown
    assert "- **Run:** local only (not uploaded)" in markdown
    assert "| Refund ORD-1001 | **PASS** | 2/2 | 2/2 | 0.00 |" in markdown

    root = ET.fromstring(junit_path.read_text(encoding="utf-8"))  # noqa: S314
    assert root.attrib["tests"] == "2"
    assert root.attrib["failures"] == "0"
    assert root.attrib["skipped"] == "0"
    cases = root.findall("./testsuite/testcase")
    assert [case.attrib["name"] for case in cases] == [
        "Refund ORD-1001",
        "Refund ORD-1003 (already refunded)",
    ]
    assert all(case.find("failure") is None for case in cases)

    csv_lines = csv_path.read_text(encoding="utf-8").splitlines()
    assert len(csv_lines) == 3
    assert csv_lines[0].startswith("run_name,run_id,candidate_name,scenario_id,scenario_name,")
    assert csv_lines[1].startswith("Blackvariant CI,,prompt-v2,,Refund ORD-1001,,pass,false,false,")
    assert "Refund ORD-1003 (already refunded)" in csv_lines[2]


def test_ci_mixed_regression_exits_one_with_combined_report(tmp_path: Path) -> None:
    markdown_path = tmp_path / "report.md"
    result = runner.invoke(
        app,
        _ci_args(
            [_scenario_file(), _scenario_file("refund_scenario_already_refunded.yaml")],
            "--markdown",
            str(markdown_path),
            candidate_agent=FAIL_1001,
        ),
    )
    assert result.exit_code == 1, _text(result)
    output = _text(result)
    assert "REGRESSION  2 scenarios: 1 regression, 1 pass" in output
    assert "REGRESSION  Refund ORD-1001" in output
    assert "PASS  Refund ORD-1003 (already refunded)" in output
    assert "candidate: 0/2 passes" in output
    assert "stable baseline" in output
    markdown = markdown_path.read_text(encoding="utf-8")
    assert "**Verdict: REGRESSION** — 2 scenarios: 1 regression, 1 pass." in markdown
    assert "| Refund ORD-1001 | **REGRESSION** | 2/2 | 0/2 | 0.00 |" in markdown
    assert "| Refund ORD-1003 (already refunded) | **PASS** | 2/2 | 2/2 | 0.00 |" in markdown


def test_ci_flaky_suite_is_quarantined_and_does_not_block(tmp_path: Path) -> None:
    global _alternating_calls
    _alternating_calls = 0
    markdown_path = tmp_path / "report.md"
    result = runner.invoke(
        app,
        _ci_args(
            [_scenario_file()],
            "--markdown",
            str(markdown_path),
            baseline_agent=ALT_AGENT,
            candidate_agent=ALT_AGENT,
        ),
    )
    assert result.exit_code == 0, _text(result)
    output = _text(result)
    assert "FLAKY  1 scenario: 1 flaky" in output
    assert "FLAKY  Refund ORD-1001" in output
    assert "quarantined: true" in output
    markdown = markdown_path.read_text(encoding="utf-8")
    assert "**Verdict: FLAKY** — 1 scenario: 1 flaky." in markdown
    assert "**FLAKY (quarantined)**" in markdown


def test_ci_json_output_is_machine_readable() -> None:
    result = runner.invoke(
        app,
        _ci_args(
            [_scenario_file(), _scenario_file("refund_scenario_already_refunded.yaml")],
            "--json",
            "--run-name",
            "PR 12",
        ),
    )
    assert result.exit_code == 0, _text(result)
    payload = json.loads(result.output)
    assert payload["verdict"] == "pass"
    assert payload["blocks_release"] is False
    assert payload["run"] == "PR 12"
    assert payload["candidate"] == "local candidate"
    assert payload["counts"] == {
        "total": 2,
        "regression": 0,
        "flaky": 0,
        "improved": 0,
        "pass": 2,
    }
    assert payload["uploaded"] is False
    assert payload["run_url"] is None
    assert payload["upload_error"] is None
    assert len(payload["scenarios"]) == 2
    assert "scenario_id" not in payload["scenarios"][0]
    assert payload["scenarios"][0]["stats"]["candidate_repeats"] == 2


def test_ci_uploads_one_combined_validated_run(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    scenario_one = uuid.uuid4()
    scenario_two = uuid.uuid4()

    def fake_upload(
        base_url: str,
        api_key: str,
        payload: Mapping[str, Any],
        *,
        idempotency_key: str | None = None,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        calls.append(
            {
                "base_url": base_url,
                "api_key": api_key,
                "payload": dict(payload),
                "idempotency_key": idempotency_key,
            }
        )
        return {"id": "run-789", "verdict": "pass"}

    monkeypatch.setattr(cli_module, "upload_run", fake_upload)
    result = runner.invoke(
        app,
        _ci_args(
            [
                f"{_scenario_file()}={scenario_one}",
                f"{_scenario_file('refund_scenario_already_refunded.yaml')}={scenario_two}@3",
            ],
            "--api-url",
            "http://api.test/",
            "--api-key",
            "bv_secret",
            "--web-url",
            "https://console.test/",
            "--candidate-name",
            "prompt-v2",
            "--candidate-description",
            "Tighter refund policy",
            "--run-name",
            "PR 9",
            "--json",
        ),
    )
    assert result.exit_code == 0, _text(result)
    assert len(calls) == 1
    call = calls[0]
    assert call["base_url"] == "http://api.test"
    assert call["api_key"] == "bv_secret"
    assert call["idempotency_key"]
    payload = call["payload"]
    assert payload["name"] == "PR 9"
    assert payload["candidate"] == {
        "name": "prompt-v2",
        "metadata": {},
        "description": "Tighter refund policy",
    }
    assert [item["scenario_id"] for item in payload["scenarios"]] == [
        str(scenario_one),
        str(scenario_two),
    ]
    assert "scenario_version" not in payload["scenarios"][0]
    assert payload["scenarios"][1]["scenario_version"] == 3
    assert all(len(item["baseline"]) == 2 for item in payload["scenarios"])
    RunCreate.model_validate(payload)
    output = json.loads(result.output)
    assert output["uploaded"] is True
    assert output["run_url"] == "https://console.test/runs/run-789"
    assert output["uploaded_run"] == {"id": "run-789", "verdict": "pass"}


def test_ci_upload_failure_still_writes_reports_and_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fake_upload(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise UploadError(500, "database unavailable", {"detail": "database unavailable"})

    monkeypatch.setattr(cli_module, "upload_run", fake_upload)
    markdown_path = tmp_path / "report.md"
    junit_path = tmp_path / "junit.xml"
    csv_path = tmp_path / "report.csv"
    result = runner.invoke(
        app,
        _ci_args(
            [f"{_scenario_file()}={uuid.uuid4()}"],
            "--api-url",
            "http://api.test",
            "--api-key",
            "bv_secret",
            "--markdown",
            str(markdown_path),
            "--junit",
            str(junit_path),
            "--csv",
            str(csv_path),
        ),
    )
    assert result.exit_code == 1, _text(result)
    assert "PASS  Refund ORD-1001" in _text(result)
    assert "upload failed (HTTP 500): database unavailable" in _text(result)
    markdown = markdown_path.read_text(encoding="utf-8")
    assert "- **Upload failed:** upload failed (HTTP 500): database unavailable" in markdown
    assert "local only" not in markdown
    root = ET.fromstring(junit_path.read_text(encoding="utf-8"))  # noqa: S314
    props = {
        prop.attrib["name"]: prop.attrib["value"]
        for prop in root.findall("./testsuite/properties/property")
    }
    assert props["upload_error"] == "upload failed (HTTP 500): database unavailable"
    csv_text = csv_path.read_text(encoding="utf-8")
    assert "\n" in csv_text
    assert ",Refund ORD-1001," in csv_text
    assert "upload failed" not in csv_text


def test_ci_network_upload_failure_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_upload(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(cli_module, "upload_run", fake_upload)
    result = runner.invoke(
        app,
        _ci_args(
            [f"{_scenario_file()}={uuid.uuid4()}"],
            "--api-url",
            "http://api.test",
            "--api-key",
            "bv_secret",
        ),
    )
    assert result.exit_code == 1, _text(result)
    assert "upload failed: connection refused" in _text(result)


def test_ci_pr_comment_posts_report_and_uses_env_secrets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    captured: list[dict[str, Any]] = []

    def fake_comment(**kwargs: Any) -> PostedComment:
        captured.append(kwargs)
        return PostedComment(
            comment_id=77,
            url="https://github.com/acme/agent/pull/9#issuecomment-77",
            updated=False,
        )

    monkeypatch.setattr(cli_module, "upsert_pr_comment", fake_comment)
    monkeypatch.setenv("GITHUB_TOKEN", "ghs_super_secret")
    monkeypatch.setenv("GITHUB_REPOSITORY", "acme/agent")
    monkeypatch.setenv("BV_PR_NUMBER", "9")
    markdown_path = tmp_path / "report.md"
    result = runner.invoke(
        app,
        _ci_args(
            [_scenario_file()],
            "--markdown",
            str(markdown_path),
            "--post-pr-comment",
        ),
    )
    assert result.exit_code == 0, _text(result)
    output = _text(result)
    assert "pr comment: posted #77" in output
    assert "ghs_super_secret" not in output
    assert len(captured) == 1
    call = captured[0]
    assert call["token"] == "ghs_super_secret"
    assert call["repository"] == "acme/agent"
    assert call["pull_number"] == 9
    assert call["comment_author"] == "github-actions[bot]"
    assert call["api_url"] is None
    assert call["body"] == markdown_path.read_text(encoding="utf-8")
    assert "ghs_super_secret" not in call["body"]


def test_ci_pr_comment_json_and_failure_warning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = 0

    def fake_comment(**_kwargs: Any) -> PostedComment:
        nonlocal calls
        calls += 1
        if calls == 1:
            return PostedComment(comment_id=5, url=None, updated=True)
        raise GitHubCommentError("GitHub API request failed (403): denied", status_code=403)

    monkeypatch.setattr(cli_module, "upsert_pr_comment", fake_comment)
    base_extra = [
        "--post-pr-comment",
        "--github-token",
        "ghs_super_secret",
        "--github-repository",
        "acme/agent",
        "--pr-number",
        "9",
        "--json",
    ]
    updated = runner.invoke(app, _ci_args([_scenario_file()], *base_extra))
    assert updated.exit_code == 0, _text(updated)
    payload = json.loads(updated.output)
    assert payload["pr_comment"] == {
        "status": "updated",
        "id": 5,
        "url": None,
    }

    failed = runner.invoke(app, _ci_args([_scenario_file()], *base_extra))
    assert failed.exit_code == 0, _text(failed)
    assert "warning: PR comment failed: GitHub API request failed (403): denied" in _text(failed)
    failed_payload = json.loads(failed.stdout)
    assert failed_payload["pr_comment"] == {
        "status": "failed",
        "error": "GitHub API request failed (403): denied",
    }
    assert "ghs_super_secret" not in _text(failed)

    regression_failed = runner.invoke(
        app,
        _ci_args(
            [_scenario_file()],
            *base_extra,
            candidate_agent=FAIL_1001,
        ),
    )
    assert regression_failed.exit_code == 1, _text(regression_failed)
    assert "warning: PR comment failed" in _text(regression_failed)


def test_ci_rejects_invalid_scenario_specs() -> None:
    valid_id = str(uuid.uuid4())
    cases = [
        ([_scenario_file(), f"{_scenario_file()}={valid_id}"], "either every scenario spec"),
        ([f"{_scenario_file()}=not-a-uuid"], "not a valid UUID"),
        ([f"{_scenario_file()}={valid_id}@0"], "scenario version must be at least 1"),
        ([f"{_scenario_file()}={valid_id}@x"], "expected PATH or PATH=SCENARIO_ID"),
        ([f"{_scenario_file()}="], "expected PATH or PATH=SCENARIO_ID"),
        (["="], "expected PATH or PATH=SCENARIO_ID"),
        (
            [f"{_scenario_file()}={valid_id}", f"{_scenario_file()}={valid_id}"],
            "duplicate scenario id",
        ),
    ]
    for specs, expected in cases:
        result = runner.invoke(app, _ci_args(specs))
        assert result.exit_code == 2, _text(result)
        assert expected in _text(result)


def test_ci_rejects_empty_and_too_many_scenarios() -> None:
    empty = runner.invoke(app, _ci_args([""]))
    assert empty.exit_code == 2, _text(empty)
    assert "scenario spec cannot be empty" in _text(empty)

    too_many = runner.invoke(
        app,
        _ci_args([f"{_scenario_file()}={uuid.uuid4()}" for _ in range(51)]),
    )
    assert too_many.exit_code == 2, _text(too_many)
    assert "at most 50 scenarios" in _text(too_many)


def test_ci_rejects_invalid_upload_and_pr_comment_config() -> None:
    scenario_id = str(uuid.uuid4())
    missing_upload = runner.invoke(
        app,
        _ci_args([f"{_scenario_file()}={scenario_id}"]),
    )
    assert missing_upload.exit_code == 2, _text(missing_upload)
    assert "uploading scenarios requires --api-url and --api-key" in _text(missing_upload)

    bad_api_url = runner.invoke(
        app,
        _ci_args(
            [f"{_scenario_file()}={scenario_id}"],
            "--api-url",
            "ftp://api.test",
            "--api-key",
            "k",
        ),
    )
    assert bad_api_url.exit_code == 2, _text(bad_api_url)
    assert "--api-url must be an http(s) URL" in _text(bad_api_url)

    bad_web_url = runner.invoke(
        app,
        _ci_args([_scenario_file()], "--web-url", "not-a-url"),
    )
    assert bad_web_url.exit_code == 2, _text(bad_web_url)
    assert "--web-url must be an http(s) URL" in _text(bad_web_url)

    missing_token = runner.invoke(
        app,
        _ci_args(
            [_scenario_file()],
            "--post-pr-comment",
            "--github-repository",
            "acme/agent",
            "--pr-number",
            "9",
        ),
    )
    assert missing_token.exit_code == 2, _text(missing_token)
    assert "--post-pr-comment requires --github-token" in _text(missing_token)

    missing_repo = runner.invoke(
        app,
        _ci_args(
            [_scenario_file()],
            "--post-pr-comment",
            "--github-token",
            "t",
            "--pr-number",
            "9",
        ),
    )
    assert missing_repo.exit_code == 2, _text(missing_repo)
    assert "--post-pr-comment requires --github-repository" in _text(missing_repo)

    missing_pr = runner.invoke(
        app,
        _ci_args(
            [_scenario_file()],
            "--post-pr-comment",
            "--github-token",
            "t",
            "--github-repository",
            "acme/agent",
        ),
    )
    assert missing_pr.exit_code == 2, _text(missing_pr)
    assert "--post-pr-comment requires --pr-number" in _text(missing_pr)

    bad_pr = runner.invoke(
        app,
        _ci_args(
            [_scenario_file()],
            "--post-pr-comment",
            "--github-token",
            "t",
            "--github-repository",
            "acme/agent",
            "--pr-number",
            "0",
        ),
    )
    assert bad_pr.exit_code == 2, _text(bad_pr)
    assert "--pr-number must be at least 1" in _text(bad_pr)

    bad_repo = runner.invoke(
        app,
        _ci_args(
            [_scenario_file()],
            "--post-pr-comment",
            "--github-token",
            "t",
            "--github-repository",
            "bad repo",
            "--pr-number",
            "9",
        ),
    )
    assert bad_repo.exit_code == 2, _text(bad_repo)
    assert "owner/name" in _text(bad_repo)

    bad_github_api = runner.invoke(
        app,
        _ci_args(
            [_scenario_file()],
            "--post-pr-comment",
            "--github-token",
            "t",
            "--github-repository",
            "acme/agent",
            "--pr-number",
            "9",
            "--github-api-url",
            "ftp://github.test",
        ),
    )
    assert bad_github_api.exit_code == 2, _text(bad_github_api)
    assert "--github-api-url must be an http(s) URL" in _text(bad_github_api)

    plaintext_github_api = runner.invoke(
        app,
        _ci_args(
            [_scenario_file()],
            "--post-pr-comment",
            "--github-token",
            "t",
            "--github-repository",
            "acme/agent",
            "--pr-number",
            "9",
            "--github-api-url",
            "http://github.test",
        ),
    )
    assert plaintext_github_api.exit_code == 2, _text(plaintext_github_api)
    assert "must use https" in _text(plaintext_github_api)


def test_ci_reports_bad_scenario_files_and_entrypoints(tmp_path: Path) -> None:
    bad_file = tmp_path / "bad.yaml"
    bad_file.write_text("name: [broken", encoding="utf-8")
    invalid = runner.invoke(app, _ci_args([str(bad_file)]))
    assert invalid.exit_code == 2, _text(invalid)
    assert "invalid scenario" in _text(invalid)
    assert "invalid_yaml" in _text(invalid)

    missing = runner.invoke(app, _ci_args([str(tmp_path / "missing.yaml")]))
    assert missing.exit_code == 2, _text(missing)
    assert "cannot read scenario file" in _text(missing)

    bad_agent = runner.invoke(
        app,
        _ci_args([_scenario_file()], baseline_agent="no.such.module:agent"),
    )
    assert bad_agent.exit_code == 2, _text(bad_agent)
    assert "Could not import module" in _text(bad_agent)

    bad_fakes = runner.invoke(
        app,
        _ci_args(
            [_scenario_file()],
            "--baseline-fakes",
            "builtins:str",
        ),
    )
    assert bad_fakes.exit_code == 2, _text(bad_fakes)
    assert "Fakes factory must return a StatefulFake" in _text(bad_fakes)
