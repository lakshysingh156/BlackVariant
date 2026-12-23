"""Project-scoped data access. Every repository function that touches tenant data
takes ``project_id`` and filters by it."""

import hashlib
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select, tuple_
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
    """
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
        original = await session.get(Run, existing.run_id)
        if original is not None and original.project_id == project_id:
            return StoredRun(run=original, created=False)
        raise IdempotencyConflictError(
            "This Idempotency-Key was already used with a different request."
        )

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
