"""Shared FastAPI dependencies: sessions, API key and cookie authentication, RBAC."""

from __future__ import annotations

import ipaddress
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Literal

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant.api.errors import ApiProblem
from blackvariant.config import Settings
from blackvariant.db import repositories, security_repositories
from blackvariant.db.models import Project, User, UserSession
from blackvariant.security.keys import API_KEY_PREFIX
from blackvariant.security.rate_limit import RateLimiter, SecurityStoreUnavailable
from blackvariant.security.sessions import (
    SESSION_COOKIE_NAME,
    constant_time_equals,
    hash_session_token,
)

Role = Literal["viewer", "member", "owner"]
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_ROLE_RANK: dict[str, int] = {"viewer": 1, "member": 2, "owner": 3}
_API_KEY_ROLE: Role = "member"
# Guests have no user row; this id is a fixed nil UUID used only for attribution.
_GUEST_ACTOR_ID = uuid.UUID(int=0)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        yield session


@dataclass(frozen=True)
class AuthContext:
    project_id: uuid.UUID
    role: Role
    actor_type: Literal["user", "api_key", "guest"]
    actor_id: uuid.UUID
    api_key_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None
    session_id: uuid.UUID | None = None
    csrf_token: str | None = None


def _unauthorized(detail: str) -> ApiProblem:
    return ApiProblem(
        status=401,
        title="Unauthorized",
        detail=detail,
        type_slug="unauthorized",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _forbidden(detail: str, *, slug: str = "insufficient-role") -> ApiProblem:
    return ApiProblem(status=403, title="Forbidden", detail=detail, type_slug=slug)


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def client_ip(request: Request, settings: Settings) -> str:
    """Resolve the client address. Forwarded headers are used only behind a trusted proxy."""
    if settings.trust_proxy_headers:
        forwarded = request.headers.get("x-real-ip", "").strip()
        if forwarded:
            try:
                return ipaddress.ip_address(forwarded).compressed
            except ValueError:
                pass
    host = request.client.host if request.client is not None else "unknown"
    try:
        return ipaddress.ip_address(host).compressed
    except ValueError:
        return host[:64] or "unknown"


def _rate_limiter(request: Request) -> RateLimiter:
    limiter: RateLimiter = request.app.state.rate_limiter
    return limiter


async def consume_login_limit(
    request: Request, *, limit: int, window_seconds: int, keys: list[str]
) -> None:
    """Apply one or more fixed-window limits; fail closed if the store is unavailable."""
    limiter = _rate_limiter(request)
    for key in keys:
        try:
            decision = await limiter.hit(key=key, limit=limit, window_seconds=window_seconds)
        except SecurityStoreUnavailable as exc:
            raise ApiProblem(
                status=503,
                title="Rate Limiter Unavailable",
                detail="Security controls are temporarily unavailable. Try again shortly.",
                type_slug="security-store-unavailable",
            ) from exc
        if not decision.allowed:
            raise ApiProblem(
                status=429,
                title="Too Many Requests",
                detail=f"Rate limit exceeded. Retry in {decision.retry_after_seconds} seconds.",
                type_slug="rate-limited",
                headers={"Retry-After": str(decision.retry_after_seconds)},
            )


async def consume_write_limit(
    request: Request, *, project_id: uuid.UUID, settings: Settings
) -> None:
    await consume_login_limit(
        request,
        limit=settings.write_rate_limit,
        window_seconds=settings.write_rate_window_seconds,
        keys=[f"write:{project_id}"],
    )


def require_csrf(request: Request, session_row: UserSession) -> None:
    supplied = request.headers.get("x-csrf-token")
    if not supplied or not constant_time_equals(supplied, session_row.csrf_token):
        raise _forbidden("Missing or invalid CSRF token.", slug="csrf-invalid")


async def authenticate_cookie_session(
    request: Request, session: AsyncSession
) -> tuple[UserSession, User] | None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None
    return await security_repositories.authenticate_session(session, token)


async def _resolve_session_project(
    request: Request,
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
) -> tuple[uuid.UUID, Role]:
    raw = request.headers.get("x-bv-project-id")
    if raw is None or not raw.strip():
        memberships = await security_repositories.list_user_projects(session, user_id=user_id)
        if not memberships:
            raise _forbidden("Your account is not a member of any project.", slug="no-project")
        if len(memberships) == 1:
            access = memberships[0]
            return access.project.id, _validate_role(access.role)
        raise ApiProblem(
            status=400,
            title="Project Context Required",
            detail="Select a project by sending the X-BV-Project-ID header.",
            type_slug="project-context-required",
        )
    try:
        project_id = uuid.UUID(raw.strip())
    except ValueError as exc:
        raise ApiProblem(
            status=400,
            title="Invalid Project Header",
            detail="X-BV-Project-ID must be a UUID.",
            type_slug="invalid-project-id",
        ) from exc
    membership = await security_repositories.get_membership(
        session, project_id=project_id, user_id=user_id
    )
    if membership is None:
        raise _forbidden("You do not have access to this project.", slug="project-access-denied")
    return project_id, _validate_role(membership.role)


def _validate_role(role: str) -> Role:
    if role not in _ROLE_RANK:
        raise _forbidden("Unknown project role.")
    return role  # type: ignore[return-value]


async def _authenticate(request: Request, session: AsyncSession, *, min_role: Role) -> AuthContext:
    settings = _settings(request)
    header = request.headers.get("authorization")
    context: AuthContext
    if header is not None:
        scheme, _, token = header.partition(" ")
        token = token.strip()
        if scheme.lower() != "bearer":
            raise _unauthorized(
                "Invalid Authorization header. Use: Authorization: Bearer <api key>."
            )
        if not token.startswith(API_KEY_PREFIX):
            raise _unauthorized(
                "Invalid Authorization header. Use: Authorization: Bearer <api key>."
            )
        key = await repositories.authenticate_api_key(session, token)
        if key is None:
            raise _unauthorized("Invalid or revoked API key.")
        context = AuthContext(
            project_id=key.project_id,
            role=_API_KEY_ROLE,
            actor_type="api_key",
            actor_id=key.id,
            api_key_id=key.id,
        )
    else:
        cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
        if not cookie_token:
            raise _unauthorized(
                "Missing authentication. Provide an API key or sign in to the console."
            )
        authenticated = await security_repositories.authenticate_session(session, cookie_token)
        if authenticated is None:
            raise _unauthorized("Invalid or expired session.")
        session_row, user = authenticated
        if request.method in UNSAFE_METHODS:
            require_csrf(request, session_row)
        project_id, role = await _resolve_session_project(request, session, user_id=user.id)
        context = AuthContext(
            project_id=project_id,
            role=role,
            actor_type="user",
            actor_id=user.id,
            user_id=user.id,
            session_id=session_row.id,
            csrf_token=session_row.csrf_token,
        )

    if _ROLE_RANK[context.role] < _ROLE_RANK[min_role]:
        raise _forbidden(f"This action requires the {min_role} role or higher.")
    if request.method in UNSAFE_METHODS:
        await consume_write_limit(request, project_id=context.project_id, settings=settings)
    return context


async def resolve_public_read_project(session: AsyncSession, settings: Settings) -> Project | None:
    slug = settings.public_read_project_slug
    if slug is None:
        return None
    return await repositories.get_project_by_slug(session, slug)


async def _guest_reader(
    request: Request, session: AsyncSession, settings: Settings
) -> AuthContext | None:
    project = await resolve_public_read_project(session, settings)
    if project is None:
        return None
    raw = request.headers.get("x-bv-project-id")
    if raw is not None and raw.strip():
        try:
            requested = uuid.UUID(raw.strip())
        except ValueError as exc:
            raise ApiProblem(
                status=400,
                title="Invalid Project Header",
                detail="X-BV-Project-ID must be a UUID.",
                type_slug="invalid-project-id",
            ) from exc
        if requested != project.id:
            raise _forbidden(
                "You do not have access to this project.", slug="project-access-denied"
            )
    await consume_login_limit(
        request,
        limit=settings.public_read_rate_limit,
        window_seconds=settings.public_read_rate_window_seconds,
        keys=[f"public-read:{client_ip(request, settings)}"],
    )
    return AuthContext(
        project_id=project.id,
        role="viewer",
        actor_type="guest",
        actor_id=_GUEST_ACTOR_ID,
    )


async def require_reader(
    request: Request, session: AsyncSession = Depends(get_session)
) -> AuthContext:
    """Authenticated viewer access, or read-only guest access when public read is configured.

    Any presented credential (API key header or session cookie) takes the strict
    path, so invalid credentials are rejected with 401 instead of falling back
    to guest access.
    """
    if request.headers.get("authorization") is not None or SESSION_COOKIE_NAME in request.cookies:
        return await _authenticate(request, session, min_role="viewer")
    guest = await _guest_reader(request, session, _settings(request))
    if guest is None:
        raise _unauthorized("Missing authentication. Provide an API key or sign in to the console.")
    return guest


async def require_viewer(
    request: Request, session: AsyncSession = Depends(get_session)
) -> AuthContext:
    return await _authenticate(request, session, min_role="viewer")


async def require_member(
    request: Request, session: AsyncSession = Depends(get_session)
) -> AuthContext:
    return await _authenticate(request, session, min_role="member")


async def require_owner(
    request: Request, session: AsyncSession = Depends(get_session)
) -> AuthContext:
    return await _authenticate(request, session, min_role="owner")


# Backwards-compatible name for integrations written against Milestone 1 docs.
require_api_key = require_member


__all__ = [
    "AuthContext",
    "Role",
    "authenticate_cookie_session",
    "client_ip",
    "consume_login_limit",
    "get_session",
    "hash_session_token",
    "require_api_key",
    "require_csrf",
    "require_member",
    "require_owner",
    "require_reader",
    "require_viewer",
    "resolve_public_read_project",
]
