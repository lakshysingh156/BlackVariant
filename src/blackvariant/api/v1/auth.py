"""Console authentication: cookie sessions, login rate limits and CSRF-protected logout."""

import hashlib
import hmac
import logging
import secrets
import uuid
from typing import Literal, cast
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant.api.deps import (
    authenticate_cookie_session,
    client_ip,
    consume_login_limit,
    get_session,
    require_csrf,
)
from blackvariant.api.errors import ApiProblem
from blackvariant.api.v1.schemas import (
    AuthMeResponse,
    LoginRequest,
    LogoutResponse,
    OAuthProvidersResponse,
    ProjectAccessOut,
    RoleOut,
)
from blackvariant.config import Settings
from blackvariant.db import security_repositories
from blackvariant.db.models import User, UserSession
from blackvariant.security.oauth import (
    OAuthProvider,
    OAuthProviderError,
    authorization_url,
    create_code_challenge,
    fetch_verified_profile,
    provider_credentials,
)
from blackvariant.security.sessions import SESSION_COOKIE_NAME

router = APIRouter(prefix="/v1/auth", tags=["auth"])
logger = logging.getLogger(__name__)
_OAUTH_STATE_COOKIE = "bv_oauth_state"
_OAUTH_STATE_TTL_SECONDS = 600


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


def _oauth_redirect(
    settings: Settings,
    *,
    error: str | None = None,
    success: bool = False,
    signup: bool = False,
) -> RedirectResponse:
    destination = "/overview" if success else ("/signup" if signup else "/login")
    if error is not None:
        destination = f"{destination}?auth_error={quote(error, safe='')}"
    response = RedirectResponse(destination, status_code=303)
    response.delete_cookie(
        key=_OAUTH_STATE_COOKIE,
        path="/v1/auth/oauth",
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
    )
    return response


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
    "/providers",
    response_model=OAuthProvidersResponse,
    summary="Configured external sign-in providers",
)
async def oauth_providers(request: Request) -> OAuthProvidersResponse:
    settings: Settings = request.app.state.settings
    return OAuthProvidersResponse(
        google=settings.oauth_enabled("google"),
        github=settings.oauth_enabled("github"),
        signup_enabled=settings.allow_oauth_signup,
    )


@router.get("/oauth/{provider}/authorize", summary="Start external sign-in")
async def oauth_authorize(
    provider: OAuthProvider,
    request: Request,
    intent: Literal["login", "signup"] = Query(default="login"),
) -> RedirectResponse:
    settings: Settings = request.app.state.settings
    credentials = provider_credentials(settings, provider)
    if credentials is None:
        return _oauth_redirect(settings, error="provider_unavailable", signup=intent == "signup")
    if intent == "signup" and not settings.allow_oauth_signup:
        return _oauth_redirect(settings, error="signup_disabled", signup=True)
    try:
        await consume_login_limit(
            request,
            limit=settings.login_rate_limit,
            window_seconds=settings.login_rate_window_seconds,
            keys=[f"oauth:start:{provider}:{client_ip(request, settings)}"],
        )
    except ApiProblem as exc:
        if exc.status == 429:
            return _oauth_redirect(settings, error="rate_limited", signup=intent == "signup")
        if exc.status >= 500:
            return _oauth_redirect(
                settings, error="temporarily_unavailable", signup=intent == "signup"
            )
        raise
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    cookie_provider = "google" if provider == "google" else "github"
    cookie_intent = "signup" if intent == "signup" else "login"
    response = RedirectResponse(
        authorization_url(
            provider,
            credentials=credentials,
            state=state,
            code_challenge=create_code_challenge(verifier),
        ),
        status_code=303,
    )
    response.set_cookie(
        key=_OAUTH_STATE_COOKIE,
        value=f"{cookie_provider}.{cookie_intent}.{state}.{verifier}",
        max_age=_OAUTH_STATE_TTL_SECONDS,
        path="/v1/auth/oauth",
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
    )
    return response


@router.get("/oauth/{provider}/callback", summary="Complete external sign-in")
async def oauth_callback(
    provider: OAuthProvider,
    request: Request,
    session: AsyncSession = Depends(get_session),
    code: str | None = Query(default=None, max_length=2048),
    state: str | None = Query(default=None, max_length=128),
    error: str | None = Query(default=None, max_length=128),
) -> RedirectResponse:
    settings: Settings = request.app.state.settings
    cookie = request.cookies.get(_OAUTH_STATE_COOKIE, "")
    cookie_provider, provider_separator, payload = cookie.partition(".")
    cookie_intent, intent_separator, state_payload = payload.partition(".")
    cookie_state, state_separator, verifier = state_payload.partition(".")
    if (
        not state
        or not provider_separator
        or cookie_provider != provider
        or not intent_separator
        or cookie_intent not in {"login", "signup"}
        or not state_separator
        or not cookie_state
        or not hmac.compare_digest(state, cookie_state)
        or not verifier
    ):
        return _oauth_redirect(settings, error="invalid_state")
    signup = cookie_intent == "signup"
    if error is not None:
        return _oauth_redirect(settings, error="cancelled", signup=signup)
    if not code:
        return _oauth_redirect(settings, error="provider_failed", signup=signup)
    credentials = provider_credentials(settings, provider)
    if credentials is None:
        return _oauth_redirect(settings, error="provider_unavailable", signup=signup)
    if signup and not settings.allow_oauth_signup:
        return _oauth_redirect(settings, error="signup_disabled", signup=True)

    try:
        await consume_login_limit(
            request,
            limit=settings.login_rate_limit,
            window_seconds=settings.login_rate_window_seconds,
            keys=[f"oauth:callback:{provider}:{client_ip(request, settings)}"],
        )
    except ApiProblem as exc:
        if exc.status == 429:
            return _oauth_redirect(settings, error="rate_limited", signup=signup)
        if exc.status >= 500:
            return _oauth_redirect(settings, error="temporarily_unavailable", signup=signup)
        raise
    try:
        profile = await fetch_verified_profile(
            provider,
            code=code,
            code_verifier=verifier,
            credentials=credentials,
        )
        user = await security_repositories.get_or_link_oauth_user(
            session,
            provider=provider,
            subject=profile.subject,
            email=profile.email,
        )
        created = False
        if user is None and signup:
            result = await security_repositories.get_or_create_oauth_user(
                session,
                provider=provider,
                subject=profile.subject,
                email=profile.email,
                name=profile.name,
            )
            if result is not None:
                user, created = result
    except OAuthProviderError:
        logger.warning("OAuth provider verification failed", extra={"provider": provider})
        return _oauth_redirect(settings, error="provider_failed", signup=signup)
    except security_repositories.OAuthIdentityConflictError:
        return _oauth_redirect(settings, error="identity_conflict", signup=signup)
    if user is None:
        return _oauth_redirect(
            settings,
            error="account_not_found" if not signup else "signup_disabled",
            signup=signup,
        )

    _, token = await security_repositories.create_session(
        session, user_id=user.id, ttl_hours=settings.session_ttl_hours
    )
    response = _oauth_redirect(settings, success=True)
    _set_session_cookie(response, token, settings)
    await security_repositories.record_audit_event(
        session,
        project_id=None,
        actor_type="user",
        actor_user_id=user.id,
        action="auth.oauth_signup" if created else "auth.oauth_login",
        target_type="user",
        target_id=str(user.id),
        metadata={"provider": provider},
        request_id=getattr(request.state, "request_id", None),
    )
    return response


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
