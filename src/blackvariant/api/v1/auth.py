"""Console authentication: cookie sessions, login rate limits and CSRF-protected logout."""

import hashlib
import uuid
from typing import cast

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant.api.deps import (
    authenticate_cookie_session,
    client_ip,
    consume_login_limit,
    get_session,
    require_csrf,
    resolve_public_read_project,
)
from blackvariant.api.errors import ApiProblem
from blackvariant.api.v1.schemas import (
    AuthMeResponse,
    LoginRequest,
    LogoutResponse,
    ProjectAccessOut,
    PublicContextResponse,
    RoleOut,
)
from blackvariant.config import Settings
from blackvariant.db import security_repositories
from blackvariant.db.models import User, UserSession
from blackvariant.security.sessions import SESSION_COOKIE_NAME

router = APIRouter(prefix="/v1/auth", tags=["auth"])


def _email_limit_key(email: str) -> str:
    digest = hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()[:24]
    return f"login:email:{digest}"


def _set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
    )


def _clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
    )


async def _me_payload(
    session: AsyncSession,
    *,
    user: User,
    csrf_token: str,
    active_project_id: uuid.UUID | None,
) -> AuthMeResponse:
    memberships = await security_repositories.list_user_projects(session, user_id=user.id)
    projects = [
        ProjectAccessOut(
            project_id=entry.project.id,
            name=entry.project.name,
            slug=entry.project.slug,
            role=cast("RoleOut", entry.role),
        )
        for entry in memberships
    ]
    role: RoleOut | None = None
    resolved_active: uuid.UUID | None = None
    if active_project_id is not None:
        matching = next(
            (entry for entry in memberships if entry.project.id == active_project_id), None
        )
        if matching is None:
            raise ApiProblem(
                status=403,
                title="Forbidden",
                detail="You do not have access to this project.",
                type_slug="project-access-denied",
            )
        resolved_active = matching.project.id
        role = cast("RoleOut", matching.role)
    elif len(memberships) == 1:
        resolved_active = memberships[0].project.id
        role = cast("RoleOut", memberships[0].role)
    return AuthMeResponse(
        user=user,
        projects=projects,
        active_project_id=resolved_active,
        role=role,
        csrf_token=csrf_token,
    )


async def _require_session(request: Request, session: AsyncSession) -> tuple[UserSession, User]:
    authenticated = await authenticate_cookie_session(request, session)
    if authenticated is None:
        raise ApiProblem(
            status=401,
            title="Unauthorized",
            detail="Invalid or expired session.",
            type_slug="invalid-session",
        )
    return authenticated


def _requested_project(request: Request) -> uuid.UUID | None:
    raw = request.headers.get("x-bv-project-id")
    if raw is None or not raw.strip():
        return None
    try:
        return uuid.UUID(raw.strip())
    except ValueError as exc:
        raise ApiProblem(
            status=400,
            title="Invalid Project Header",
            detail="X-BV-Project-ID must be a UUID.",
            type_slug="invalid-project-id",
        ) from exc


@router.get(
    "/public",
    response_model=PublicContextResponse,
    summary="Public read-only project context",
)
async def public_context(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> PublicContextResponse:
    """Describe the project anonymous visitors may read, if public read is enabled."""
    settings: Settings = request.app.state.settings
    project = await resolve_public_read_project(session, settings)
    if project is None:
        return PublicContextResponse(enabled=False, project=None, role="viewer")
    return PublicContextResponse(
        enabled=True,
        project=ProjectAccessOut(
            project_id=project.id, name=project.name, slug=project.slug, role="viewer"
        ),
        role="viewer",
    )


@router.post("/login", response_model=AuthMeResponse, summary="Sign in to the console")
async def login(
    request: Request,
    response: Response,
    payload: LoginRequest,
    session: AsyncSession = Depends(get_session),
) -> AuthMeResponse:
    settings: Settings = request.app.state.settings
    ip = client_ip(request, settings)
    email = security_repositories.normalize_email(payload.email)
    await consume_login_limit(
        request,
        limit=settings.login_rate_limit,
        window_seconds=settings.login_rate_window_seconds,
        keys=[f"login:ip:{ip}", _email_limit_key(email)],
    )
    user = await security_repositories.authenticate_user(
        session, email=email, password=payload.password
    )
    if user is None:
        raise ApiProblem(
            status=401,
            title="Invalid Credentials",
            detail="Invalid email or password.",
            type_slug="invalid-credentials",
        )
    session_row, token = await security_repositories.create_session(
        session, user_id=user.id, ttl_hours=settings.session_ttl_hours
    )
    _set_session_cookie(response, token, settings)
    await security_repositories.record_audit_event(
        session,
        project_id=None,
        actor_type="user",
        actor_user_id=user.id,
        action="auth.login",
        target_type="user",
        target_id=str(user.id),
        metadata={},
        request_id=getattr(request.state, "request_id", None),
    )
    return await _me_payload(
        session, user=user, csrf_token=session_row.csrf_token, active_project_id=None
    )


@router.get("/me", response_model=AuthMeResponse, summary="Current user and project access")
async def me(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> AuthMeResponse:
    session_row, user = await _require_session(request, session)
    active_project_id = _requested_project(request)
    return await _me_payload(
        session,
        user=user,
        csrf_token=session_row.csrf_token,
        active_project_id=active_project_id,
    )


@router.post("/logout", response_model=LogoutResponse, summary="Sign out of the console")
async def logout(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> LogoutResponse:
    settings: Settings = request.app.state.settings
    authenticated = await authenticate_cookie_session(request, session)
    if authenticated is not None:
        session_row, user = authenticated
        require_csrf(request, session_row)
        await security_repositories.revoke_session(session, session_id=session_row.id)
        await security_repositories.record_audit_event(
            session,
            project_id=None,
            actor_type="user",
            actor_user_id=user.id,
            action="auth.logout",
            target_type="user",
            target_id=str(user.id),
            metadata={},
            request_id=getattr(request.state, "request_id", None),
        )
    _clear_session_cookie(response, settings)
    return LogoutResponse(ok=True)


__all__ = ["router"]
