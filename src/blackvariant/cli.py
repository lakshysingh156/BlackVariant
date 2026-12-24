"""``bv`` command line: project and API-key bootstrap, and local scenario replay.

Project/key commands connect directly to Postgres via BV_DATABASE_URL.
``bv replay`` runs entirely in the local process and never executes agent code
on the server.
"""

import asyncio
import json
import os
import re
import sys
import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import NoReturn, cast

import httpx
import typer
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant import demo as demo_seed
from blackvariant.benchmark import DEFAULT_BENCHMARK_REPEATS, BenchmarkError, run_benchmark
from blackvariant.compare import ScenarioComparisonResult, compare_scenario
from blackvariant.db import repositories, security_repositories
from blackvariant.db.models import ApiKey, Project, User
from blackvariant.db.repositories import RunPolicyError, SlugTakenError
from blackvariant.db.security_repositories import (
    LastOwnerError,
    MemberAlreadyExistsError,
    MemberNotFoundError,
    UserEmailTakenError,
)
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
from blackvariant.reporting import (
    GitHubCommentError,
    PostedComment,
    ReportContext,
    ScenarioReport,
    SuiteReport,
    build_run_payload,
    describe_counts,
    normalize_http_url,
    render_csv,
    render_junit,
    render_markdown,
    upsert_pr_comment,
    validate_github_api_url,
    validate_pr_comment_target,
)
from blackvariant.scenarios import ScenarioParseError, parse_scenario_yaml
from blackvariant.schemas.run import (
    DEFAULT_REPEATS,
    MAX_RUN_REPEATS,
    MAX_RUN_SCENARIOS,
    RunCreate,
    RunParseError,
)
from blackvariant.schemas.scenario import ScenarioDocument
from blackvariant.schemas.trace import TraceParseError
from blackvariant.sdk import UploadError, upload_run

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Blackvariant CLI.")
projects_app = typer.Typer(no_args_is_help=True, help="Manage projects.")
keys_app = typer.Typer(no_args_is_help=True, help="Manage API keys.")
users_app = typer.Typer(no_args_is_help=True, help="Manage console users.")
members_app = typer.Typer(no_args_is_help=True, help="Manage project memberships.")
retention_app = typer.Typer(no_args_is_help=True, help="Run data retention cleanup.")
demo_app = typer.Typer(no_args_is_help=True, help="Seed and manage the synthetic demo.")
app.add_typer(projects_app, name="projects")
app.add_typer(keys_app, name="keys")
app.add_typer(users_app, name="users")
app.add_typer(members_app, name="members")
app.add_typer(retention_app, name="retention")
app.add_typer(demo_app, name="demo")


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


def _print_user(user: User) -> None:
    typer.echo(f"{user.id}  {user.email}  {user.name}  created {_format_time(user.created_at)}")


def _read_password(*, confirm: bool, password_stdin: bool) -> str:
    if password_stdin:
        line = sys.stdin.readline()
        if line == "":
            _fail("no password was supplied on stdin.", code=2)
        password = line.rstrip("\r\n")
    else:
        password = typer.prompt("Password", hide_input=True, confirmation_prompt=confirm)
    if not password:
        _fail("password must not be empty.", code=2)
    return password


def _parse_role(value: str) -> str:
    if value not in security_repositories.ROLES:
        _fail(
            f"role must be one of: {', '.join(security_repositories.ROLES)}",
            code=2,
        )
    return value


def _env_days(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        _fail(f"{name} must be an integer.", code=2)
    if not 1 <= value <= 3650:
        _fail(f"{name} must be between 1 and 3650.", code=2)
    return value


@users_app.command("create")
def users_create(
    email: str = typer.Option(..., "--email", help="Login email."),
    name: str = typer.Option(..., "--name", help="Display name."),
    password_stdin: bool = typer.Option(
        False,
        "--password-stdin",
        help="Read the password from the first line of stdin instead of prompting.",
    ),
) -> None:
    """Create a console user. The password is never accepted in argv."""
    normalized = security_repositories.normalize_email(email)
    if len(normalized) < 3:
        _fail("email must be at least 3 characters.", code=2)
    if not name.strip():
        _fail("name must not be empty.", code=2)
    password = _read_password(confirm=not password_stdin, password_stdin=password_stdin)

    async def run(session: AsyncSession) -> User:
        return await security_repositories.create_user(
            session, email=normalized, name=name, password=password
        )

    try:
        user = asyncio.run(_run_with_session(run))
    except UserEmailTakenError as exc:
        _fail(str(exc))
    except ValueError as exc:
        _fail(str(exc), code=2)
    _print_user(user)


@users_app.command("list")
def users_list() -> None:
    """List console users (metadata only; no credentials)."""

    async def run(session: AsyncSession) -> list[User]:
        return await security_repositories.list_users(session)

    for user in asyncio.run(_run_with_session(run)):
        _print_user(user)


@users_app.command("set-password")
def users_set_password(
    email: str = typer.Option(..., "--email", help="Login email."),
    password_stdin: bool = typer.Option(
        False,
        "--password-stdin",
        help="Read the new password from the first line of stdin instead of prompting.",
    ),
) -> None:
    """Set a new password and revoke every active session for the user."""
    normalized = security_repositories.normalize_email(email)

    async def lookup(session: AsyncSession) -> User | None:
        return await security_repositories.get_user_by_email(session, normalized)

    user = asyncio.run(_run_with_session(lookup))
    if user is None:
        _fail(f"no user with email {normalized}")
    password = _read_password(confirm=not password_stdin, password_stdin=password_stdin)

    async def update(session: AsyncSession) -> tuple[User | None, int]:
        updated = await security_repositories.set_user_password(
            session, user_id=user.id, password=password
        )
        revoked = await security_repositories.revoke_user_sessions(session, user_id=user.id)
        return updated, revoked

    try:
        updated, revoked = asyncio.run(_run_with_session(update))
    except ValueError as exc:
        _fail(str(exc), code=2)
    if updated is None:
        _fail(f"no user with email {normalized}")
    typer.echo(f"password updated for {updated.id} ({updated.email}); revoked {revoked} session(s)")


@members_app.command("add")
def members_add(
    project_id: str = typer.Argument(..., help="Project UUID."),
    email: str = typer.Option(..., "--email", help="Email of an existing user."),
    role: str = typer.Option("member", "--role", help="owner, member or viewer."),
) -> None:
    """Add an existing user to a project."""
    parsed_project = _parse_uuid(project_id, "project id")
    resolved_role = _parse_role(role)
    normalized = security_repositories.normalize_email(email)

    async def run(session: AsyncSession) -> User:
        project = await repositories.get_project(session, parsed_project)
        if project is None:
            raise LookupError(f"project {parsed_project} does not exist")
        user = await security_repositories.get_user_by_email(session, normalized)
        if user is None:
            raise LookupError(f"no user with email {normalized}; create the account first")
        await security_repositories.add_project_member(
            session, project_id=parsed_project, user_id=user.id, role=resolved_role
        )
        return user

    try:
        user = asyncio.run(_run_with_session(run))
    except (LookupError, MemberAlreadyExistsError) as exc:
        _fail(str(exc))
    typer.echo(f"added {user.email} to project {parsed_project} as {resolved_role}")


@members_app.command("list")
def members_list(project_id: str = typer.Argument(..., help="Project UUID.")) -> None:
    """List a project's members."""
    parsed_project = _parse_uuid(project_id, "project id")

    async def run(
        session: AsyncSession,
    ) -> list[security_repositories.MemberRecord]:
        project = await repositories.get_project(session, parsed_project)
        if project is None:
            raise LookupError(f"project {parsed_project} does not exist")
        return await security_repositories.list_project_members(session, project_id=parsed_project)

    try:
        members = asyncio.run(_run_with_session(run))
    except LookupError as exc:
        _fail(str(exc))
    for member in members:
        typer.echo(f"{member.user_id}  {member.role:<6}  {member.email}  {member.name}")


@members_app.command("set-role")
def members_set_role(
    project_id: str = typer.Argument(..., help="Project UUID."),
    email: str = typer.Option(..., "--email", help="Member login email."),
    role: str = typer.Option(..., "--role", help="owner, member or viewer."),
) -> None:
    """Change a project member role."""
    parsed_project = _parse_uuid(project_id, "project id")
    resolved_role = _parse_role(role)
    normalized = security_repositories.normalize_email(email)

    async def run(session: AsyncSession) -> User:
        user = await security_repositories.get_user_by_email(session, normalized)
        if user is None:
            raise LookupError(f"no user with email {normalized}")
        await security_repositories.update_member_role(
            session, project_id=parsed_project, user_id=user.id, role=resolved_role
        )
        return user

    try:
        user = asyncio.run(_run_with_session(run))
    except (LookupError, MemberNotFoundError, LastOwnerError) as exc:
        _fail(str(exc))
    typer.echo(f"set {user.email} to {resolved_role} in project {parsed_project}")


@members_app.command("remove")
def members_remove(
    project_id: str = typer.Argument(..., help="Project UUID."),
    email: str = typer.Option(..., "--email", help="Member login email."),
) -> None:
    """Remove a member from a project."""
    parsed_project = _parse_uuid(project_id, "project id")
    normalized = security_repositories.normalize_email(email)

    async def run(session: AsyncSession) -> User | None:
        user = await security_repositories.get_user_by_email(session, normalized)
        if user is None:
            return None
        removed = await security_repositories.remove_project_member(
            session, project_id=parsed_project, user_id=user.id
        )
        return user if removed else None

    try:
        user = asyncio.run(_run_with_session(run))
    except LastOwnerError as exc:
        _fail(str(exc))
    if user is None:
        _fail(f"{normalized} is not a member of project {parsed_project}")
    typer.echo(f"removed {user.email} from project {parsed_project}")


@retention_app.command("purge")
def retention_purge(
    project: str | None = typer.Option(
        None, "--project", help="Limit the purge to one project UUID."
    ),
) -> None:
    """Delete expired traces, runs, idempotency keys, audit events and sessions."""
    parsed_project = _parse_uuid(project, "project id") if project is not None else None
    default_days = _env_days("BV_DEFAULT_RETENTION_DAYS", 30)
    audit_days = _env_days("BV_AUDIT_RETENTION_DAYS", 365)

    async def run(session: AsyncSession) -> security_repositories.PurgeReport:
        if (
            parsed_project is not None
            and await repositories.get_project(session, parsed_project) is None
        ):
            raise LookupError(f"project {parsed_project} does not exist")
        return await security_repositories.purge_expired_data(
            session,
            default_retention_days=default_days,
            audit_retention_days=audit_days,
            project_id=parsed_project,
        )

    try:
        report = asyncio.run(_run_with_session(run))
    except LookupError as exc:
        _fail(str(exc))
    typer.echo(json.dumps(report.as_dict(), indent=2, sort_keys=True))


@demo_app.command("seed")
def demo_seed_command(
    email: str = typer.Option("demo@blackvariant.local", "--email", help="Workspace login email."),
    owner_name: str = typer.Option(
        "Blackvariant Team", "--owner-name", help="Workspace owner name."
    ),
    project_name: str = typer.Option(
        "Blackvariant Workspace", "--project-name", help="Workspace project name."
    ),
    slug: str = typer.Option("demo", "--slug", help="Workspace project slug."),
    role: str = typer.Option(
        "owner", "--role", help="Role for the workspace login: owner, member or viewer."
    ),
    password_stdin: bool = typer.Option(
        False,
        "--password-stdin",
        help="Read a new owner password from stdin if the user must be created.",
    ),
) -> None:
    """Create or top up the workspace project, login and sample data."""
    normalized = security_repositories.normalize_email(email)
    if len(normalized) < 3:
        _fail("email must be at least 3 characters.", code=2)
    if not owner_name.strip():
        _fail("owner name must not be empty.", code=2)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,58}[a-z0-9]", slug):
        _fail("slug must be 3-60 lowercase letters, digits or hyphens.", code=2)
    resolved_role = _parse_role(role)

    async def lookup(session: AsyncSession) -> User | None:
        return await demo_seed.get_demo_user(session, email=normalized)

    existing = asyncio.run(_run_with_session(lookup))
    user_created = False
    if existing is None:
        password = _read_password(confirm=not password_stdin, password_stdin=password_stdin)

        async def create(session: AsyncSession) -> User:
            return await security_repositories.create_user(
                session, email=normalized, name=owner_name, password=password
            )

        try:
            owner = asyncio.run(_run_with_session(create))
            user_created = True
        except UserEmailTakenError:
            raced = asyncio.run(_run_with_session(lookup))
            if raced is None:
                _fail(f"could not create or load user {normalized}")
            owner = raced
        except ValueError as exc:
            _fail(str(exc), code=2)
    else:
        owner = existing

    async def seed(session: AsyncSession) -> demo_seed.DemoSeedReport:
        current = await session.get(User, owner.id)
        if current is None:
            raise LookupError(f"user {owner.id} no longer exists")
        return await demo_seed.seed_demo(
            session,
            slug=slug,
            project_name=project_name,
            owner=current,
            membership_role=resolved_role,
        )

    try:
        report = asyncio.run(_run_with_session(seed))
    except (
        ScenarioParseError,
        RunParseError,
        TraceParseError,
        RunPolicyError,
        SlugTakenError,
        LookupError,
        ValueError,
    ) as exc:
        _fail(str(exc))

    typer.echo(f"project: {report.project_id}  {report.project_slug}")
    typer.echo(f"login:   {report.user_email}  ({report.user_id})  role={resolved_role}")
    typer.echo(
        f"created: project={int(report.project_created)} "
        f"membership={int(report.membership_created)} "
        f"user={int(user_created)} scenarios={report.scenarios_created} "
        f"traces={report.traces_created} runs={report.runs_created}"
    )
    if not report.seeded and not user_created:
        typer.echo("demo already seeded; nothing changed")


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


def _normalize_url(value: str, option: str) -> str:
    try:
        return normalize_http_url(value)
    except ValueError as exc:
        _fail(f"{option} {exc}", code=2)


def _write_report(path: Path, content: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    except OSError as exc:
        _fail(f"cannot write report {path}: {exc}", code=2)


def _uploaded_run_url(base_url: str | None, uploaded: Mapping[str, object] | None) -> str | None:
    if base_url is None or uploaded is None:
        return None
    raw_id = uploaded.get("id")
    if isinstance(raw_id, int) and not isinstance(raw_id, bool):
        raw_id = str(raw_id)
    if not isinstance(raw_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", raw_id):
        return None
    return f"{base_url}/runs/{raw_id}"


def _read_scenario(path: Path) -> ScenarioDocument:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        _fail(f"cannot read scenario file {path}: {exc}", code=2)
    try:
        return parse_scenario_yaml(raw)
    except ScenarioParseError as exc:
        _fail(f"invalid scenario {path} ({exc.kind}): {exc.message}", code=2)


def _load_entrypoints(
    baseline_agent: str,
    baseline_fakes: str | None,
    candidate_agent: str,
    candidate_fakes: str | None,
) -> tuple[ReplayAgent, FakesFactory | None, ReplayAgent, FakesFactory | None]:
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
    return baseline_fn, baseline_factory, candidate_fn, candidate_factory


@dataclass(frozen=True, slots=True)
class _CiScenario:
    path: Path
    scenario_id: uuid.UUID | None = None
    scenario_version: int | None = None


@dataclass(frozen=True, slots=True)
class _PrCommentConfig:
    token: str
    repository: str
    pull_number: int
    comment_author: str
    api_url: str | None


def _parse_ci_scenario(raw: str) -> _CiScenario:
    text = raw.strip()
    if not text:
        _fail("scenario spec cannot be empty.", code=2)
    path_text, separator, target_text = text.rpartition("=")
    if not separator:
        return _CiScenario(path=Path(text))
    path_text = path_text.strip()
    target_text = target_text.strip()
    if not path_text or not target_text:
        _fail(
            f"invalid scenario spec {raw!r}; expected PATH or PATH=SCENARIO_ID[@VERSION].",
            code=2,
        )
    id_text, version_separator, version_text = target_text.rpartition("@")
    scenario_version: int | None = None
    if version_separator:
        if not id_text or not version_text.isdigit():
            _fail(
                f"invalid scenario spec {raw!r}; expected PATH or PATH=SCENARIO_ID[@VERSION].",
                code=2,
            )
        scenario_version = int(version_text)
        if scenario_version < 1:
            _fail("scenario version must be at least 1.", code=2)
    else:
        id_text = target_text
    try:
        scenario_id = uuid.UUID(id_text)
    except ValueError:
        _fail(f"scenario id in spec {raw!r} is not a valid UUID.", code=2)
    return _CiScenario(
        path=Path(path_text),
        scenario_id=scenario_id,
        scenario_version=scenario_version,
    )


def _print_comparison(
    comparison: ScenarioComparisonResult,
    uploaded: dict[str, object] | None,
    run_url: str | None = None,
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
        line = f"run: {uploaded.get('id')} ({uploaded.get('verdict', 'unknown')})"
        if run_url is not None:
            line += f" - {run_url}"
        typer.echo(line)


def _print_suite(
    suite: SuiteReport,
    uploaded: dict[str, object] | None,
    comment: PostedComment | None,
) -> None:
    typer.echo(f"{suite.verdict.upper()}  {describe_counts(suite.counts)}")
    for report in suite.scenarios:
        verdict = report.comparison.verdict
        typer.echo(f"{verdict.verdict.upper()}  {report.comparison.scenario_name}")
        typer.echo(f"  baseline: {verdict.baseline_passed}/{verdict.baseline_repeats} passes")
        typer.echo(f"  candidate: {verdict.candidate_passed}/{verdict.candidate_repeats} passes")
        typer.echo(f"  flakiness: {verdict.flakiness_score:.2f}")
        if verdict.quarantined:
            typer.echo("  quarantined: true")
        typer.echo(f"  reason: {verdict.reason}")
    if uploaded is not None:
        line = f"run: {uploaded.get('id')} ({uploaded.get('verdict', 'unknown')})"
        if suite.context.run_url is not None:
            line += f" - {suite.context.run_url}"
        typer.echo(line)
    if comment is not None:
        action = "updated" if comment.updated else "posted"
        line = f"pr comment: {action} #{comment.comment_id}"
        if comment.url is not None:
            line += f" - {comment.url}"
        typer.echo(line)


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
    markdown_report: Path | None = typer.Option(
        None,
        "--markdown",
        help="Write a Markdown report to this path.",
    ),
    junit_report: Path | None = typer.Option(
        None,
        "--junit",
        help="Write a JUnit XML report to this path.",
    ),
    csv_report: Path | None = typer.Option(
        None,
        "--csv",
        help="Write a CSV report to this path.",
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
    web_url: str | None = typer.Option(
        None,
        "--web-url",
        envvar="BV_WEB_URL",
        help="Console base URL for run permalinks (defaults to --api-url when uploading).",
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
    normalized_web = _normalize_url(web_url, "--web-url") if web_url else None
    parsed_scenario_id: uuid.UUID | None = None
    upload_target: tuple[uuid.UUID, str, str] | None = None
    if scenario_id is not None:
        parsed_scenario_id = _parse_uuid(scenario_id, "scenario id")
        if not api_url or not api_key:
            _fail(
                "--scenario-id requires --api-url and --api-key (or BV_API_URL/BV_API_KEY).",
                code=2,
            )
        upload_target = (parsed_scenario_id, _normalize_url(api_url, "--api-url"), api_key)
    scenario = _read_scenario(scenario_file)
    baseline_fn, baseline_factory, candidate_fn, candidate_factory = _load_entrypoints(
        baseline_agent,
        baseline_fakes,
        candidate_agent,
        candidate_fakes,
    )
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
    upload_error: str | None = None
    run_link: str | None = None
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
            upload_error = f"upload failed (HTTP {exc.status_code}): {exc}"
        except httpx.HTTPError as exc:
            upload_error = f"upload failed: {exc}"
        if uploaded is not None:
            run_link = _uploaded_run_url(normalized_web or target_url, uploaded)

    suite = SuiteReport(
        scenarios=(
            ScenarioReport(
                comparison=comparison,
                scenario_id=parsed_scenario_id,
                scenario_version=scenario_version,
            ),
        ),
        context=ReportContext(
            candidate_name=candidate_name,
            run_name=run_name or scenario.name,
            run_url=run_link,
            upload_error=upload_error,
            uploaded=uploaded is not None,
        ),
    )
    if markdown_report is not None:
        _write_report(markdown_report, render_markdown(suite))
    if junit_report is not None:
        _write_report(junit_report, render_junit(suite))
    if csv_report is not None:
        _write_report(csv_report, render_csv(suite))
    if json_output:
        data = comparison.to_dict()
        if uploaded is not None:
            data["uploaded_run"] = uploaded
        if run_link is not None:
            data["run_url"] = run_link
        typer.echo(json.dumps(data, indent=2, sort_keys=True))
    else:
        _print_comparison(comparison, uploaded, run_link)
    if upload_error is not None:
        _fail(upload_error, code=1)
    if comparison.verdict.blocks_release:
        raise typer.Exit(1)


@app.command("ci")
def ci_command(
    scenario_specs: list[str] = typer.Argument(
        ...,
        help="Scenario specs: PATH for local runs or PATH=SCENARIO_UUID[@VERSION] to upload.",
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
        help="Repeats per variant for every scenario.",
    ),
    markdown_report: Path | None = typer.Option(
        None,
        "--markdown",
        help="Write a Markdown report to this path.",
    ),
    junit_report: Path | None = typer.Option(
        None,
        "--junit",
        help="Write a JUnit XML report to this path.",
    ),
    csv_report: Path | None = typer.Option(
        None,
        "--csv",
        help="Write a CSV report to this path.",
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Print the complete suite report as JSON instead of a summary.",
    ),
    api_url: str | None = typer.Option(
        None,
        "--api-url",
        envvar="BV_API_URL",
        help="API base URL for uploading the combined run (when scenario ids are present).",
    ),
    api_key: str | None = typer.Option(
        None,
        "--api-key",
        envvar="BV_API_KEY",
        help="Project API key for uploading the combined run (when scenario ids are present).",
    ),
    web_url: str | None = typer.Option(
        None,
        "--web-url",
        envvar="BV_WEB_URL",
        help="Console base URL for run permalinks (defaults to --api-url when uploading).",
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
        help="Run name (defaults to 'Blackvariant CI').",
    ),
    post_pr_comment: bool = typer.Option(
        False,
        "--post-pr-comment",
        help="Create or update a GitHub pull-request comment with the Markdown report.",
    ),
    github_token: str | None = typer.Option(
        None,
        "--github-token",
        envvar="GITHUB_TOKEN",
        help="GitHub token for the PR comment. Prefer the GITHUB_TOKEN environment variable.",
    ),
    github_repository: str | None = typer.Option(
        None,
        "--github-repository",
        envvar="GITHUB_REPOSITORY",
        help="GitHub repository 'owner/name' for the PR comment.",
    ),
    pr_number: int | None = typer.Option(
        None,
        "--pr-number",
        envvar="BV_PR_NUMBER",
        help="Pull request number for the PR comment.",
    ),
    github_api_url: str | None = typer.Option(
        None,
        "--github-api-url",
        envvar="GITHUB_API_URL",
        help="GitHub REST API base URL (defaults to GITHUB_API_URL or api.github.com).",
    ),
    github_comment_author: str = typer.Option(
        "github-actions[bot]",
        "--github-comment-author",
        envvar="BV_GITHUB_COMMENT_AUTHOR",
        help="GitHub login whose marked comment may be updated.",
    ),
) -> None:
    """Replay many scenarios, upload one combined run and write CI reports."""
    if not scenario_specs:
        _fail("at least one scenario spec is required.", code=2)
    if len(scenario_specs) > MAX_RUN_SCENARIOS:
        _fail(f"at most {MAX_RUN_SCENARIOS} scenarios are allowed per run.", code=2)
    parsed_specs = [_parse_ci_scenario(raw) for raw in scenario_specs]
    scenario_ids = [spec.scenario_id for spec in parsed_specs if spec.scenario_id is not None]
    if scenario_ids and len(scenario_ids) != len(parsed_specs):
        _fail("either every scenario spec or none must include a scenario id.", code=2)
    seen_ids: set[uuid.UUID] = set()
    for scenario_id in scenario_ids:
        if scenario_id in seen_ids:
            _fail(f"duplicate scenario id in specs: {scenario_id}", code=2)
        seen_ids.add(scenario_id)
    upload_mode = bool(scenario_ids)
    api_base: str | None = None
    upload_key: str | None = None
    if upload_mode:
        if not api_url or not api_key:
            _fail(
                "uploading scenarios requires --api-url and --api-key (or BV_API_URL/BV_API_KEY).",
                code=2,
            )
        api_base = _normalize_url(api_url, "--api-url")
        upload_key = api_key
    web_base = _normalize_url(web_url, "--web-url") if web_url else None
    if pr_number is not None and pr_number < 1:
        _fail("--pr-number must be at least 1.", code=2)
    pr_config: _PrCommentConfig | None = None
    if post_pr_comment:
        if not github_token or not github_token.strip():
            _fail("--post-pr-comment requires --github-token or GITHUB_TOKEN.", code=2)
        if not github_repository:
            _fail(
                "--post-pr-comment requires --github-repository or GITHUB_REPOSITORY.",
                code=2,
            )
        if pr_number is None:
            _fail("--post-pr-comment requires --pr-number or BV_PR_NUMBER.", code=2)
        try:
            cleaned_token, cleaned_repository, cleaned_author = validate_pr_comment_target(
                token=github_token,
                repository=github_repository,
                pull_number=pr_number,
                comment_author=github_comment_author,
            )
        except ValueError as exc:
            _fail(str(exc), code=2)
        try:
            github_api = validate_github_api_url(github_api_url) if github_api_url else None
        except ValueError as exc:
            _fail(f"--github-api-url {exc}", code=2)
        pr_config = _PrCommentConfig(
            token=cleaned_token,
            repository=cleaned_repository,
            pull_number=pr_number,
            comment_author=cleaned_author,
            api_url=github_api,
        )

    loaded: list[tuple[_CiScenario, ScenarioDocument]] = []
    for spec in parsed_specs:
        loaded.append((spec, _read_scenario(spec.path)))
    baseline_fn, baseline_factory, candidate_fn, candidate_factory = _load_entrypoints(
        baseline_agent,
        baseline_fakes,
        candidate_agent,
        candidate_fakes,
    )
    reports: list[ScenarioReport] = []
    for spec, scenario in loaded:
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
            _fail(f"{spec.path}: {exc}", code=2)
        except ValueError as exc:
            _fail(f"{spec.path}: {exc}", code=2)
        reports.append(
            ScenarioReport(
                comparison=comparison,
                scenario_id=spec.scenario_id,
                scenario_version=spec.scenario_version,
            )
        )

    resolved_run_name = run_name or "Blackvariant CI"
    base_suite = SuiteReport(
        scenarios=tuple(reports),
        context=ReportContext(candidate_name=candidate_name, run_name=resolved_run_name),
    )
    uploaded: dict[str, object] | None = None
    upload_error: str | None = None
    run_link: str | None = None
    if upload_mode and api_base is not None and upload_key is not None:
        try:
            payload = build_run_payload(
                base_suite,
                name=resolved_run_name,
                candidate_description=candidate_description,
            )
            validated = RunCreate.model_validate(payload)
        except ValidationError as exc:
            first = exc.errors()[0]
            _fail(f"run payload failed validation: {first.get('msg', 'invalid')}", code=2)
        except ValueError as exc:
            _fail(str(exc), code=2)
        wire = validated.model_dump(mode="json", exclude_none=True)
        try:
            uploaded = upload_run(
                api_base,
                upload_key,
                wire,
                idempotency_key=str(uuid7()),
            )
        except UploadError as exc:
            upload_error = f"upload failed (HTTP {exc.status_code}): {exc}"
        except httpx.HTTPError as exc:
            upload_error = f"upload failed: {exc}"
        if uploaded is not None:
            run_link = _uploaded_run_url(web_base or api_base, uploaded)

    suite = SuiteReport(
        scenarios=tuple(reports),
        context=ReportContext(
            candidate_name=candidate_name,
            run_name=resolved_run_name,
            run_url=run_link,
            upload_error=upload_error,
            uploaded=uploaded is not None,
        ),
    )
    markdown_text = render_markdown(suite)
    if markdown_report is not None:
        _write_report(markdown_report, markdown_text)
    if junit_report is not None:
        _write_report(junit_report, render_junit(suite))
    if csv_report is not None:
        _write_report(csv_report, render_csv(suite))

    comment_result: PostedComment | None = None
    comment_error: str | None = None
    if pr_config is not None:
        try:
            comment_result = upsert_pr_comment(
                token=pr_config.token,
                repository=pr_config.repository,
                pull_number=pr_config.pull_number,
                body=markdown_text,
                api_url=pr_config.api_url,
                comment_author=pr_config.comment_author,
            )
        except (GitHubCommentError, httpx.HTTPError, ValueError) as exc:
            comment_error = str(exc)

    if json_output:
        data = suite.to_dict()
        if uploaded is not None:
            data["uploaded_run"] = uploaded
        if pr_config is not None:
            if comment_result is not None:
                data["pr_comment"] = {
                    "status": "updated" if comment_result.updated else "posted",
                    "id": comment_result.comment_id,
                    "url": comment_result.url,
                }
            else:
                data["pr_comment"] = {"status": "failed", "error": comment_error}
        typer.echo(json.dumps(data, indent=2, sort_keys=True))
    else:
        _print_suite(suite, uploaded, comment_result)
    if comment_error is not None:
        typer.echo(f"warning: PR comment failed: {comment_error}", err=True)
    if upload_error is not None:
        _fail(upload_error, code=1)
    if suite.blocks_release:
        raise typer.Exit(1)


@app.command("benchmark")
def benchmark_command(
    repeats: int = typer.Option(
        DEFAULT_BENCHMARK_REPEATS,
        "--repeats",
        min=1,
        max=MAX_RUN_REPEATS,
        help="Baseline and candidate repeats per benchmark scenario.",
    ),
    limit: int | None = typer.Option(
        None,
        "--limit",
        min=1,
        help="Run only the first N cases (smoke check); omit to run the full benchmark.",
    ),
    output: Path | None = typer.Option(
        None,
        "--output",
        help="Write the full JSON report to this path.",
    ),
) -> None:
    """Run the planted-regression benchmark and print the JSON metrics report."""
    try:
        report = run_benchmark(repeats=repeats, limit=limit)
    except (BenchmarkError, ValueError) as exc:
        _fail(str(exc))
    text = json.dumps(report, indent=2)
    if output is not None:
        _write_report(output, text + "\n")
    typer.echo(text)


_STARTER_SCENARIO_YAML = """\
schema_version: 1
name: starter-agent-scenario
description: Starter scenario scaffolded by `bv init`.
tags:
  - starter
  - regression
input:
  user_turns:
    - "Hello, can you check order ORD-1001?"
initial_state:
  orders:
    ORD-1001:
      status: paid
      total_cents: 4999
tools:
  get_order:
    kind: read
  refund_order:
    kind: write
checks:
  - type: tool_called
    tool: get_order
  - type: tool_not_called
    tool: refund_order
  - type: max_steps
    limit: 6
"""

_STARTER_WORKFLOW_YAML = """\
name: Blackvariant Regression Gate
on:
  pull_request:
    branches: [main]

jobs:
  agent-regression:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: lakshysingh156/BlackVariant@main
        with:
          scenarios: scenarios/
          baseline-agent: your_pkg.agent:baseline_entrypoint
          candidate-agent: your_pkg.agent:candidate_entrypoint
          baseline-fakes: your_pkg.fakes:make_fake_world
          candidate-fakes: your_pkg.fakes:make_fake_world
          repeats: "5"
"""


@app.command("init")
def init_command(
    directory: Path = typer.Option(
        Path(),
        "--dir",
        "-d",
        help="Target repository directory to scaffold.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Overwrite existing starter files if they already exist.",
    ),
) -> None:
    """Scaffold a starter scenario YAML and GitHub Actions workflow."""
    root = directory.resolve()
    scenario_path = root / "scenarios" / "starter_scenario.yaml"
    workflow_path = root / ".github" / "workflows" / "blackvariant.yml"
    targets = [
        (scenario_path, _STARTER_SCENARIO_YAML),
        (workflow_path, _STARTER_WORKFLOW_YAML),
    ]
    if not force:
        existing = [str(path) for path, _ in targets if path.exists()]
        if existing:
            _fail(f"Refusing to overwrite existing files (pass --force): {', '.join(existing)}")

    for path, content in targets:
        _write_report(path, content)
        typer.echo(f"wrote {path}")


@app.command("doctor")
def doctor_command(
    api_url: str | None = typer.Option(
        None,
        "--api-url",
        envvar="BV_API_URL",
        help="Optional Blackvariant API base URL to probe (/healthz and /readyz).",
    ),
    json_output: bool = typer.Option(False, "--json", help="Print diagnostics as JSON."),
) -> None:
    """Check local Python runtime, configuration, and optional API connectivity."""
    checks: list[dict[str, str]] = [
        {
            "check": "python",
            "status": "ok",
            "detail": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        },
        {
            "check": "BV_DATABASE_URL",
            "status": "ok" if os.environ.get("BV_DATABASE_URL") else "unset",
            "detail": "configured" if os.environ.get("BV_DATABASE_URL") else "not set",
        },
        {
            "check": "BV_API_KEY",
            "status": "ok" if os.environ.get("BV_API_KEY") else "unset",
            "detail": "configured" if os.environ.get("BV_API_KEY") else "not set",
        },
    ]

    if api_url:
        base = normalize_http_url(api_url).rstrip("/")
        for probe in ("/healthz", "/readyz"):
            try:
                resp = httpx.get(f"{base}{probe}", timeout=5.0)
                status = "ok" if resp.status_code == 200 else "fail"
                checks.append(
                    {
                        "check": f"api{probe}",
                        "status": status,
                        "detail": f"HTTP {resp.status_code}",
                    }
                )
            except httpx.HTTPError as exc:
                checks.append(
                    {
                        "check": f"api{probe}",
                        "status": "fail",
                        "detail": str(exc),
                    }
                )

    if json_output:
        typer.echo(json.dumps({"checks": checks}, indent=2))
    else:
        for item in checks:
            typer.echo(f"[{item['status'].upper():5}] {item['check']}: {item['detail']}")

    if any(item["status"] == "fail" for item in checks):
        raise typer.Exit(1)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
