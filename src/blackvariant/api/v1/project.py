"""Project owner controls: settings, spend limits, members, audit, secrets and retention."""

import uuid
from datetime import datetime
from typing import Any, cast

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant.api.audit import record_audit
from blackvariant.api.cursor import (
    INVALID_CURSOR_DETAIL,
    InvalidCursorError,
    decode_cursor,
    encode_cursor,
)
from blackvariant.api.deps import AuthContext, get_session, require_owner
from blackvariant.api.errors import PROBLEM_TYPE_PREFIX, ApiProblem, problem_response
from blackvariant.api.v1.schemas import (
    AuditEventOut,
    AuditListResponse,
    ProjectMemberAddRequest,
    ProjectMemberListResponse,
    ProjectMemberOut,
    ProjectMemberUpdateRequest,
    ProjectOut,
    ProjectSettingsOut,
    ProjectSettingsUpdate,
    ProviderName,
    ProviderSecretListResponse,
    ProviderSecretOut,
    ProviderSecretUpsertRequest,
    RetentionPurgeResponse,
)
from blackvariant.config import Settings
from blackvariant.db import repositories, security_repositories
from blackvariant.db.models import Project, ProviderSecret
from blackvariant.security.secrets import SecretBox, provider_secret_aad

router = APIRouter(prefix="/v1/project", tags=["project"])

_CONTROL_FIELDS = (
    "kill_switch",
    "monthly_budget_usd",
    "max_cost_per_run_usd",
    "retention_days",
    "max_concurrent_runs",
)


def _project_out(project: Project) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        name=project.name,
        slug=project.slug,
        kill_switch=project.kill_switch,
        monthly_budget_usd=(
            float(project.monthly_budget_usd) if project.monthly_budget_usd is not None else None
        ),
        max_cost_per_run_usd=(
            float(project.max_cost_per_run_usd)
            if project.max_cost_per_run_usd is not None
            else None
        ),
        retention_days=project.retention_days,
        max_concurrent_runs=project.max_concurrent_runs,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


def _secret_out(row: ProviderSecret) -> ProviderSecretOut:
    return ProviderSecretOut(
        provider=cast("ProviderName", row.provider),
        label=row.label,
        key_version=row.key_version,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


async def _settings_response(
    session: AsyncSession, project: Project, settings: Settings
) -> ProjectSettingsOut:
    spend = await repositories.month_to_date_spend(session, project_id=project.id)
    return ProjectSettingsOut(
        project=_project_out(project),
        effective_retention_days=project.retention_days or settings.default_retention_days,
        effective_max_concurrent_runs=(project.max_concurrent_runs or settings.max_concurrent_runs),
        month_to_date_spend_usd=float(spend),
    )


async def _owner_project(session: AsyncSession, auth: AuthContext) -> Project:
    project = await repositories.get_project(session, auth.project_id)
    if project is None:
        raise ApiProblem(
            status=404,
            title="Project Not Found",
            detail="The authenticated project no longer exists.",
            type_slug="project-not-found",
        )
    return project


@router.get("/settings", response_model=ProjectSettingsOut, summary="Read project controls")
async def get_project_settings(
    request: Request,
    auth: AuthContext = Depends(require_owner),
    session: AsyncSession = Depends(get_session),
) -> ProjectSettingsOut:
    settings: Settings = request.app.state.settings
    project = await _owner_project(session, auth)
    return await _settings_response(session, project, settings)


@router.patch("/settings", response_model=ProjectSettingsOut, summary="Update project controls")
async def update_project_settings(
    request: Request,
    payload: ProjectSettingsUpdate,
    auth: AuthContext = Depends(require_owner),
    session: AsyncSession = Depends(get_session),
) -> ProjectSettingsOut:
    settings: Settings = request.app.state.settings
    project = await _owner_project(session, auth)
    changes: dict[str, Any] = {
        field: getattr(payload, field)
        for field in _CONTROL_FIELDS
        if field in payload.model_fields_set
    }
    if changes:
        project = await security_repositories.update_project_controls(
            session, project, changes=changes
        )
        await record_audit(
            session,
            request,
            auth,
            "project.settings_updated",
            target_type="project",
            target_id=str(project.id),
            metadata={"changed_fields": sorted(changes)},
        )
    return await _settings_response(session, project, settings)


@router.post(
    "/retention/purge",
    response_model=RetentionPurgeResponse,
    summary="Purge expired data for this project now",
)
async def purge_project_retention(
    request: Request,
    auth: AuthContext = Depends(require_owner),
    session: AsyncSession = Depends(get_session),
) -> RetentionPurgeResponse:
    settings: Settings = request.app.state.settings
    report = await security_repositories.purge_expired_data(
        session,
        default_retention_days=settings.default_retention_days,
        audit_retention_days=settings.audit_retention_days,
        project_id=auth.project_id,
    )
    return RetentionPurgeResponse(**report.as_dict())


@router.get("/members", response_model=ProjectMemberListResponse, summary="List project members")
async def list_members(
    auth: AuthContext = Depends(require_owner),
    session: AsyncSession = Depends(get_session),
) -> ProjectMemberListResponse:
    members = await security_repositories.list_project_members(session, project_id=auth.project_id)
    return ProjectMemberListResponse(
        items=[
            ProjectMemberOut(
                user_id=member.user_id,
                email=member.email,
                name=member.name,
                role=cast("Any", member.role),
                created_at=member.created_at,
            )
            for member in members
        ]
    )


@router.post(
    "/members",
    status_code=201,
    response_model=ProjectMemberOut,
    summary="Add an existing user to the project",
)
async def add_member(
    request: Request,
    payload: ProjectMemberAddRequest,
    auth: AuthContext = Depends(require_owner),
    session: AsyncSession = Depends(get_session),
) -> ProjectMemberOut | JSONResponse:
    user = await security_repositories.get_user_by_email(session, payload.email)
    if user is None:
        return problem_response(
            request,
            status=404,
            title="User Not Found",
            detail="No user with that email exists. Create the account before adding a member.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}user-not-found",
        )
    try:
        await security_repositories.add_project_member(
            session, project_id=auth.project_id, user_id=user.id, role=payload.role
        )
    except security_repositories.MemberAlreadyExistsError as exc:
        raise ApiProblem(
            status=409,
            title="Member Already Exists",
            detail="The user is already a member of this project.",
            type_slug="project-member-exists",
        ) from exc
    await record_audit(
        session,
        request,
        auth,
        "project.member_added",
        target_type="user",
        target_id=str(user.id),
        metadata={"role": payload.role, "email": user.email},
    )
    members = await security_repositories.list_project_members(session, project_id=auth.project_id)
    record = next(member for member in members if member.user_id == user.id)
    return ProjectMemberOut(
        user_id=record.user_id,
        email=record.email,
        name=record.name,
        role=cast("Any", record.role),
        created_at=record.created_at,
    )


@router.patch(
    "/members/{user_id}",
    response_model=ProjectMemberOut,
    summary="Change a project member's role",
)
async def update_member(
    request: Request,
    payload: ProjectMemberUpdateRequest,
    user_id: uuid.UUID,
    auth: AuthContext = Depends(require_owner),
    session: AsyncSession = Depends(get_session),
) -> ProjectMemberOut | JSONResponse:
    current = await security_repositories.get_membership(
        session, project_id=auth.project_id, user_id=user_id
    )
    if current is None:
        return problem_response(
            request,
            status=404,
            title="Project Member Not Found",
            detail="No membership exists for that user in this project.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}project-member-not-found",
        )
    previous_role = current.role
    try:
        await security_repositories.update_member_role(
            session, project_id=auth.project_id, user_id=user_id, role=payload.role
        )
    except security_repositories.LastOwnerError as exc:
        raise ApiProblem(
            status=409,
            title="Last Owner",
            detail="A project must keep at least one owner.",
            type_slug="last-owner",
        ) from exc
    await record_audit(
        session,
        request,
        auth,
        "project.member_role_changed",
        target_type="user",
        target_id=str(user_id),
        metadata={"from": previous_role, "to": payload.role},
    )
    members = await security_repositories.list_project_members(session, project_id=auth.project_id)
    record = next(member for member in members if member.user_id == user_id)
    return ProjectMemberOut(
        user_id=record.user_id,
        email=record.email,
        name=record.name,
        role=cast("Any", record.role),
        created_at=record.created_at,
    )


@router.delete(
    "/members/{user_id}",
    status_code=204,
    response_model=None,
    summary="Remove a member from the project",
)
async def remove_member(
    request: Request,
    user_id: uuid.UUID,
    auth: AuthContext = Depends(require_owner),
    session: AsyncSession = Depends(get_session),
) -> Response | JSONResponse:
    try:
        removed = await security_repositories.remove_project_member(
            session, project_id=auth.project_id, user_id=user_id
        )
    except security_repositories.LastOwnerError as exc:
        raise ApiProblem(
            status=409,
            title="Last Owner",
            detail="A project must keep at least one owner.",
            type_slug="last-owner",
        ) from exc
    if not removed:
        return problem_response(
            request,
            status=404,
            title="Project Member Not Found",
            detail="No membership exists for that user in this project.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}project-member-not-found",
        )
    await record_audit(
        session,
        request,
        auth,
        "project.member_removed",
        target_type="user",
        target_id=str(user_id),
    )
    return Response(status_code=204)


@router.get(
    "/provider-secrets",
    response_model=ProviderSecretListResponse,
    summary="List encrypted provider credential metadata",
)
async def list_provider_secrets(
    auth: AuthContext = Depends(require_owner),
    session: AsyncSession = Depends(get_session),
) -> ProviderSecretListResponse:
    rows = await security_repositories.list_provider_secrets(session, project_id=auth.project_id)
    return ProviderSecretListResponse(items=[_secret_out(row) for row in rows])


@router.put(
    "/provider-secrets/{provider}",
    response_model=ProviderSecretOut,
    summary="Store or rotate an encrypted provider credential",
)
async def put_provider_secret(
    request: Request,
    payload: ProviderSecretUpsertRequest,
    provider: ProviderName = Path(),
    auth: AuthContext = Depends(require_owner),
    session: AsyncSession = Depends(get_session),
) -> ProviderSecretOut | JSONResponse:
    settings: Settings = request.app.state.settings
    key = settings.encryption_key_bytes()
    if key is None:
        raise ApiProblem(
            status=503,
            title="Encryption Not Configured",
            detail="Set BV_ENCRYPTION_KEY before storing provider credentials.",
            type_slug="encryption-not-configured",
        )
    box = SecretBox(key)
    aad = provider_secret_aad(auth.project_id, provider)
    try:
        encrypted = box.encrypt(payload.secret, aad=aad)
    except ValueError as exc:
        raise ApiProblem(
            status=422,
            title="Secret Validation Failed",
            detail="The provider secret must be between 1 and 4096 bytes.",
            type_slug="provider-secret-invalid",
        ) from exc
    row = await security_repositories.upsert_provider_secret(
        session,
        project_id=auth.project_id,
        provider=provider,
        label=payload.label,
        nonce=encrypted.nonce,
        ciphertext=encrypted.ciphertext,
        key_version=1,
        created_by_user_id=auth.user_id,
    )
    await record_audit(
        session,
        request,
        auth,
        "provider_secret.configured",
        target_type="provider_secret",
        target_id=provider,
        metadata={"provider": provider, "label": payload.label, "key_version": 1},
    )
    return _secret_out(row)


@router.delete(
    "/provider-secrets/{provider}",
    status_code=204,
    response_model=None,
    summary="Delete a stored provider credential",
)
async def delete_provider_secret(
    request: Request,
    provider: ProviderName = Path(),
    auth: AuthContext = Depends(require_owner),
    session: AsyncSession = Depends(get_session),
) -> Response | JSONResponse:
    removed = await security_repositories.delete_provider_secret(
        session, project_id=auth.project_id, provider=provider
    )
    if not removed:
        return problem_response(
            request,
            status=404,
            title="Provider Secret Not Found",
            detail="No credential is stored for that provider in this project.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}provider-secret-not-found",
        )
    await record_audit(
        session,
        request,
        auth,
        "provider_secret.deleted",
        target_type="provider_secret",
        target_id=provider,
        metadata={"provider": provider},
    )
    return Response(status_code=204)


@router.get("/audit", response_model=AuditListResponse, summary="List project audit events")
async def list_audit(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=512),
    action: str | None = Query(default=None, min_length=1, max_length=100),
    auth: AuthContext = Depends(require_owner),
    session: AsyncSession = Depends(get_session),
) -> AuditListResponse | JSONResponse:
    decoded: tuple[datetime, uuid.UUID] | None = None
    if cursor is not None:
        try:
            decoded = decode_cursor(cursor)
        except InvalidCursorError:
            return problem_response(
                request,
                status=400,
                title="Invalid Cursor",
                detail=INVALID_CURSOR_DETAIL,
                type_uri=f"{PROBLEM_TYPE_PREFIX}invalid-cursor",
            )
    rows = await security_repositories.list_audit_events(
        session,
        project_id=auth.project_id,
        limit=limit,
        cursor=decoded,
        action=action,
    )
    page = rows[:limit]
    next_cursor = encode_cursor(page[-1].created_at, page[-1].id) if len(rows) > limit else None
    return AuditListResponse(
        items=[
            AuditEventOut(
                id=row.id,
                project_id=row.project_id,
                actor_type=cast("Any", row.actor_type),
                actor_user_id=row.actor_user_id,
                actor_api_key_id=row.actor_api_key_id,
                action=row.action,
                target_type=row.target_type,
                target_id=row.target_id,
                metadata=dict(row.meta),
                request_id=row.request_id,
                created_at=row.created_at,
            )
            for row in page
        ],
        next_cursor=next_cursor,
    )
