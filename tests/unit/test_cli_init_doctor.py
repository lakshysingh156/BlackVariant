"""Unit tests for `bv init` and `bv doctor` CLI commands."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from blackvariant.cli import app

runner = CliRunner()


def test_init_scaffolds_scenario_and_workflow(tmp_path: Path) -> None:
    result = runner.invoke(app, ["init", "--dir", str(tmp_path)])
    assert result.exit_code == 0, result.output
    scenario = tmp_path / "scenarios" / "starter_scenario.yaml"
    workflow = tmp_path / ".github" / "workflows" / "blackvariant.yml"
    assert scenario.is_file()
    assert workflow.is_file()
    assert "schema_version: 1" in scenario.read_text(encoding="utf-8")
    assert "lakshysingh156/BlackVariant" in workflow.read_text(encoding="utf-8")

    # Refuses overwrite without --force
    second = runner.invoke(app, ["init", "--dir", str(tmp_path)])
    assert second.exit_code != 0

    # Overwrites with --force
    third = runner.invoke(app, ["init", "--dir", str(tmp_path), "--force"])
    assert third.exit_code == 0


def test_doctor_outputs_json_diagnostics() -> None:
    result = runner.invoke(app, ["doctor", "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    names = {item["check"] for item in payload["checks"]}
    assert "python" in names
    assert "BV_DATABASE_URL" in names
    assert "BV_API_KEY" in names
