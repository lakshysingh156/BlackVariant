"""Composite GitHub Action manifest checks: inputs, permissions expectations and safe script."""

from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def _manifest() -> dict[str, Any]:
    payload: Any = yaml.safe_load((REPO_ROOT / "action.yml").read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def test_action_manifest_is_composite_with_documented_inputs_and_outputs() -> None:
    manifest = _manifest()
    assert manifest["name"] == "Blackvariant"
    assert "pull-request" in manifest["description"]
    inputs = manifest["inputs"]
    required = {
        "api-url",
        "api-key",
        "scenarios",
        "baseline-agent",
        "candidate-agent",
    }
    assert required <= set(inputs)
    assert {name for name, spec in inputs.items() if spec.get("required")} == required
    assert inputs["repeats"]["default"] == "5"
    assert inputs["pr-comment"]["default"] == "true"
    assert inputs["markdown-report"]["default"] == "blackvariant-report.md"
    assert inputs["junit-report"]["default"] == "blackvariant-junit.xml"
    assert inputs["csv-report"]["default"] == "blackvariant-report.csv"
    outputs = manifest["outputs"]
    assert set(outputs) == {"markdown-report", "junit-report", "csv-report"}
    assert outputs["markdown-report"]["value"] == "${{ steps.ci.outputs.markdown-report }}"
    assert outputs["junit-report"]["value"] == "${{ steps.ci.outputs.junit-report }}"
    assert outputs["csv-report"]["value"] == "${{ steps.ci.outputs.csv-report }}"
    assert manifest["runs"]["using"] == "composite"
    steps = manifest["runs"]["steps"]
    assert len(steps) == 1
    step = steps[0]
    assert step["id"] == "ci"
    assert step["shell"] == "bash"


def test_action_passes_inputs_through_env_and_never_interpolates_them_in_bash() -> None:
    step = _manifest()["runs"]["steps"][0]
    env = step["env"]
    expected_env = {
        "BV_API_KEY": "${{ inputs.api-key }}",
        "GITHUB_TOKEN": "${{ inputs.github-token || github.token }}",
        "INPUT_API_URL": "${{ inputs.api-url }}",
        "INPUT_SCENARIOS": "${{ inputs.scenarios }}",
        "INPUT_BASELINE_AGENT": "${{ inputs.baseline-agent }}",
        "INPUT_CANDIDATE_AGENT": "${{ inputs.candidate-agent }}",
        "INPUT_BASELINE_FAKES": "${{ inputs.baseline-fakes }}",
        "INPUT_CANDIDATE_FAKES": "${{ inputs.candidate-fakes }}",
        "INPUT_REPEATS": "${{ inputs.repeats }}",
        "INPUT_CANDIDATE_NAME": "${{ inputs.candidate-name }}",
        "INPUT_CANDIDATE_DESCRIPTION": "${{ inputs.candidate-description }}",
        "INPUT_RUN_NAME": "${{ inputs.run-name }}",
        "INPUT_WEB_URL": "${{ inputs.web-url }}",
        "INPUT_MARKDOWN_REPORT": "${{ inputs.markdown-report }}",
        "INPUT_JUNIT_REPORT": "${{ inputs.junit-report }}",
        "INPUT_CSV_REPORT": "${{ inputs.csv-report }}",
        "INPUT_PR_COMMENT": "${{ inputs.pr-comment }}",
        "INPUT_GITHUB_REPOSITORY": "${{ inputs.github-repository }}",
        "INPUT_GITHUB_API_URL": "${{ inputs.github-api-url }}",
        "INPUT_PR_NUMBER": "${{ inputs.pr-number }}",
        "INPUT_EVENT_PR_NUMBER": "${{ github.event.pull_request.number }}",
    }
    for key, value in expected_env.items():
        assert env[key] == value
    script = step["run"]
    assert "${{" not in script
    assert "--api-key" not in script
    assert "API_KEY" not in script.replace("BV_API_KEY", "")
    assert "GITHUB_TOKEN" in env
    assert "echo" not in "\n".join(line for line in script.splitlines() if "GITHUB_TOKEN" in line)
    assert "--post-pr-comment" in script
    assert "GITHUB_ACTION_PATH" in script
    assert "uv run --locked --with" in script
    assert 'args+=("--")' in script
    assert "--markdown" in script
    assert "--junit" in script
    assert "--csv" in script
