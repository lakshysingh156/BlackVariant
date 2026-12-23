"""Project-scoped data access. Every repository function that touches tenant data
takes ``project_id`` and filters by it."""

import hashlib
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant.db.models import ApiKey, IdempotencyKey, Project, Trace
from blackvariant.ids import uuid7
from blackvariant.schemas.trace import TraceCreate
from blackvariant.security.keys import generate_api_key, hash_api_key


class SlugTakenError(Exception):
    """A project with this slug already exists."""


class IdempotencyConflictError(Exception):
    """An idempotency key was reused with a different request payload."""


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
