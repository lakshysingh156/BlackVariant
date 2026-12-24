"""Project-scoped data access. Every repository function that touches tenant data
takes ``project_id`` and filters by it."""

import hashlib
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import RowMapping, and_, func, or_, select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from blackvariant.compare.verdict import Verdict as VerdictKind
from blackvariant.compare.verdict import (
    aggregate_verdict,
    decide_verdict,
)
from blackvariant.db.models import (
    ApiKey,
    Candidate,
    IdempotencyKey,
    Project,
    Run,
    RunItem,
    RunStep,
    Scenario,
    ScenarioVersion,
    Trace,
)
from blackvariant.db.models import Verdict as VerdictRow
from blackvariant.ids import uuid7
from blackvariant.schemas.run import RunCreate, ScenarioComparison
from blackvariant.schemas.scenario import ScenarioDocument
from blackvariant.schemas.trace import TraceCreate
from blackvariant.security.keys import generate_api_key, hash_api_key


class SlugTakenError(Exception):
    """A project with this slug already exists."""


class IdempotencyConflictError(Exception):
    """An idempotency key was reused with a different request payload."""


class RunScenarioReferenceError(Exception):
    """A run references a scenario or version that is not in the project."""


class RunPolicyError(Exception):
    """Project controls reject a new run upload."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    slug = slug[:59].strip("-")
    if len(slug) < 2:
        slug = f"project-{slug}" if slug else "project"
    return slug


async def create_project(session: AsyncSession, *, name: str, slug: str | None = None) -> Project:
    project = Project(name=name, slug=slug or slugify(name))
    session.add(project)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise SlugTakenError(f"Slug {slug or slugify(name)!r} is already in use.") from exc
    await session.refresh(project)
    return project


async def list_projects(session: AsyncSession) -> list[Project]:
    query = select(Project).order_by(Project.created_at.asc(), Project.id.asc())
    return list(await session.scalars(query))


async def get_project(session: AsyncSession, project_id: uuid.UUID) -> Project | None:
    return await session.get(Project, project_id)


async def get_project_by_slug(session: AsyncSession, slug: str) -> Project | None:
    return await session.scalar(select(Project).where(Project.slug == slug))


async def create_api_key(
    session: AsyncSession, *, project_id: uuid.UUID, name: str
) -> tuple[ApiKey, str]:
    """Create a key for the project. The plaintext is returned once and never stored."""
    if await session.get(Project, project_id) is None:
        raise LookupError(f"Project {project_id} does not exist.")
    generated = generate_api_key()
    key = ApiKey(
        project_id=project_id,
        name=name,
        key_prefix=generated.prefix,
        key_hash=generated.key_hash,
    )
    session.add(key)
    await session.commit()
    await session.refresh(key)
    return key, generated.plaintext


async def list_api_keys(session: AsyncSession, *, project_id: uuid.UUID) -> list[ApiKey]:
    rows = await session.scalars(
        select(ApiKey)
        .where(ApiKey.project_id == project_id)
        .order_by(ApiKey.created_at.asc(), ApiKey.id.asc())
    )
    return list(rows)


async def revoke_api_key(
    session: AsyncSession, *, project_id: uuid.UUID, key_id: uuid.UUID
) -> ApiKey | None:
    key = await session.scalar(
        select(ApiKey).where(ApiKey.project_id == project_id, ApiKey.id == key_id)
    )
    if key is None:
        return None
    if key.revoked_at is None:
        key.revoked_at = datetime.now(UTC)
        await session.commit()
        await session.refresh(key)
    return key


async def authenticate_api_key(session: AsyncSession, plaintext: str) -> ApiKey | None:
    """Resolve a presented API key; revoked or unknown keys return None."""
    key_hash = hash_api_key(plaintext)
    key = await session.scalar(select(ApiKey).where(ApiKey.key_hash == key_hash))
    if key is None or key.revoked_at is not None:
        return None
    key.last_used_at = datetime.now(UTC)
    await session.commit()
    return key


def _trace_columns(trace: TraceCreate) -> dict[str, Any]:
    payload = trace.model_dump(mode="json", exclude_none=True)
    provider: str | None = None
    model: str | None = None
    for step in trace.steps:
        if step.type == "model_call":
            provider = step.provider
            model = step.model
            break
    return {
        "schema_version": trace.schema_version,
        "name": trace.name,
        "agent_name": trace.agent.name,
        "agent_version": trace.agent.version,
        "model_provider": provider,
        "model_name": model,
        "status": trace.status,
        "step_count": len(trace.steps),
        "size_bytes": len(trace.model_dump_json().encode("utf-8")),
        "payload": payload,
        "final_answer": trace.final_answer,
        "started_at": trace.started_at,
        "ended_at": trace.ended_at,
    }


async def create_trace(
    session: AsyncSession, *, project_id: uuid.UUID, trace: TraceCreate
) -> Trace:
    row = Trace(project_id=project_id, **_trace_columns(trace))
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


@dataclass(frozen=True)
class StoredTrace:
    trace: Trace
    created: bool


async def store_trace_idempotent(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    idempotency_key: str,
    raw_body: bytes,
    trace: TraceCreate,
) -> StoredTrace:
    """Create a trace exactly once per (project, idempotency_key).

    Same key + same payload replays the original trace (``created=False``).
    Same key + different payload raises ``IdempotencyConflictError``.
    """
    request_hash = hashlib.sha256(raw_body).hexdigest()
    existing = await session.scalar(
        select(IdempotencyKey).where(
            IdempotencyKey.project_id == project_id, IdempotencyKey.key == idempotency_key
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise IdempotencyConflictError(
                "This Idempotency-Key was already used with a different request body."
            )
        if existing.trace_id is not None:
            original = await session.get(Trace, existing.trace_id)
            if original is not None and original.project_id == project_id:
                return StoredTrace(trace=original, created=False)

    row = Trace(id=uuid7(), project_id=project_id, **_trace_columns(trace))
    record = IdempotencyKey(
        project_id=project_id,
        key=idempotency_key,
        request_hash=request_hash,
        trace_id=row.id,
    )
    session.add(row)
    try:
        # Flush the trace first so the idempotency row's foreign key resolves.
        await session.flush()
        session.add(record)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        # Lost a race with a concurrent upload carrying the same key.
        winner = await session.scalar(
            select(IdempotencyKey).where(
                IdempotencyKey.project_id == project_id, IdempotencyKey.key == idempotency_key
            )
        )
        if winner is not None and winner.request_hash == request_hash and winner.trace_id:
            original = await session.get(Trace, winner.trace_id)
            if original is not None:
                return StoredTrace(trace=original, created=False)
        raise IdempotencyConflictError(
            "This Idempotency-Key was already used with a different request body."
        ) from exc
    await session.refresh(row)
    return StoredTrace(trace=row, created=True)


async def get_trace(
    session: AsyncSession, *, project_id: uuid.UUID, trace_id: uuid.UUID
) -> Trace | None:
    return await session.scalar(
        select(Trace).where(Trace.project_id == project_id, Trace.id == trace_id)
    )


async def list_traces(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    limit: int = 50,
    cursor: tuple[datetime, uuid.UUID] | None = None,
    agent_name: str | None = None,
    status: str | None = None,
    newest_first: bool = True,
) -> list[Trace]:
    """Keyset paginated on ``(created_at, id)``. Returns up to ``limit + 1`` rows."""
    query = select(Trace).where(Trace.project_id == project_id)
    if agent_name is not None:
        query = query.where(Trace.agent_name == agent_name)
    if status is not None:
        query = query.where(Trace.status == status)
    if cursor is not None:
        if newest_first:
            query = query.where(tuple_(Trace.created_at, Trace.id) < tuple_(*cursor))
        else:
            query = query.where(tuple_(Trace.created_at, Trace.id) > tuple_(*cursor))
    if newest_first:
        query = query.order_by(Trace.created_at.desc(), Trace.id.desc())
    else:
        query = query.order_by(Trace.created_at.asc(), Trace.id.asc())
    query = query.limit(limit + 1)
    rows = await session.scalars(query)
    return list(rows)


@dataclass(frozen=True)
class StoredScenario:
    scenario: Scenario
    version: ScenarioVersion


def _scenario_fields(scenario: ScenarioDocument) -> dict[str, Any]:
    return {
        "name": scenario.name,
        "description": scenario.description,
        "tags": list(scenario.tags),
    }


def _version_row(
    *,
    scenario_id: uuid.UUID,
    version: int,
    scenario: ScenarioDocument,
    yaml_text: str,
    source_trace_id: uuid.UUID | None,
) -> ScenarioVersion:
    return ScenarioVersion(
        id=uuid7(),
        scenario_id=scenario_id,
        version=version,
        schema_version=scenario.scenario_version,
        source_trace_id=source_trace_id,
        yaml=yaml_text,
        payload=scenario.model_dump(mode="json"),
    )


async def create_scenario(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    scenario: ScenarioDocument,
    yaml_text: str,
    source_trace_id: uuid.UUID | None = None,
) -> StoredScenario:
    """Insert a scenario and its immutable version 1 in one transaction."""
    scenario_id = uuid7()
    row = Scenario(
        id=scenario_id,
        project_id=project_id,
        latest_version=1,
        **_scenario_fields(scenario),
    )
    version_row = _version_row(
        scenario_id=scenario_id,
        version=1,
        scenario=scenario,
        yaml_text=yaml_text,
        source_trace_id=source_trace_id,
    )
    session.add(row)
    await session.flush()
    session.add(version_row)
    await session.commit()
    await session.refresh(row)
    await session.refresh(version_row)
    return StoredScenario(scenario=row, version=version_row)


async def add_scenario_version(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    scenario_id: uuid.UUID,
    scenario: ScenarioDocument,
    yaml_text: str,
    source_trace_id: uuid.UUID | None = None,
) -> StoredScenario | None:
    """Append a new immutable version; returns None if the scenario is not in the project.

    Existing version rows are never modified. Concurrent writers race on the
    unique ``(scenario_id, version)`` constraint and retry against the new head.
    """
    last_error: IntegrityError | None = None
    for _ in range(3):
        row = await session.scalar(
            select(Scenario).where(Scenario.project_id == project_id, Scenario.id == scenario_id)
        )
        if row is None:
            return None
        next_version = row.latest_version + 1
        version_row = _version_row(
            scenario_id=row.id,
            version=next_version,
            scenario=scenario,
            yaml_text=yaml_text,
            source_trace_id=source_trace_id,
        )
        row.name = scenario.name
        row.description = scenario.description
        row.tags = list(scenario.tags)
        row.latest_version = next_version
        row.updated_at = datetime.now(UTC)
        session.add(version_row)
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            last_error = exc
            continue
        await session.refresh(row)
        await session.refresh(version_row)
        return StoredScenario(scenario=row, version=version_row)
    raise RuntimeError("Could not allocate a new scenario version.") from last_error


async def get_scenario(
    session: AsyncSession, *, project_id: uuid.UUID, scenario_id: uuid.UUID
) -> Scenario | None:
    return await session.scalar(
        select(Scenario).where(Scenario.project_id == project_id, Scenario.id == scenario_id)
    )


async def get_scenario_version(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    scenario_id: uuid.UUID,
    version: int,
) -> ScenarioVersion | None:
    return await session.scalar(
        select(ScenarioVersion)
        .join(Scenario, Scenario.id == ScenarioVersion.scenario_id)
        .where(
            Scenario.project_id == project_id,
            Scenario.id == scenario_id,
            ScenarioVersion.version == version,
        )
    )


async def list_scenario_versions(
    session: AsyncSession, *, project_id: uuid.UUID, scenario_id: uuid.UUID
) -> list[ScenarioVersion]:
    rows = await session.scalars(
        select(ScenarioVersion)
        .join(Scenario, Scenario.id == ScenarioVersion.scenario_id)
        .where(Scenario.project_id == project_id, Scenario.id == scenario_id)
        .order_by(ScenarioVersion.version.asc())
    )
    return list(rows)


async def list_scenarios(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    limit: int = 50,
    cursor: tuple[datetime, uuid.UUID] | None = None,
    tag: str | None = None,
    newest_first: bool = True,
) -> list[Scenario]:
    """Keyset paginated on ``(created_at, id)``. Returns up to ``limit + 1`` rows."""
    query = select(Scenario).where(Scenario.project_id == project_id)
    if tag is not None:
        query = query.where(Scenario.tags.contains([tag]))
    if cursor is not None:
        if newest_first:
            query = query.where(tuple_(Scenario.created_at, Scenario.id) < tuple_(*cursor))
        else:
            query = query.where(tuple_(Scenario.created_at, Scenario.id) > tuple_(*cursor))
    if newest_first:
        query = query.order_by(Scenario.created_at.desc(), Scenario.id.desc())
    else:
        query = query.order_by(Scenario.created_at.asc(), Scenario.id.asc())
    query = query.limit(limit + 1)
    rows = await session.scalars(query)
    return list(rows)


@dataclass(frozen=True)
class StoredRun:
    run: Run
    created: bool


async def _resolve_run_scenarios(
    session: AsyncSession, *, project_id: uuid.UUID, run: RunCreate
) -> list[tuple[ScenarioComparison, Scenario, int]]:
    scenario_ids = {comparison.scenario_id for comparison in run.scenarios}
    scenario_rows = await session.scalars(
        select(Scenario).where(Scenario.project_id == project_id, Scenario.id.in_(scenario_ids))
    )
    scenarios = {row.id: row for row in scenario_rows}
    missing = scenario_ids - scenarios.keys()
    if missing:
        missing_id = sorted(missing, key=str)[0]
        raise RunScenarioReferenceError(f"Scenario {missing_id} does not exist in this project.")

    version_rows = await session.execute(
        select(ScenarioVersion.scenario_id, ScenarioVersion.version).where(
            ScenarioVersion.scenario_id.in_(scenario_ids)
        )
    )
    available_versions = {(row[0], row[1]) for row in version_rows.all()}

    resolved: list[tuple[ScenarioComparison, Scenario, int]] = []
    for comparison in run.scenarios:
        scenario = scenarios[comparison.scenario_id]
        version = (
            comparison.scenario_version
            if comparison.scenario_version is not None
            else scenario.latest_version
        )
        if (scenario.id, version) not in available_versions:
            raise RunScenarioReferenceError(f"Scenario {scenario.id} has no version {version}.")
        resolved.append((comparison, scenario, version))
    return resolved


def _build_run_rows(
    *,
    project_id: uuid.UUID,
    run: RunCreate,
    resolved: list[tuple[ScenarioComparison, Scenario, int]],
) -> tuple[Candidate, Run, list[RunItem], list[RunStep], list[VerdictRow]]:
    candidate = Candidate(
        id=uuid7(),
        project_id=project_id,
        name=run.candidate.name,
        description=run.candidate.description,
        meta=dict(run.candidate.metadata),
    )
    run_row = Run(
        id=uuid7(),
        project_id=project_id,
        candidate_id=candidate.id,
        schema_version=run.schema_version,
        name=run.name,
        verdict="pass",
        scenario_count=len(resolved),
        repeats=len(resolved[0][0].baseline),
        pass_count=0,
        regression_count=0,
        flaky_count=0,
        improved_count=0,
        meta=dict(run.metadata),
    )
    counts = {"pass": 0, "regression": 0, "flaky": 0, "improved": 0}
    labels: list[VerdictKind] = []
    items: list[RunItem] = []
    steps: list[RunStep] = []
    verdict_rows: list[VerdictRow] = []

    for comparison, scenario, version in resolved:
        outcome = decide_verdict(
            [repeat.passed for repeat in comparison.baseline],
            [repeat.passed for repeat in comparison.candidate],
        )
        counts[outcome.verdict] += 1
        labels.append(outcome.verdict)
        verdict_rows.append(
            VerdictRow(
                id=uuid7(),
                run_id=run_row.id,
                scenario_id=scenario.id,
                scenario_name=scenario.name,
                scenario_version=version,
                verdict=outcome.verdict,
                repeats=outcome.baseline_repeats,
                baseline_passed=outcome.baseline_passed,
                candidate_passed=outcome.candidate_passed,
                baseline_pass_rate=outcome.baseline_pass_rate,
                candidate_pass_rate=outcome.candidate_pass_rate,
                flakiness_score=outcome.flakiness_score,
                noise_margin=outcome.noise_margin,
                reason=outcome.reason,
            )
        )
        for variant, repeats in (
            ("baseline", comparison.baseline),
            ("candidate", comparison.candidate),
        ):
            for repeat_index, repeat in enumerate(repeats):
                item_id = uuid7()
                items.append(
                    RunItem(
                        id=item_id,
                        run_id=run_row.id,
                        scenario_id=scenario.id,
                        variant=variant,
                        repeat_index=repeat_index,
                        status=repeat.status,
                        passed=repeat.passed,
                        error=repeat.error,
                        final_answer=repeat.final_answer,
                        step_count=len(repeat.steps),
                        check_count=len(repeat.checks),
                        cost_usd=(
                            Decimal(str(repeat.cost_usd)) if repeat.cost_usd is not None else None
                        ),
                        latency_ms=repeat.latency_ms,
                        checks=[check.model_dump(mode="json") for check in repeat.checks],
                        flags=[flag.model_dump(mode="json") for flag in repeat.flags],
                    )
                )
                for step in repeat.steps:
                    steps.append(
                        RunStep(
                            id=uuid7(),
                            run_item_id=item_id,
                            step_index=step.index,
                            type=step.type,
                            payload=step.model_dump(mode="json", exclude_none=True),
                        )
                    )

    run_row.verdict = aggregate_verdict(labels)
    run_row.pass_count = counts["pass"]
    run_row.regression_count = counts["regression"]
    run_row.flaky_count = counts["flaky"]
    run_row.improved_count = counts["improved"]
    return candidate, run_row, items, steps, verdict_rows


def _run_total_cost(run: RunCreate) -> Decimal:
    total = Decimal("0")
    for comparison in run.scenarios:
        for repeat in (*comparison.baseline, *comparison.candidate):
            if repeat.cost_usd is not None:
                total += Decimal(str(repeat.cost_usd))
    return total


async def _month_to_date_spend(
    session: AsyncSession, *, project_id: uuid.UUID, now: datetime
) -> Decimal:
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    total = await session.scalar(
        select(func.coalesce(func.sum(RunItem.cost_usd), 0))
        .join(Run, Run.id == RunItem.run_id)
        .where(Run.project_id == project_id, RunItem.created_at >= month_start)
    )
    return Decimal(str(total or 0))


async def month_to_date_spend(
    session: AsyncSession, *, project_id: uuid.UUID, now: datetime | None = None
) -> Decimal:
    return await _month_to_date_spend(session, project_id=project_id, now=now or datetime.now(UTC))


async def store_run_idempotent(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    idempotency_key: str,
    raw_body: bytes,
    run: RunCreate,
) -> StoredRun:
    """Create a run exactly once per (project, idempotency_key).

    Same key + same payload replays the stored run (``created=False``).
    Same key + different payload raises ``IdempotencyConflictError``. Every
    scenario and version referenced by the run must belong to the project.
    Project controls (kill switch, per-run and monthly cost budgets) are checked
    under a row lock so concurrent uploads cannot overspend the budget.
    """
    project = await session.scalar(
        select(Project).where(Project.id == project_id).with_for_update()
    )
    if project is None:
        raise LookupError(f"Project {project_id} does not exist.")
    kill_switch = project.kill_switch
    max_cost_per_run_usd = project.max_cost_per_run_usd
    monthly_budget_usd = project.monthly_budget_usd

    request_hash = hashlib.sha256(raw_body).hexdigest()
    existing = await session.scalar(
        select(IdempotencyKey).where(
            IdempotencyKey.project_id == project_id, IdempotencyKey.key == idempotency_key
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash or existing.run_id is None:
            raise IdempotencyConflictError(
                "This Idempotency-Key was already used with a different request."
            )
        original_id = existing.run_id
        original = await session.get(Run, original_id)
        if original is not None and original.project_id == project_id:
            await session.rollback()
            reloaded = await session.get(Run, original_id)
            if reloaded is not None:
                return StoredRun(run=reloaded, created=False)
        raise IdempotencyConflictError(
            "This Idempotency-Key was already used with a different request."
        )

    if kill_switch:
        await session.rollback()
        raise RunPolicyError(
            "kill_switch",
            "The project kill switch is enabled. Run uploads are disabled until an owner "
            "turns it off.",
        )

    run_cost = _run_total_cost(run)
    if max_cost_per_run_usd is not None and run_cost > max_cost_per_run_usd:
        detail = (
            f"Run cost ${run_cost:.4f} exceeds the per-run limit of ${max_cost_per_run_usd:.2f}."
        )
        await session.rollback()
        raise RunPolicyError("per_run_budget", detail)
    if monthly_budget_usd is not None:
        spent = await _month_to_date_spend(session, project_id=project_id, now=datetime.now(UTC))
        if spent + run_cost > monthly_budget_usd:
            detail = (
                f"Run cost ${run_cost:.4f} would exceed the monthly budget of "
                f"${monthly_budget_usd:.2f} (${spent:.4f} already spent this month)."
            )
            await session.rollback()
            raise RunPolicyError("monthly_budget", detail)

    resolved = await _resolve_run_scenarios(session, project_id=project_id, run=run)
    candidate, run_row, items, steps, verdict_rows = _build_run_rows(
        project_id=project_id, run=run, resolved=resolved
    )
    record = IdempotencyKey(
        project_id=project_id,
        key=idempotency_key,
        request_hash=request_hash,
        run_id=run_row.id,
    )
    session.add(candidate)
    try:
        await session.flush()
        session.add(run_row)
        await session.flush()
        session.add_all(items)
        await session.flush()
        session.add_all(steps)
        session.add_all(verdict_rows)
        session.add(record)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        winner = await session.scalar(
            select(IdempotencyKey).where(
                IdempotencyKey.project_id == project_id,
                IdempotencyKey.key == idempotency_key,
            )
        )
        if winner is not None and winner.request_hash == request_hash and winner.run_id:
            original = await session.get(Run, winner.run_id)
            if original is not None and original.project_id == project_id:
                return StoredRun(run=original, created=False)
        raise IdempotencyConflictError(
            "This Idempotency-Key was already used with a different request."
        ) from exc
    await session.refresh(run_row)
    return StoredRun(run=run_row, created=True)


async def get_run(session: AsyncSession, *, project_id: uuid.UUID, run_id: uuid.UUID) -> Run | None:
    return await session.scalar(
        select(Run)
        .options(selectinload(Run.candidate))
        .where(Run.project_id == project_id, Run.id == run_id)
    )


async def list_runs(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    limit: int = 50,
    cursor: tuple[datetime, uuid.UUID] | None = None,
    verdict: str | None = None,
    newest_first: bool = True,
) -> list[Run]:
    """Keyset paginated on ``(created_at, id)``. Returns up to ``limit + 1`` rows."""
    query = select(Run).options(selectinload(Run.candidate)).where(Run.project_id == project_id)
    if verdict is not None:
        query = query.where(Run.verdict == verdict)
    if cursor is not None:
        if newest_first:
            query = query.where(tuple_(Run.created_at, Run.id) < tuple_(*cursor))
        else:
            query = query.where(tuple_(Run.created_at, Run.id) > tuple_(*cursor))
    if newest_first:
        query = query.order_by(Run.created_at.desc(), Run.id.desc())
    else:
        query = query.order_by(Run.created_at.asc(), Run.id.asc())
    query = query.limit(limit + 1)
    rows = await session.scalars(query)
    return list(rows)


async def list_run_verdicts(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    verdict: str | None = None,
) -> list[VerdictRow]:
    query = (
        select(VerdictRow)
        .join(Run, Run.id == VerdictRow.run_id)
        .where(Run.project_id == project_id, VerdictRow.run_id == run_id)
    )
    if verdict is not None:
        query = query.where(VerdictRow.verdict == verdict)
    rows = await session.scalars(query.order_by(VerdictRow.id.asc()))
    return list(rows)


@dataclass(frozen=True)
class RunScenarioEvidence:
    verdict: VerdictRow
    items: list[RunItem]
    steps_by_item: dict[uuid.UUID, list[dict[str, Any]]]


async def get_run_scenario_evidence(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    scenario_id: uuid.UUID,
) -> RunScenarioEvidence | None:
    """Stored verdict, repeat items and step payloads for one scenario in a project run."""
    verdict = await session.scalar(
        select(VerdictRow)
        .join(Run, Run.id == VerdictRow.run_id)
        .where(
            Run.project_id == project_id,
            VerdictRow.run_id == run_id,
            VerdictRow.scenario_id == scenario_id,
        )
    )
    if verdict is None:
        return None
    items = list(
        await session.scalars(
            select(RunItem)
            .join(Run, Run.id == RunItem.run_id)
            .where(
                Run.project_id == project_id,
                RunItem.run_id == run_id,
                RunItem.scenario_id == scenario_id,
            )
            .order_by(RunItem.variant.asc(), RunItem.repeat_index.asc())
        )
    )
    step_rows = list(
        await session.scalars(
            select(RunStep)
            .join(RunItem, RunItem.id == RunStep.run_item_id)
            .join(Run, Run.id == RunItem.run_id)
            .where(
                Run.project_id == project_id,
                RunItem.run_id == run_id,
                RunItem.scenario_id == scenario_id,
            )
            .order_by(
                RunItem.variant.asc(),
                RunItem.repeat_index.asc(),
                RunStep.step_index.asc(),
            )
        )
    )
    steps_by_item: dict[uuid.UUID, list[dict[str, Any]]] = {item.id: [] for item in items}
    for step in step_rows:
        steps_by_item[step.run_item_id].append(step.payload)
    return RunScenarioEvidence(verdict=verdict, items=items, steps_by_item=steps_by_item)


TREND_RECENT_LIMIT = 20


@dataclass(frozen=True)
class TrendPointRow:
    verdict_id: uuid.UUID
    run_id: uuid.UUID
    run_name: str
    candidate_name: str
    scenario_id: uuid.UUID
    scenario_name: str
    scenario_version: int
    verdict: str
    repeats: int
    baseline_passed: int
    candidate_passed: int
    baseline_pass_rate: float
    candidate_pass_rate: float
    flakiness_score: float
    noise_margin: float
    reason: str
    created_at: datetime


@dataclass(frozen=True)
class TrendScenarioBundle:
    scenario: Scenario
    latest_at: datetime
    total: int
    totals: dict[str, int]
    recent: list[TrendPointRow]


def _trend_point_columns() -> tuple[Any, ...]:
    return (
        VerdictRow.id.label("verdict_id"),
        VerdictRow.run_id.label("run_id"),
        Run.name.label("run_name"),
        Candidate.name.label("candidate_name"),
        VerdictRow.scenario_id.label("scenario_id"),
        VerdictRow.scenario_name.label("scenario_name"),
        VerdictRow.scenario_version.label("scenario_version"),
        VerdictRow.verdict.label("verdict"),
        VerdictRow.repeats.label("repeats"),
        VerdictRow.baseline_passed.label("baseline_passed"),
        VerdictRow.candidate_passed.label("candidate_passed"),
        VerdictRow.baseline_pass_rate.label("baseline_pass_rate"),
        VerdictRow.candidate_pass_rate.label("candidate_pass_rate"),
        VerdictRow.flakiness_score.label("flakiness_score"),
        VerdictRow.noise_margin.label("noise_margin"),
        VerdictRow.reason.label("reason"),
        VerdictRow.created_at.label("created_at"),
    )


def _trend_point(mapping: RowMapping) -> TrendPointRow:
    return TrendPointRow(
        verdict_id=mapping["verdict_id"],
        run_id=mapping["run_id"],
        run_name=mapping["run_name"],
        candidate_name=mapping["candidate_name"],
        scenario_id=mapping["scenario_id"],
        scenario_name=mapping["scenario_name"],
        scenario_version=mapping["scenario_version"],
        verdict=mapping["verdict"],
        repeats=mapping["repeats"],
        baseline_passed=mapping["baseline_passed"],
        candidate_passed=mapping["candidate_passed"],
        baseline_pass_rate=mapping["baseline_pass_rate"],
        candidate_pass_rate=mapping["candidate_pass_rate"],
        flakiness_score=mapping["flakiness_score"],
        noise_margin=mapping["noise_margin"],
        reason=mapping["reason"],
        created_at=mapping["created_at"],
    )


async def list_scenario_trend_points(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    scenario_id: uuid.UUID,
    limit: int = 50,
    cursor: tuple[datetime, uuid.UUID] | None = None,
) -> list[TrendPointRow]:
    """Newest-first verdict history for one scenario; returns up to ``limit + 1`` points."""
    query = (
        select(*_trend_point_columns())
        .join(Run, Run.id == VerdictRow.run_id)
        .join(Candidate, Candidate.id == Run.candidate_id)
        .where(Run.project_id == project_id, VerdictRow.scenario_id == scenario_id)
    )
    if cursor is not None:
        query = query.where(tuple_(VerdictRow.created_at, VerdictRow.id) < tuple_(*cursor))
    rows = (
        await session.execute(
            query.order_by(VerdictRow.created_at.desc(), VerdictRow.id.desc()).limit(limit + 1)
        )
    ).all()
    return [_trend_point(row._mapping) for row in rows]


async def count_scenario_verdicts(
    session: AsyncSession, *, project_id: uuid.UUID, scenario_id: uuid.UUID
) -> dict[str, int]:
    totals = {"pass": 0, "regression": 0, "flaky": 0, "improved": 0}
    rows = (
        await session.execute(
            select(VerdictRow.verdict, func.count())
            .join(Run, Run.id == VerdictRow.run_id)
            .where(Run.project_id == project_id, VerdictRow.scenario_id == scenario_id)
            .group_by(VerdictRow.verdict)
        )
    ).all()
    for verdict, count in rows:
        totals[verdict] = int(count)
    return totals


async def list_trend_summaries(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    limit: int = 50,
    cursor: tuple[datetime, uuid.UUID] | None = None,
) -> list[TrendScenarioBundle]:
    """Scenarios with at least one verdict, newest activity first, with recent points.

    Returns up to ``limit + 1`` scenario bundles keyed on ``(latest_at, scenario_id)``.
    """
    groups = (
        select(
            VerdictRow.scenario_id.label("scenario_id"),
            func.max(VerdictRow.created_at).label("latest_at"),
            func.count().label("total"),
        )
        .join(Run, Run.id == VerdictRow.run_id)
        .where(Run.project_id == project_id)
        .group_by(VerdictRow.scenario_id)
        .subquery()
    )
    page_query = select(groups.c.scenario_id, groups.c.latest_at, groups.c.total)
    if cursor is not None:
        cursor_at, cursor_id = cursor
        page_query = page_query.where(
            or_(
                groups.c.latest_at < cursor_at,
                and_(groups.c.latest_at == cursor_at, groups.c.scenario_id < cursor_id),
            )
        )
    page = (
        await session.execute(
            page_query.order_by(groups.c.latest_at.desc(), groups.c.scenario_id.desc()).limit(
                limit + 1
            )
        )
    ).all()
    if not page:
        return []
    scenario_ids = [row.scenario_id for row in page]
    scenarios = {
        row.id: row
        for row in await session.scalars(
            select(Scenario).where(Scenario.project_id == project_id, Scenario.id.in_(scenario_ids))
        )
    }

    totals: dict[uuid.UUID, dict[str, int]] = {
        scenario_id: {"pass": 0, "regression": 0, "flaky": 0, "improved": 0}
        for scenario_id in scenario_ids
    }
    total_rows = (
        await session.execute(
            select(VerdictRow.scenario_id, VerdictRow.verdict, func.count())
            .join(Run, Run.id == VerdictRow.run_id)
            .where(Run.project_id == project_id, VerdictRow.scenario_id.in_(scenario_ids))
            .group_by(VerdictRow.scenario_id, VerdictRow.verdict)
        )
    ).all()
    for scenario_id, verdict, count in total_rows:
        totals[scenario_id][verdict] = int(count)

    ranked = (
        select(
            *_trend_point_columns(),
            func.row_number()
            .over(
                partition_by=VerdictRow.scenario_id,
                order_by=(VerdictRow.created_at.desc(), VerdictRow.id.desc()),
            )
            .label("rank"),
        )
        .join(Run, Run.id == VerdictRow.run_id)
        .join(Candidate, Candidate.id == Run.candidate_id)
        .where(Run.project_id == project_id, VerdictRow.scenario_id.in_(scenario_ids))
        .subquery()
    )
    recent_rows = (
        await session.execute(
            select(ranked)
            .where(ranked.c.rank <= TREND_RECENT_LIMIT)
            .order_by(ranked.c.scenario_id.asc(), ranked.c.rank.asc())
        )
    ).all()
    recent: dict[uuid.UUID, list[TrendPointRow]] = {scenario_id: [] for scenario_id in scenario_ids}
    for row in recent_rows:
        point = _trend_point(row._mapping)
        recent[point.scenario_id].append(point)

    bundles: list[TrendScenarioBundle] = []
    for page_row in page:
        scenario_id = page_row.scenario_id
        scenario = scenarios.get(scenario_id)
        if scenario is None or not recent[scenario_id]:
            raise RuntimeError(f"Trend data for scenario {scenario_id} is inconsistent.")
        bundles.append(
            TrendScenarioBundle(
                scenario=scenario,
                latest_at=page_row.latest_at,
                total=int(page_row.total),
                totals=totals[scenario_id],
                recent=recent[scenario_id],
            )
        )
    return bundles
