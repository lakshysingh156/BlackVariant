"""Accounts, memberships, sessions, audit events, provider secrets and retention."""

import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select, tuple_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant.db.models import (
    AuditEvent,
    IdempotencyKey,
    OAuthIdentity,
    Project,
    ProjectMember,
    ProviderSecret,
    Run,
    Trace,
    User,
    UserSession,
)
from blackvariant.ids import uuid7
from blackvariant.security.passwords import (
    hash_password,
    password_needs_rehash,
    verify_dummy_password,
    verify_password,
)
from blackvariant.security.sessions import (
    generate_csrf_token,
    generate_session_token,
    hash_session_token,
)

ROLES = ("owner", "member", "viewer")


class UserEmailTakenError(Exception):
    """A user with this email already exists."""


class OAuthIdentityConflictError(Exception):
    """An OAuth identity is already linked to a different account."""


class MemberAlreadyExistsError(Exception):
    """The user is already a member of the project."""


class MemberNotFoundError(Exception):
    """No membership exists for that user in the project."""


class LastOwnerError(Exception):
    """The project must keep at least one owner."""


def normalize_email(email: str) -> str:
    return email.strip().lower()


async def create_user(session: AsyncSession, *, email: str, name: str, password: str) -> User:
    normalized = normalize_email(email)
    user = User(
        id=uuid7(),
        email=normalized,
        name=name.strip(),
        password_hash=hash_password(password),
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise UserEmailTakenError(f"A user with email {normalized!r} already exists.") from exc
    await session.refresh(user)
    return user


async def get_user(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    return await session.get(User, user_id)


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    return await session.scalar(select(User).where(User.email == normalize_email(email)))


async def list_users(session: AsyncSession) -> list[User]:
    rows = await session.scalars(select(User).order_by(User.created_at.asc(), User.id.asc()))
    return list(rows)


async def set_user_password(
    session: AsyncSession, *, user_id: uuid.UUID, password: str
) -> User | None:
    user = await session.get(User, user_id)
    if user is None:
        return None
    user.password_hash = hash_password(password)
    await session.commit()
    await session.refresh(user)
    return user


async def authenticate_user(session: AsyncSession, *, email: str, password: str) -> User | None:
    user = await get_user_by_email(session, email)
    if user is None:
        verify_dummy_password(password)
        return None
    if not verify_password(password, user.password_hash):
        return None
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
        await session.commit()
    return user


async def get_or_link_oauth_user(
    session: AsyncSession, *, provider: str, subject: str, email: str
) -> User | None:
    identity = await session.scalar(
        select(OAuthIdentity).where(
            OAuthIdentity.provider == provider,
            OAuthIdentity.subject == subject,
        )
    )
    if identity is not None:
        return await session.get(User, identity.user_id)

    user = await get_user_by_email(session, email)
    if user is None:
        return None

    linked_provider = await session.scalar(
        select(OAuthIdentity).where(
            OAuthIdentity.user_id == user.id,
            OAuthIdentity.provider == provider,
        )
    )
    if linked_provider is not None:
        if linked_provider.subject != subject:
            raise OAuthIdentityConflictError
        return user

    session.add(
        OAuthIdentity(
            id=uuid7(),
            user_id=user.id,
            provider=provider,
            subject=subject,
        )
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        concurrent_identity = await session.scalar(
            select(OAuthIdentity).where(
                OAuthIdentity.provider == provider,
                OAuthIdentity.subject == subject,
            )
        )
        if concurrent_identity is not None:
            if concurrent_identity.user_id == user.id:
                return await session.get(User, user.id)
            raise OAuthIdentityConflictError from exc
        concurrent_provider = await session.scalar(
            select(OAuthIdentity).where(
                OAuthIdentity.user_id == user.id,
                OAuthIdentity.provider == provider,
            )
        )
        if concurrent_provider is not None:
            raise OAuthIdentityConflictError from exc
        raise
    return user


async def get_or_create_oauth_user(
    session: AsyncSession,
    *,
    provider: str,
    subject: str,
    email: str,
    name: str | None,
) -> tuple[User, bool] | None:
    user = await get_or_link_oauth_user(
        session,
        provider=provider,
        subject=subject,
        email=email,
    )
    if user is not None:
        return user, False

    normalized_email = normalize_email(email)
    safe_name = "".join(char for char in (name or "") if char.isprintable()).strip()[:100]
    if not safe_name:
        safe_name = normalized_email.partition("@")[0][:100] or "Blackvariant user"

    user_id = uuid7()
    project_id = uuid7()
    user = User(
        id=user_id,
        email=normalized_email,
        name=safe_name,
        password_hash=hash_password(secrets.token_urlsafe(48)),
    )
    project = Project(
        id=project_id,
        name=f"{safe_name[:86]}'s workspace",
        slug=f"workspace-{project_id.hex}",
    )
    member = ProjectMember(project_id=project_id, user_id=user_id, role="owner")
    identity = OAuthIdentity(
        id=uuid7(),
        user_id=user_id,
        provider=provider,
        subject=subject,
    )
    session.add_all([user, project])
    await session.flush()
    session.add_all([member, identity])
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        concurrent_identity = await session.scalar(
            select(OAuthIdentity).where(
                OAuthIdentity.provider == provider,
                OAuthIdentity.subject == subject,
            )
        )
        if concurrent_identity is not None:
            existing_user = await session.get(User, concurrent_identity.user_id)
            if existing_user is not None:
                return existing_user, False
        existing_user = await get_user_by_email(session, normalized_email)
        if existing_user is not None:
            linked_user = await get_or_link_oauth_user(
                session,
                provider=provider,
                subject=subject,
                email=normalized_email,
            )
            if linked_user is not None:
                return linked_user, False
        raise
    await session.refresh(user)
    return user, True


async def add_project_member(
    session: AsyncSession, *, project_id: uuid.UUID, user_id: uuid.UUID, role: str
) -> ProjectMember:
    existing = await session.get(ProjectMember, (project_id, user_id))
    if existing is not None:
        raise MemberAlreadyExistsError("The user is already a member of this project.")
    member = ProjectMember(project_id=project_id, user_id=user_id, role=role)
    session.add(member)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise MemberAlreadyExistsError("The user could not be added to this project.") from exc
    await session.refresh(member)
    return member


async def get_membership(
    session: AsyncSession, *, project_id: uuid.UUID, user_id: uuid.UUID
) -> ProjectMember | None:
    return await session.get(ProjectMember, (project_id, user_id))


@dataclass(frozen=True)
class MemberRecord:
    user_id: uuid.UUID
    email: str
    name: str
    role: str
    created_at: datetime


async def list_project_members(
    session: AsyncSession, *, project_id: uuid.UUID
) -> list[MemberRecord]:
    rows = await session.execute(
        select(ProjectMember, User)
        .join(User, User.id == ProjectMember.user_id)
        .where(ProjectMember.project_id == project_id)
        .order_by(ProjectMember.created_at.asc(), ProjectMember.user_id.asc())
    )
    return [
        MemberRecord(
            user_id=user.id,
            email=user.email,
            name=user.name,
            role=member.role,
            created_at=member.created_at,
        )
        for member, user in rows.all()
    ]


async def owns_other_owner(
    session: AsyncSession, *, project_id: uuid.UUID, exclude_user_id: uuid.UUID
) -> bool:
    count = await session.scalar(
        select(func.count())
        .select_from(ProjectMember)
        .where(
            ProjectMember.project_id == project_id,
            ProjectMember.role == "owner",
            ProjectMember.user_id != exclude_user_id,
        )
    )
    return bool(count)


async def update_member_role(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    role: str,
) -> ProjectMember:
    member = await session.get(ProjectMember, (project_id, user_id))
    if member is None:
        raise MemberNotFoundError("No membership exists for that user in this project.")
    if (
        member.role == "owner"
        and role != "owner"
        and not await owns_other_owner(session, project_id=project_id, exclude_user_id=user_id)
    ):
        raise LastOwnerError("A project must keep at least one owner.")
    member.role = role
    await session.commit()
    await session.refresh(member)
    return member


async def remove_project_member(
    session: AsyncSession, *, project_id: uuid.UUID, user_id: uuid.UUID
) -> bool:
    member = await session.get(ProjectMember, (project_id, user_id))
    if member is None:
        return False
    if member.role == "owner" and not await owns_other_owner(
        session, project_id=project_id, exclude_user_id=user_id
    ):
        raise LastOwnerError("A project must keep at least one owner.")
    await session.delete(member)
    await session.commit()
    return True


@dataclass(frozen=True)
class UserProject:
    project: Project
    role: str


async def list_user_projects(session: AsyncSession, *, user_id: uuid.UUID) -> list[UserProject]:
    rows = await session.execute(
        select(ProjectMember, Project)
        .join(Project, Project.id == ProjectMember.project_id)
        .where(ProjectMember.user_id == user_id)
        .order_by(Project.created_at.asc(), Project.id.asc())
    )
    return [UserProject(project=project, role=member.role) for member, project in rows.all()]


async def create_session(
    session: AsyncSession, *, user_id: uuid.UUID, ttl_hours: int
) -> tuple[UserSession, str]:
    now = datetime.now(UTC)
    token = generate_session_token()
    row = UserSession(
        id=uuid7(),
        user_id=user_id,
        token_hash=hash_session_token(token),
        csrf_token=generate_csrf_token(),
        expires_at=now + timedelta(hours=ttl_hours),
        last_seen_at=now,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row, token


async def authenticate_session(
    session: AsyncSession, token: str
) -> tuple[UserSession, User] | None:
    now = datetime.now(UTC)
    row = (
        await session.execute(
            select(UserSession, User)
            .join(User, User.id == UserSession.user_id)
            .where(
                UserSession.token_hash == hash_session_token(token),
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
        )
    ).first()
    if row is None:
        return None
    session_row, user = row
    if session_row.last_seen_at is None or now - session_row.last_seen_at > timedelta(minutes=5):
        session_row.last_seen_at = now
        await session.commit()
    return session_row, user


async def revoke_session(session: AsyncSession, *, session_id: uuid.UUID) -> None:
    row = await session.get(UserSession, session_id)
    if row is None or row.revoked_at is not None:
        return
    row.revoked_at = datetime.now(UTC)
    await session.commit()


async def revoke_user_sessions(session: AsyncSession, *, user_id: uuid.UUID) -> int:
    """Revoke every active session for a user and return how many were revoked."""
    rows = await session.scalars(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
        .returning(UserSession.id)
    )
    revoked = len(list(rows))
    await session.commit()
    return revoked


async def record_audit_event(
    session: AsyncSession,
    *,
    project_id: uuid.UUID | None,
    actor_type: str,
    action: str,
    actor_user_id: uuid.UUID | None = None,
    actor_api_key_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    request_id: str | None = None,
) -> AuditEvent:
    event = AuditEvent(
        id=uuid7(),
        project_id=project_id,
        actor_type=actor_type,
        actor_user_id=actor_user_id,
        actor_api_key_id=actor_api_key_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        meta=dict(metadata) if metadata else {},
        request_id=request_id,
    )
    session.add(event)
    await session.commit()
    await session.refresh(event)
    return event


async def list_audit_events(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    limit: int = 50,
    cursor: tuple[datetime, uuid.UUID] | None = None,
    action: str | None = None,
) -> list[AuditEvent]:
    query = select(AuditEvent).where(AuditEvent.project_id == project_id)
    if action is not None:
        query = query.where(AuditEvent.action == action)
    if cursor is not None:
        query = query.where(tuple_(AuditEvent.created_at, AuditEvent.id) < tuple_(*cursor))
    query = query.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(limit + 1)
    return list(await session.scalars(query))


async def upsert_provider_secret(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    provider: str,
    label: str,
    nonce: str,
    ciphertext: str,
    key_version: int,
    created_by_user_id: uuid.UUID | None,
) -> ProviderSecret:
    existing = await session.scalar(
        select(ProviderSecret).where(
            ProviderSecret.project_id == project_id, ProviderSecret.provider == provider
        )
    )
    if existing is None:
        existing = ProviderSecret(
            id=uuid7(),
            project_id=project_id,
            provider=provider,
            label=label,
            nonce=nonce,
            ciphertext=ciphertext,
            key_version=key_version,
            created_by_user_id=created_by_user_id,
        )
        session.add(existing)
    else:
        existing.label = label
        existing.nonce = nonce
        existing.ciphertext = ciphertext
        existing.key_version = key_version
        existing.created_by_user_id = created_by_user_id
    await session.commit()
    await session.refresh(existing)
    return existing


async def list_provider_secrets(
    session: AsyncSession, *, project_id: uuid.UUID
) -> list[ProviderSecret]:
    rows = await session.scalars(
        select(ProviderSecret)
        .where(ProviderSecret.project_id == project_id)
        .order_by(ProviderSecret.provider.asc())
    )
    return list(rows)


async def delete_provider_secret(
    session: AsyncSession, *, project_id: uuid.UUID, provider: str
) -> bool:
    row = await session.scalar(
        select(ProviderSecret).where(
            ProviderSecret.project_id == project_id, ProviderSecret.provider == provider
        )
    )
    if row is None:
        return False
    await session.delete(row)
    await session.commit()
    return True


async def update_project_controls(
    session: AsyncSession,
    project: Project,
    *,
    changes: dict[str, Any],
) -> Project:
    allowed = {
        "kill_switch",
        "monthly_budget_usd",
        "max_cost_per_run_usd",
        "retention_days",
        "max_concurrent_runs",
    }
    for field, value in changes.items():
        if field not in allowed:
            raise ValueError(f"Unknown project control: {field}")
        setattr(project, field, value)
    await session.commit()
    await session.refresh(project)
    return project


@dataclass(frozen=True)
class PurgeReport:
    projects_scanned: int
    traces_deleted: int
    runs_deleted: int
    idempotency_keys_deleted: int
    audit_events_deleted: int
    sessions_deleted: int

    def as_dict(self) -> dict[str, int]:
        return {
            "projects_scanned": self.projects_scanned,
            "traces_deleted": self.traces_deleted,
            "runs_deleted": self.runs_deleted,
            "idempotency_keys_deleted": self.idempotency_keys_deleted,
            "audit_events_deleted": self.audit_events_deleted,
            "sessions_deleted": self.sessions_deleted,
        }


async def purge_expired_data(
    session: AsyncSession,
    *,
    default_retention_days: int,
    audit_retention_days: int,
    now: datetime | None = None,
    project_id: uuid.UUID | None = None,
) -> PurgeReport:
    """Delete traces, runs, stale idempotency keys, audit events and dead sessions.

    Each project's own ``retention_days`` wins when set; otherwise the deployment
    default applies. Scenario definitions and provider secrets are kept. When
    ``project_id`` is supplied only that project's data is purged and global audit
    and session cleanup is skipped.
    """
    current = now or datetime.now(UTC)
    audit_cutoff = current - timedelta(days=audit_retention_days)
    project_query = select(Project).order_by(Project.id.asc())
    if project_id is not None:
        project_query = project_query.where(Project.id == project_id)
    projects = list(await session.scalars(project_query))
    traces_deleted = runs_deleted = keys_deleted = audits_deleted = sessions_deleted = 0

    for project in projects:
        days = project.retention_days or default_retention_days
        cutoff = current - timedelta(days=days)
        trace_count = await session.scalar(
            select(func.count())
            .select_from(Trace)
            .where(Trace.project_id == project.id, Trace.created_at < cutoff)
        )
        run_count = await session.scalar(
            select(func.count())
            .select_from(Run)
            .where(Run.project_id == project.id, Run.created_at < cutoff)
        )
        key_count = await session.scalar(
            select(func.count())
            .select_from(IdempotencyKey)
            .where(IdempotencyKey.project_id == project.id, IdempotencyKey.created_at < cutoff)
        )
        if trace_count:
            await session.execute(
                delete(Trace).where(Trace.project_id == project.id, Trace.created_at < cutoff)
            )
        if run_count:
            await session.execute(
                delete(Run).where(Run.project_id == project.id, Run.created_at < cutoff)
            )
        if key_count:
            await session.execute(
                delete(IdempotencyKey).where(
                    IdempotencyKey.project_id == project.id,
                    IdempotencyKey.created_at < cutoff,
                )
            )
        traces_deleted += trace_count or 0
        runs_deleted += run_count or 0
        keys_deleted += key_count or 0
        if trace_count or run_count or key_count:
            await session.flush()
            session.add(
                AuditEvent(
                    id=uuid7(),
                    project_id=project.id,
                    actor_type="system",
                    action="retention.purged",
                    target_type="project",
                    target_id=str(project.id),
                    meta={
                        "retention_days": days,
                        "traces_deleted": trace_count or 0,
                        "runs_deleted": run_count or 0,
                        "idempotency_keys_deleted": key_count or 0,
                    },
                )
            )

    if project_id is None:
        deleted_audits = await session.scalars(
            delete(AuditEvent).where(AuditEvent.created_at < audit_cutoff).returning(AuditEvent.id)
        )
        audits_deleted = len(list(deleted_audits))

        deleted_sessions = await session.scalars(
            delete(UserSession)
            .where(or_(UserSession.expires_at < current, UserSession.revoked_at.is_not(None)))
            .returning(UserSession.id)
        )
        sessions_deleted = len(list(deleted_sessions))
    await session.commit()
    return PurgeReport(
        projects_scanned=len(projects),
        traces_deleted=traces_deleted,
        runs_deleted=runs_deleted,
        idempotency_keys_deleted=keys_deleted,
        audit_events_deleted=audits_deleted,
        sessions_deleted=sessions_deleted,
    )
