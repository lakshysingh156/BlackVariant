"""``bv`` command line: project and API-key bootstrap, and local scenario replay.

Project/key commands connect directly to Postgres via BV_DATABASE_URL.
``bv replay`` runs entirely in the local process and never executes agent code
on the server.
"""

import asyncio
import json
import os
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import NoReturn, cast

import httpx
import typer
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant.compare import ScenarioComparisonResult, compare_scenario
from blackvariant.db import repositories
from blackvariant.db.models import ApiKey, Project
from blackvariant.db.repositories import SlugTakenError
from blackvariant.db.session import create_engine, create_session_factory
from blackvariant.ids import uuid7
from blackvariant.replay import (
    FakesFactory,
    ReplayAgent,
    ReplayConfigError,
    ReplayResult,
    load_callable,
    run_scenario,
)
from blackvariant.scenarios import ScenarioParseError, parse_scenario_yaml
from blackvariant.schemas.run import DEFAULT_REPEATS, MAX_RUN_REPEATS, RunCreate
from blackvariant.sdk import UploadError, upload_run

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Blackvariant CLI.")
projects_app = typer.Typer(no_args_is_help=True, help="Manage projects.")
keys_app = typer.Typer(no_args_is_help=True, help="Manage API keys.")
app.add_typer(projects_app, name="projects")
app.add_typer(keys_app, name="keys")


def _database_url() -> str:
    value = os.environ.get("BV_DATABASE_URL", "")
    if not value:
        _fail("BV_DATABASE_URL is not set.")
    if not value.startswith(("postgresql://", "postgres://")):
        _fail("BV_DATABASE_URL must start with postgresql:// or postgres://.")
    return value


async def _run_with_session[T](fn: Callable[[AsyncSession], Awaitable[T]]) -> T:
    engine = create_engine(_database_url())
    try:
        factory = create_session_factory(engine)
        async with factory() as session:
            return await fn(session)
    finally:
        await engine.dispose()


def _fail(message: str, code: int = 1) -> NoReturn:
    typer.echo(f"error: {message}", err=True)
    raise typer.Exit(code)


def _parse_uuid(value: str, what: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        _fail(f"{what} is not a valid UUID: {value}", code=2)


def _format_time(value: datetime | None) -> str:
    return value.isoformat(timespec="seconds") if value is not None else "-"


def _print_project(project: Project) -> None:
    typer.echo(f"{project.id}  {project.slug}  {project.name}")


def _print_key(key: ApiKey) -> None:
    status = f"revoked {_format_time(key.revoked_at)}" if key.revoked_at else "active"
    typer.echo(
        f"{key.id}  {key.key_prefix}...  {key.name}  "
        f"created {_format_time(key.created_at)}  last_used {_format_time(key.last_used_at)}  "
        f"{status}"
    )


@projects_app.command("create")
def projects_create(
    name: str = typer.Argument(..., help="Project display name."),
    slug: str | None = typer.Option(None, help="URL slug (defaults to a slug of the name)."),
) -> None:
    """Create a project and print its id."""

    async def run(session: AsyncSession) -> Project:
        return await repositories.create_project(session, name=name, slug=slug)

    try:
        project = asyncio.run(_run_with_session(run))
    except SlugTakenError as exc:
        _fail(str(exc))
    _print_project(project)


@projects_app.command("list")
def projects_list() -> None:
    """List projects."""

    async def run(session: AsyncSession) -> list[Project]:
        return await repositories.list_projects(session)

    for project in asyncio.run(_run_with_session(run)):
        _print_project(project)


@keys_app.command("create")
def keys_create(
    project_id: str = typer.Argument(..., help="Project UUID."),
    name: str = typer.Option("default", help="Label for the key."),
) -> None:
    """Create an API key. The plaintext is printed once and never stored."""
    parsed_project = _parse_uuid(project_id, "project id")

    async def run(session: AsyncSession) -> tuple[ApiKey, str]:
        return await repositories.create_api_key(session, project_id=parsed_project, name=name)

    try:
        key, plaintext = asyncio.run(_run_with_session(run))
    except LookupError as exc:
        _fail(str(exc))
    typer.echo("API key created. Copy it now; it will not be shown again.")
    typer.echo(f"id:    {key.id}")
    typer.echo(f"prefix: {key.key_prefix}")
    typer.echo(f"key:   {plaintext}")


@keys_app.command("list")
def keys_list(project_id: str = typer.Argument(..., help="Project UUID.")) -> None:
    """List API keys for a project (metadata only; no secrets)."""
    parsed_project = _parse_uuid(project_id, "project id")

    async def run(session: AsyncSession) -> list[ApiKey]:
        return await repositories.list_api_keys(session, project_id=parsed_project)

    for key in asyncio.run(_run_with_session(run)):
        _print_key(key)


@keys_app.command("revoke")
def keys_revoke(
    key_id: str = typer.Argument(..., help="API key UUID."),
    project: str = typer.Option(..., "--project", help="Project UUID the key belongs to."),
) -> None:
    """Revoke an API key immediately."""
    parsed_key = _parse_uuid(key_id, "key id")
    parsed_project = _parse_uuid(project, "project id")

    async def run(session: AsyncSession) -> ApiKey | None:
        return await repositories.revoke_api_key(
            session, project_id=parsed_project, key_id=parsed_key
        )

    key = asyncio.run(_run_with_session(run))
    if key is None:
        _fail(f"no API key {parsed_key} in project {parsed_project}")
    typer.echo(f"revoked {key.id}")


def _print_replay_result(result: ReplayResult) -> None:
    verdict = "PASS" if result.passed else "FAIL"
    typer.echo(f"{verdict}  {result.scenario_name}")
    typer.echo(f"status: {result.status}")
    if result.error is not None:
        typer.echo(f"error: {result.error}")
    if result.final_answer is not None:
        typer.echo(f"answer: {result.final_answer}")
    typer.echo(f"steps: {len(result.steps)}")
    if result.checks:
        typer.echo("checks:")
        for check in result.checks:
            marker = "PASS" if check.passed else "FAIL"
            typer.echo(f"  [{marker}] #{check.index} {check.type}: {check.detail}")
    else:
        typer.echo("checks: none")
    if result.flags:
        typer.echo(f"flags: {len(result.flags)}")
        for flag in result.flags:
            typer.echo(f"  {flag['tool']} {flag['arguments']} ({flag['policy']})")


@app.command("replay")
def replay_command(
    scenario_file: Path = typer.Argument(
        ...,
        exists=True,
        dir_okay=False,
        readable=True,
        help="Scenario YAML file (see docs/scenario-yaml.md).",
    ),
    agent: str = typer.Option(
        ...,
        help="Replay agent entry point 'package.module:function'.",
    ),
    fakes: str | None = typer.Option(
        None,
        help="Fakes factory entry point 'package.module:function' returning a StatefulFake.",
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Print the complete result as JSON instead of a summary.",
    ),
) -> None:
    """Replay a scenario locally against an agent with simulated tools and evaluate checks."""
    try:
        raw = scenario_file.read_bytes()
    except OSError as exc:
        _fail(f"cannot read scenario file: {exc}", code=2)
    try:
        scenario = parse_scenario_yaml(raw)
    except ScenarioParseError as exc:
        _fail(f"invalid scenario ({exc.kind}): {exc.message}", code=2)
    try:
        agent_fn = cast("ReplayAgent", load_callable(agent))
        fakes_factory = cast("FakesFactory", load_callable(fakes)) if fakes is not None else None
    except ReplayConfigError as exc:
        _fail(str(exc), code=2)
    try:
        result = run_scenario(scenario, agent=agent_fn, fakes_factory=fakes_factory)
    except ReplayConfigError as exc:
        _fail(str(exc), code=2)
    if json_output:
        typer.echo(json.dumps(result.to_dict(), indent=2, sort_keys=True))
    else:
        _print_replay_result(result)
    if not result.passed:
        raise typer.Exit(1)


def _print_comparison(
    comparison: ScenarioComparisonResult, uploaded: dict[str, object] | None
) -> None:
    verdict = comparison.verdict
    typer.echo(f"{verdict.verdict.upper()}  {comparison.scenario_name}")
    typer.echo(f"baseline: {verdict.baseline_passed}/{verdict.baseline_repeats} passes")
    typer.echo(f"candidate: {verdict.candidate_passed}/{verdict.candidate_repeats} passes")
    typer.echo(f"flakiness: {verdict.flakiness_score:.2f}")
    typer.echo(f"noise margin: {verdict.noise_margin:.2f}")
    if verdict.quarantined:
        typer.echo("quarantined: true")
    typer.echo(f"reason: {verdict.reason}")
    if uploaded is not None:
        typer.echo(f"run: {uploaded.get('id')} ({uploaded.get('verdict', 'unknown')})")


@app.command("compare")
def compare_command(
    scenario_file: Path = typer.Argument(
        ...,
        exists=True,
        dir_okay=False,
        readable=True,
        help="Scenario YAML file to replay for both variants.",
    ),
    baseline_agent: str = typer.Option(
        ...,
        help="Baseline agent entry point 'package.module:function'.",
    ),
    candidate_agent: str = typer.Option(
        ...,
        help="Candidate agent entry point 'package.module:function'.",
    ),
    baseline_fakes: str | None = typer.Option(
        None,
        help="Baseline fakes factory entry point returning a StatefulFake.",
    ),
    candidate_fakes: str | None = typer.Option(
        None,
        help="Candidate fakes factory entry point returning a StatefulFake.",
    ),
    repeats: int = typer.Option(
        DEFAULT_REPEATS,
        min=1,
        max=MAX_RUN_REPEATS,
        help="Repeats per variant.",
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Print the complete comparison as JSON instead of a summary.",
    ),
    api_url: str | None = typer.Option(
        None,
        "--api-url",
        envvar="BV_API_URL",
        help="API base URL for uploading the run (requires --scenario-id).",
    ),
    api_key: str | None = typer.Option(
        None,
        "--api-key",
        envvar="BV_API_KEY",
        help="Project API key for uploading the run (requires --scenario-id).",
    ),
    scenario_id: str | None = typer.Option(
        None,
        "--scenario-id",
        help="Upload the result as a run for this server scenario UUID.",
    ),
    scenario_version: int | None = typer.Option(
        None,
        "--scenario-version",
        help="Scenario version recorded with the uploaded run.",
    ),
    candidate_name: str = typer.Option(
        "local candidate",
        "--candidate-name",
        help="Candidate label recorded with the uploaded run.",
    ),
    candidate_description: str | None = typer.Option(
        None,
        "--candidate-description",
        help="Candidate description recorded with the uploaded run.",
    ),
    run_name: str | None = typer.Option(
        None,
        "--run-name",
        help="Run name (defaults to the scenario name).",
    ),
) -> None:
    """Replay baseline and candidate N times, compute a verdict and optionally upload."""
    if repeats < 1 or repeats > MAX_RUN_REPEATS:
        _fail(f"repeats must be between 1 and {MAX_RUN_REPEATS}.", code=2)
    if scenario_version is not None and scenario_id is None:
        _fail("--scenario-version requires --scenario-id.", code=2)
    if scenario_version is not None and scenario_version < 1:
        _fail("scenario version must be at least 1.", code=2)
    upload_target: tuple[uuid.UUID, str, str] | None = None
    if scenario_id is not None:
        parsed_scenario_id = _parse_uuid(scenario_id, "scenario id")
        if not api_url or not api_key:
            _fail(
                "--scenario-id requires --api-url and --api-key (or BV_API_URL/BV_API_KEY).",
                code=2,
            )
        upload_target = (parsed_scenario_id, api_url, api_key)
    try:
        raw = scenario_file.read_bytes()
    except OSError as exc:
        _fail(f"cannot read scenario file: {exc}", code=2)
    try:
        scenario = parse_scenario_yaml(raw)
    except ScenarioParseError as exc:
        _fail(f"invalid scenario ({exc.kind}): {exc.message}", code=2)
    try:
        baseline_fn = cast("ReplayAgent", load_callable(baseline_agent))
        candidate_fn = cast("ReplayAgent", load_callable(candidate_agent))
        baseline_factory = (
            cast("FakesFactory", load_callable(baseline_fakes))
            if baseline_fakes is not None
            else None
        )
        candidate_factory = (
            cast("FakesFactory", load_callable(candidate_fakes))
            if candidate_fakes is not None
            else None
        )
    except ReplayConfigError as exc:
        _fail(str(exc), code=2)
    try:
        comparison = compare_scenario(
            scenario,
            baseline_agent=baseline_fn,
            candidate_agent=candidate_fn,
            baseline_fakes_factory=baseline_factory,
            candidate_fakes_factory=candidate_factory,
            repeats=repeats,
        )
    except ReplayConfigError as exc:
        _fail(str(exc), code=2)
    except ValueError as exc:
        _fail(str(exc), code=2)

    uploaded: dict[str, object] | None = None
    if upload_target is not None:
        target_scenario_id, target_url, target_key = upload_target
        payload = comparison.to_run_payload(
            scenario_id=target_scenario_id,
            name=run_name or scenario.name,
            candidate_name=candidate_name,
            candidate_description=candidate_description,
            scenario_version=scenario_version,
        )
        try:
            validated = RunCreate.model_validate(payload)
        except ValidationError as exc:
            first = exc.errors()[0]
            _fail(f"run payload failed validation: {first.get('msg', 'invalid')}", code=2)
        wire = validated.model_dump(mode="json", exclude_none=True)
        try:
            uploaded = upload_run(
                target_url,
                target_key,
                wire,
                idempotency_key=str(uuid7()),
            )
        except UploadError as exc:
            _fail(f"upload failed (HTTP {exc.status_code}): {exc}", code=1)
        except httpx.HTTPError as exc:
            _fail(f"upload failed: {exc}", code=1)

    if json_output:
        data = comparison.to_dict()
        if uploaded is not None:
            data["uploaded_run"] = uploaded
        typer.echo(json.dumps(data, indent=2, sort_keys=True))
    else:
        _print_comparison(comparison, uploaded)
    if comparison.verdict.blocks_release:
        raise typer.Exit(1)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
