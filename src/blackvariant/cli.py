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

import typer
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant.db import repositories
from blackvariant.db.models import ApiKey, Project
from blackvariant.db.repositories import SlugTakenError
from blackvariant.db.session import create_engine, create_session_factory
from blackvariant.replay import (
    FakesFactory,
    ReplayAgent,
    ReplayConfigError,
    ReplayResult,
    load_callable,
    run_scenario,
)
from blackvariant.scenarios import ScenarioParseError, parse_scenario_yaml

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


def main() -> None:
    app()


if __name__ == "__main__":
    main()
