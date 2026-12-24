"""`bv compare` CLI: repeated baseline/candidate replay, verdicts, exit codes and upload."""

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
from blackvariant.schemas.run import RunCreate
from blackvariant.schemas.trace import Message
from blackvariant.sdk import UploadError

runner = CliRunner()
EXAMPLES = Path(__file__).resolve().parents[2] / "src" / "blackvariant" / "examples"
AGENT = "blackvariant.examples.refund_agent:replay_entrypoint"
FAKES = "blackvariant.examples.refund_fakes:make_fake_world"
CANDIDATE_FAILURE = "tests.unit.test_cli_compare:failing_candidate"


def failing_candidate(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
    del messages, tools
    return "Sorry, I cannot refund this order."


def _text(result: Any) -> str:
    stderr = getattr(result, "stderr", "") or ""
    return f"{result.output}{stderr}"


def _scenario_file(name: str = "refund_scenario.yaml") -> str:
    return str(EXAMPLES / name)


def _base_args(*extra: str) -> list[str]:
    return [
        "compare",
        _scenario_file(),
        "--baseline-agent",
        AGENT,
        "--baseline-fakes",
        FAKES,
        "--candidate-agent",
        AGENT,
        "--candidate-fakes",
        FAKES,
        "--repeats",
        "2",
        *extra,
    ]


def test_compare_pass_prints_summary_and_exits_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BV_API_URL", raising=False)
    monkeypatch.delenv("BV_API_KEY", raising=False)
    result = runner.invoke(app, _base_args())
    assert result.exit_code == 0, _text(result)
    output = _text(result)
    assert "PASS  Refund ORD-1001" in output
    assert "baseline: 2/2 passes" in output
    assert "candidate: 2/2 passes" in output
    assert "flakiness: 0.00" in output
    assert "reason: Pass rate unchanged at 2/2" in output
    assert "quarantined" not in output


def test_compare_json_output_contains_stats_and_repeat_details() -> None:
    result = runner.invoke(app, _base_args("--json"))
    assert result.exit_code == 0, _text(result)
    payload = json.loads(result.output)
    assert payload["scenario"] == "Refund ORD-1001"
    assert payload["verdict"] == "pass"
    assert payload["blocks_release"] is False
    assert payload["stats"]["baseline_repeats"] == 2
    assert payload["stats"]["candidate_passed"] == 2
    assert len(payload["baseline"]) == 2
    assert len(payload["candidate"]) == 2
    assert payload["baseline"][0]["final_answer"] == ("Refunded $49.99 (USD) for order ORD-1001.")
    assert payload["candidate"][1]["checks"][-1]["type"] == "answer_matches"


def test_compare_regression_exits_one_with_readable_reason() -> None:
    result = runner.invoke(
        app,
        [
            "compare",
            _scenario_file(),
            "--baseline-agent",
            AGENT,
            "--baseline-fakes",
            FAKES,
            "--candidate-agent",
            CANDIDATE_FAILURE,
            "--candidate-fakes",
            FAKES,
            "--repeats",
            "2",
        ],
    )
    assert result.exit_code == 1, _text(result)
    output = _text(result)
    assert "REGRESSION  Refund ORD-1001" in output
    assert "baseline: 2/2 passes" in output
    assert "candidate: 0/2 passes" in output
    assert "stable baseline" in output


def test_compare_improvement_exits_zero() -> None:
    result = runner.invoke(
        app,
        [
            "compare",
            _scenario_file(),
            "--baseline-agent",
            CANDIDATE_FAILURE,
            "--baseline-fakes",
            FAKES,
            "--candidate-agent",
            AGENT,
            "--candidate-fakes",
            FAKES,
            "--repeats",
            "2",
        ],
    )
    assert result.exit_code == 0, _text(result)
    assert "IMPROVED  Refund ORD-1001" in _text(result)


def test_compare_rejects_invalid_options() -> None:
    bad_repeats = runner.invoke(
        app,
        [
            "compare",
            _scenario_file(),
            "--baseline-agent",
            AGENT,
            "--candidate-agent",
            AGENT,
            "--repeats",
            "0",
        ],
    )
    assert bad_repeats.exit_code == 2, _text(bad_repeats)

    missing_upload_config = runner.invoke(
        app,
        _base_args("--scenario-id", str(uuid.uuid4())),
    )
    assert missing_upload_config.exit_code == 2, _text(missing_upload_config)
    assert "--scenario-id requires" in _text(missing_upload_config)

    version_without_id = runner.invoke(app, _base_args("--scenario-version", "1"))
    assert version_without_id.exit_code == 2, _text(version_without_id)
    assert "--scenario-version requires" in _text(version_without_id)

    bad_id = runner.invoke(
        app,
        _base_args("--scenario-id", "not-a-uuid", "--api-url", "http://api.test", "--api-key", "k"),
    )
    assert bad_id.exit_code == 2, _text(bad_id)

    bad_agent = runner.invoke(
        app,
        [
            "compare",
            _scenario_file(),
            "--baseline-agent",
            "nope.module:fn",
            "--candidate-agent",
            AGENT,
            "--repeats",
            "1",
        ],
    )
    assert bad_agent.exit_code == 2, _text(bad_agent)
    assert "Could not import module" in _text(bad_agent)


def test_compare_uploads_validated_run_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    scenario_id = uuid.uuid4()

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
        return {"id": "run-123", "verdict": "pass", "status": "completed"}

    monkeypatch.setattr(cli_module, "upload_run", fake_upload)
    result = runner.invoke(
        app,
        _base_args(
            "--scenario-id",
            str(scenario_id),
            "--scenario-version",
            "2",
            "--api-url",
            "http://api.test",
            "--api-key",
            "bv_secret",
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
    assert payload["candidate"]["name"] == "prompt-v2"
    assert payload["candidate"]["description"] == "Tighter refund policy"
    assert payload["scenarios"][0]["scenario_id"] == str(scenario_id)
    assert payload["scenarios"][0]["scenario_version"] == 2
    assert len(payload["scenarios"][0]["baseline"]) == 2
    assert len(payload["scenarios"][0]["candidate"]) == 2
    RunCreate.model_validate(payload)
    output = json.loads(result.output)
    assert output["uploaded_run"]["id"] == "run-123"
    assert output["verdict"] == "pass"


def test_compare_writes_markdown_junit_and_csv_reports_with_upload_link(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    scenario_id = uuid.uuid4()

    def fake_upload(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"id": "run-456", "verdict": "pass"}

    monkeypatch.setattr(cli_module, "upload_run", fake_upload)
    markdown_path = tmp_path / "compare.md"
    junit_path = tmp_path / "compare.xml"
    csv_path = tmp_path / "compare.csv"
    result = runner.invoke(
        app,
        _base_args(
            "--scenario-id",
            str(scenario_id),
            "--scenario-version",
            "2",
            "--api-url",
            "http://api.test",
            "--api-key",
            "bv_secret",
            "--web-url",
            "https://console.test/",
            "--candidate-name",
            "prompt-v2",
            "--markdown",
            str(markdown_path),
            "--junit",
            str(junit_path),
            "--csv",
            str(csv_path),
        ),
    )
    assert result.exit_code == 0, _text(result)
    markdown = markdown_path.read_text(encoding="utf-8")
    assert "**Verdict: PASS** - 1 scenario: 1 pass." in markdown
    assert "- **Candidate:** prompt-v2" in markdown
    assert "- **Run link:** [Open run in Blackvariant](<https://console.test/runs/run-456>)" in (
        markdown
    )
    assert "| Refund ORD-1001 | **PASS** | 2/2 | 2/2 | 0.00 |" in markdown
    root = ET.fromstring(junit_path.read_text(encoding="utf-8"))  # noqa: S314
    assert root.attrib["tests"] == "1"
    assert root.attrib["failures"] == "0"
    case = root.find("./testsuite/testcase")
    assert case is not None
    assert case.attrib["name"] == "Refund ORD-1001"
    props = {
        prop.attrib["name"]: prop.attrib["value"]
        for prop in root.findall("./testsuite/properties/property")
    }
    assert props["run_url"] == "https://console.test/runs/run-456"
    assert props["candidate"] == "prompt-v2"
    csv_lines = csv_path.read_text(encoding="utf-8").splitlines()
    assert len(csv_lines) == 2
    assert csv_lines[0].startswith("run_name,run_id,candidate_name,scenario_id,scenario_name,")
    assert (
        f",{scenario_id},Refund ORD-1001,2,pass,false,false,2,2,1.0000,2,2,1.0000," in csv_lines[1]
    )
    assert ",https://console.test/runs/run-456" in csv_lines[1]


def test_compare_upload_failure_writes_reports_and_exits_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fake_upload_problem(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise UploadError(409, "Key reused", {"title": "Idempotency Conflict"})

    monkeypatch.setattr(cli_module, "upload_run", fake_upload_problem)
    markdown_path = tmp_path / "compare.md"
    junit_path = tmp_path / "compare.xml"
    result = runner.invoke(
        app,
        _base_args(
            "--scenario-id",
            str(uuid.uuid4()),
            "--api-url",
            "http://api.test",
            "--api-key",
            "bv_secret",
            "--markdown",
            str(markdown_path),
            "--junit",
            str(junit_path),
        ),
    )
    assert result.exit_code == 1, _text(result)
    assert "upload failed (HTTP 409)" in _text(result)
    markdown = markdown_path.read_text(encoding="utf-8")
    assert "- **Upload failed:** upload failed (HTTP 409): Key reused" in markdown
    root = ET.fromstring(junit_path.read_text(encoding="utf-8"))  # noqa: S314
    props = {
        prop.attrib["name"]: prop.attrib["value"]
        for prop in root.findall("./testsuite/properties/property")
    }
    assert props["upload_error"] == "upload failed (HTTP 409): Key reused"


def test_compare_rejects_invalid_web_url() -> None:
    result = runner.invoke(app, _base_args("--web-url", "ftp://console.test"))
    assert result.exit_code == 2, _text(result)
    assert "--web-url must be an http(s) URL" in _text(result)


def test_compare_upload_human_output_and_upload_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario_id = str(uuid.uuid4())

    def fake_upload_success(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"id": "run-456", "verdict": "pass"}

    monkeypatch.setattr(cli_module, "upload_run", fake_upload_success)
    success = runner.invoke(
        app,
        _base_args(
            "--scenario-id",
            scenario_id,
            "--api-url",
            "http://api.test",
            "--api-key",
            "bv_secret",
        ),
    )
    assert success.exit_code == 0, _text(success)
    assert "run: run-456 (pass)" in _text(success)

    def fake_upload_problem(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise UploadError(409, "Key reused", {"title": "Idempotency Conflict"})

    monkeypatch.setattr(cli_module, "upload_run", fake_upload_problem)
    conflict = runner.invoke(
        app,
        _base_args(
            "--scenario-id",
            scenario_id,
            "--api-url",
            "http://api.test",
            "--api-key",
            "bv_secret",
        ),
    )
    assert conflict.exit_code == 1, _text(conflict)
    assert "upload failed (HTTP 409)" in _text(conflict)

    def fake_upload_network(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(cli_module, "upload_run", fake_upload_network)
    down = runner.invoke(
        app,
        _base_args(
            "--scenario-id",
            scenario_id,
            "--api-url",
            "http://api.test",
            "--api-key",
            "bv_secret",
        ),
    )
    assert down.exit_code == 1, _text(down)
    assert "upload failed: connection refused" in _text(down)
