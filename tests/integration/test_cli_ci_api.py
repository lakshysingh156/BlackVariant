"""Real API integration: a `bv ci` combined multi-scenario upload is accepted and stored."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from blackvariant import cli as cli_module
from blackvariant.cli import app
from blackvariant.sdk import UploadError
from tests.integration.helpers import SeededProject

pytestmark = pytest.mark.integration

runner = CliRunner()
REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = REPO_ROOT / "src" / "blackvariant" / "examples"
AGENT = "blackvariant.examples.refund_agent:replay_entrypoint"
FAKES = "blackvariant.examples.refund_fakes:make_fake_world"


def _text(result: Any) -> str:
    stderr = getattr(result, "stderr", "") or ""
    return f"{result.output}{stderr}"


def _create_scenario(client: TestClient, tenant: SeededProject, path: Path) -> str:
    response = client.post(
        "/v1/scenarios",
        json={"yaml": path.read_text(encoding="utf-8")},
        headers={"Authorization": f"Bearer {tenant.api_key}"},
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def test_ci_command_uploads_combined_run_to_real_api(
    api_client: TestClient,
    tenant_a: SeededProject,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    first_id = _create_scenario(api_client, tenant_a, EXAMPLES / "refund_scenario.yaml")
    second_id = _create_scenario(
        api_client,
        tenant_a,
        EXAMPLES / "refund_scenario_already_refunded.yaml",
    )
    posted: list[dict[str, Any]] = []

    def fake_upload(
        base_url: str,
        api_key: str,
        payload: Mapping[str, Any],
        *,
        idempotency_key: str | None = None,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        assert base_url == "http://api.test"
        assert api_key == tenant_a.api_key
        response = api_client.post(
            "/v1/runs",
            json=payload,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Idempotency-Key": idempotency_key or "missing-key",
            },
        )
        if response.status_code >= 400:
            parsed = response.json()
            raise UploadError(
                response.status_code,
                str(parsed.get("detail", "upload failed")),
                parsed,
            )
        body: dict[str, Any] = response.json()
        posted.append(body)
        return body

    monkeypatch.setattr(cli_module, "upload_run", fake_upload)
    markdown_path = tmp_path / "ci-report.md"
    result = runner.invoke(
        app,
        [
            "ci",
            f"{EXAMPLES / 'refund_scenario.yaml'}={first_id}",
            f"{EXAMPLES / 'refund_scenario_already_refunded.yaml'}={second_id}@1",
            "--baseline-agent",
            AGENT,
            "--baseline-fakes",
            FAKES,
            "--candidate-agent",
            AGENT,
            "--candidate-fakes",
            FAKES,
            "--repeats",
            "1",
            "--api-url",
            "http://api.test",
            "--api-key",
            tenant_a.api_key,
            "--web-url",
            "https://console.test",
            "--candidate-name",
            "prompt-v2",
            "--run-name",
            "PR integration",
            "--markdown",
            str(markdown_path),
        ],
    )
    assert result.exit_code == 0, _text(result)
    assert len(posted) == 1
    body = posted[0]
    assert body["verdict"] == "pass"
    assert body["scenario_count"] == 2
    assert body["name"] == "PR integration"
    assert body["candidate"]["name"] == "prompt-v2"
    assert [verdict["scenario_id"] for verdict in body["verdicts"]] == [first_id, second_id]
    assert all(verdict["verdict"] == "pass" for verdict in body["verdicts"])
    run_id = body["id"]
    assert f"https://console.test/runs/{run_id}" in markdown_path.read_text(encoding="utf-8")

    stored = api_client.get(
        f"/v1/runs/{run_id}",
        headers={"Authorization": f"Bearer {tenant_a.api_key}"},
    )
    assert stored.status_code == 200, stored.text
    assert stored.json()["name"] == "PR integration"
    assert stored.json()["scenario_count"] == 2
