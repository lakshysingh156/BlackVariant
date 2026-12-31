"""Cookie login, sessions, CSRF, role enforcement, project context and API rate limits."""

import asyncio
import json
import uuid
from collections.abc import Callable
from typing import Any

import asyncpg
import pytest
from fastapi.testclient import TestClient

from blackvariant.api.errors import ApiProblem
from blackvariant.security.oauth import OAuthCredentials, OAuthProfile, OAuthProvider
from tests.factories import make_trace_payload
from tests.integration.helpers import (
    SeededProject,
    add_key,
    add_member,
    seed_user,
)

pytestmark = pytest.mark.integration

PASSWORD = "correct horse battery staple"
EMAIL = "owner@example.com"


def _login(
    client: TestClient,
    email: str = EMAIL,
    password: str = PASSWORD,
) -> dict[str, Any]:
    response = client.post("/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _csrf(csrf: str, project_id: str | None = None) -> dict[str, str]:
    headers = {"X-CSRF-Token": csrf}
    if project_id is not None:
        headers["X-BV-Project-ID"] = project_id
    return headers


def _post_trace(
    client: TestClient,
    *,
    idem_key: str,
    csrf: str | None = None,
    project_id: str | None = None,
) -> Any:
    headers = {"Content-Type": "application/json", "Idempotency-Key": idem_key}
    if csrf is not None:
        headers.update(_csrf(csrf, project_id))
    return client.post(
        "/v1/traces", content=json.dumps(make_trace_payload()).encode(), headers=headers
    )


def _expire_sessions(database_url: str, user_id: str) -> None:
    async def run() -> None:
        connection = await asyncpg.connect(dsn=database_url)
        try:
            await connection.execute(
                "UPDATE sessions SET expires_at = now() - interval '1 minute' WHERE user_id = $1",
                uuid.UUID(user_id),
            )
        finally:
            await connection.close()

    asyncio.run(run())


def _global_auth_audit_actions(database_url: str) -> list[str]:
    async def run() -> list[str]:
        connection = await asyncpg.connect(dsn=database_url)
        try:
            rows = await connection.fetch(
                "SELECT action FROM audit_events WHERE project_id IS NULL ORDER BY created_at, id"
            )
            return [str(row["action"]) for row in rows]
        finally:
            await connection.close()

    return asyncio.run(run())


def test_login_me_logout_csrf_and_session_expiry(
    client_factory: Callable[..., TestClient],
    clean_database: str,
    tenant_a: SeededProject,
) -> None:
    user_id = seed_user(clean_database, email="Owner@Example.com", password=PASSWORD, name="Ada")
    add_member(clean_database, project_id=tenant_a.project_id, user_id=user_id, role="owner")
    client = client_factory()

    response = client.post(
        "/v1/auth/login", json={"email": "  Owner@Example.com  ", "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    set_cookie_lower = response.headers["set-cookie"].lower()
    assert "bv_session=" in response.headers["set-cookie"]
    assert "httponly" in set_cookie_lower
    assert "samesite=lax" in set_cookie_lower
    assert "path=/" in set_cookie_lower
    assert "secure" not in set_cookie_lower
    body = response.json()
    assert body["user"] == {
        "id": user_id,
        "email": "owner@example.com",
        "name": "Ada",
        "created_at": body["user"]["created_at"],
    }
    assert body["projects"] == [
        {
            "project_id": tenant_a.project_id,
            "name": "Tenant A",
            "slug": "tenant-a",
            "role": "owner",
        }
    ]
    assert body["active_project_id"] == tenant_a.project_id
    assert body["role"] == "owner"
    csrf = body["csrf_token"]
    assert len(csrf) >= 32

    me = client.get("/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["csrf_token"] == csrf
    assert me.json()["active_project_id"] == tenant_a.project_id
    assert client.get("/v1/scenarios").headers["cache-control"] == "no-store"

    missing = client.get("/v1/auth/me", headers={"X-BV-Project-ID": str(uuid.uuid4())})
    assert missing.status_code == 403
    assert missing.json()["type"].endswith("project-access-denied")

    no_csrf = _post_trace(client, idem_key="cookie-no-csrf")
    assert no_csrf.status_code == 403
    assert no_csrf.headers["content-type"].startswith("application/problem+json")
    assert no_csrf.json()["type"].endswith("csrf-invalid")

    bad_csrf = _post_trace(client, idem_key="cookie-bad-csrf", csrf="not-the-token")
    assert bad_csrf.status_code == 403
    assert bad_csrf.json()["type"].endswith("csrf-invalid")

    created = _post_trace(client, idem_key="cookie-good-csrf", csrf=csrf)
    assert created.status_code == 201, created.text
    trace_id = created.json()["id"]

    logout_without_csrf = client.post("/v1/auth/logout")
    assert logout_without_csrf.status_code == 403
    assert logout_without_csrf.json()["type"].endswith("csrf-invalid")

    logout = client.post("/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    assert logout.status_code == 200
    assert logout.json() == {"ok": True}
    assert "bv_session=" in logout.headers["set-cookie"]

    assert client.get("/v1/auth/me").status_code == 401
    assert client.get("/v1/traces").status_code == 401
    assert client.get(f"/v1/traces/{trace_id}").status_code == 401
    assert _global_auth_audit_actions(clean_database) == ["auth.login", "auth.logout"]

    second = _login(client)
    assert second["csrf_token"] != csrf
    assert (
        _post_trace(client, idem_key="second-session", csrf=second["csrf_token"]).status_code == 201
    )
    _expire_sessions(clean_database, user_id)
    expired = client.get("/v1/auth/me")
    assert expired.status_code == 401
    assert expired.json()["type"].endswith("invalid-session")

    wrong = client.post(
        "/v1/auth/login", json={"email": "owner@example.com", "password": "wrong password value"}
    )
    assert wrong.status_code == 401
    assert wrong.json()["type"].endswith("invalid-credentials")
    assert wrong.json()["detail"] == "Invalid email or password."
    unknown = client.post(
        "/v1/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}
    )
    assert unknown.status_code == 401
    assert unknown.json()["detail"] == "Invalid email or password."
    assert _global_auth_audit_actions(clean_database) == [
        "auth.login",
        "auth.logout",
        "auth.login",
    ]


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"email": "x", "password": PASSWORD},
        {"email": "owner@example.com", "password": ""},
        {"email": "owner@example.com", "password": "x" * 257},
        {"email": "x" * 321, "password": PASSWORD},
        {"email": "owner@example.com", "password": PASSWORD, "extra": "not-allowed"},
    ],
)
def test_login_rejects_malformed_or_out_of_range_payloads(
    client_factory: Callable[..., TestClient],
    payload: dict[str, str],
) -> None:
    client = client_factory()

    response = client.post("/v1/auth/login", json=payload)

    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["type"].endswith("request-validation")
    assert "bv_session" not in response.headers.get("set-cookie", "")


def test_oauth_links_only_existing_accounts_and_uses_state_pkce_and_sessions(
    client_factory: Callable[..., TestClient],
    clean_database: str,
    tenant_a: SeededProject,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = seed_user(clean_database, email="owner@example.com", name="Owner")
    add_member(clean_database, project_id=tenant_a.project_id, user_id=user_id, role="owner")
    client = client_factory(
        google_oauth_client_id="google-client",
        google_oauth_client_secret="google-secret",
        google_oauth_redirect_uri="http://localhost:8080/v1/auth/oauth/google/callback",
    )
    current_subject = "google-subject-1"

    async def verified_profile(
        provider: OAuthProvider,
        *,
        code: str,
        code_verifier: str,
        credentials: OAuthCredentials,
    ) -> OAuthProfile:
        assert provider == "google"
        assert code == "provider-code"
        assert len(code_verifier) >= 43
        assert credentials.client_id == "google-client"
        return OAuthProfile(subject=current_subject, email="owner@example.com")

    monkeypatch.setattr("blackvariant.api.v1.auth.fetch_verified_profile", verified_profile)
    assert client.get("/v1/auth/providers").json() == {
        "google": True,
        "github": False,
        "signup_enabled": False,
    }

    rejected_start = client.get(
        "/v1/auth/oauth/google/authorize",
        follow_redirects=False,
    )
    assert rejected_start.status_code == 303
    rejected_cookie = client.cookies.get("bv_oauth_state")
    assert rejected_cookie is not None
    rejected_state = rejected_cookie.split(".", maxsplit=3)[2]
    rejected = client.get(
        "/v1/auth/oauth/google/callback",
        params={"code": "provider-code", "state": "not-the-state"},
        follow_redirects=False,
    )
    assert rejected.status_code == 303
    assert rejected.headers["location"] == "/login?auth_error=invalid_state"

    start = client.get("/v1/auth/oauth/google/authorize", follow_redirects=False)
    assert start.status_code == 303
    assert start.headers["location"].startswith("https://accounts.google.com/")
    cookie_state = client.cookies.get("bv_oauth_state")
    assert cookie_state is not None
    state = cookie_state.split(".", maxsplit=3)[2]
    assert state != rejected_state

    cross_provider = client.get(
        "/v1/auth/oauth/github/callback",
        params={"code": "provider-code", "state": state},
        follow_redirects=False,
    )
    assert cross_provider.status_code == 303
    assert cross_provider.headers["location"] == "/login?auth_error=invalid_state"

    start = client.get("/v1/auth/oauth/google/authorize", follow_redirects=False)
    assert start.status_code == 303
    cookie_state = client.cookies.get("bv_oauth_state")
    assert cookie_state is not None
    state = cookie_state.split(".", maxsplit=3)[2]
    callback = client.get(
        "/v1/auth/oauth/google/callback",
        params={"code": "provider-code", "state": state},
        follow_redirects=False,
    )
    assert callback.status_code == 303
    assert callback.headers["location"] == "/overview"
    session_cookie = callback.headers["set-cookie"].lower()
    assert "bv_session=" in session_cookie
    assert "httponly" in session_cookie
    assert client.get("/v1/auth/me").json()["user"]["id"] == user_id

    current_subject = "google-subject-2"
    second_start = client.get("/v1/auth/oauth/google/authorize", follow_redirects=False)
    assert second_start.status_code == 303
    second_cookie = client.cookies.get("bv_oauth_state")
    assert second_cookie is not None
    second_state = second_cookie.split(".", maxsplit=3)[2]
    conflict = client.get(
        "/v1/auth/oauth/google/callback",
        params={"code": "provider-code", "state": second_state},
        follow_redirects=False,
    )
    assert conflict.status_code == 303
    assert conflict.headers["location"] == "/login?auth_error=identity_conflict"
    assert _global_auth_audit_actions(clean_database) == ["auth.oauth_login"]


def test_oauth_signup_creates_an_isolated_owner_workspace(
    client_factory: Callable[..., TestClient],
    clean_database: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = client_factory(
        allow_oauth_signup=True,
        google_oauth_client_id="google-client",
        google_oauth_client_secret="google-secret",
        google_oauth_redirect_uri="http://localhost:8080/v1/auth/oauth/google/callback",
    )

    async def verified_profile(
        provider: OAuthProvider,
        *,
        code: str,
        code_verifier: str,
        credentials: OAuthCredentials,
    ) -> OAuthProfile:
        assert provider == "google"
        assert code == "provider-code"
        assert len(code_verifier) >= 43
        assert credentials.client_id == "google-client"
        return OAuthProfile(
            subject="google-new-user",
            email="new-user@example.com",
            name="New User",
        )

    monkeypatch.setattr("blackvariant.api.v1.auth.fetch_verified_profile", verified_profile)
    assert client.get("/v1/auth/providers").json() == {
        "google": True,
        "github": False,
        "signup_enabled": True,
    }

    start = client.get(
        "/v1/auth/oauth/google/authorize?intent=signup",
        follow_redirects=False,
    )
    assert start.status_code == 303
    cookie_state = client.cookies.get("bv_oauth_state")
    assert cookie_state is not None
    parts = cookie_state.split(".", maxsplit=3)
    assert parts[1] == "signup"
    callback = client.get(
        "/v1/auth/oauth/google/callback",
        params={"code": "provider-code", "state": parts[2]},
        follow_redirects=False,
    )
    assert callback.status_code == 303
    assert callback.headers["location"] == "/overview"

    account = client.get("/v1/auth/me")
    assert account.status_code == 200
    body = account.json()
    assert body["user"]["email"] == "new-user@example.com"
    assert body["user"]["name"] == "New User"
    assert len(body["projects"]) == 1
    assert body["projects"][0]["role"] == "owner"
    assert body["projects"][0]["slug"].startswith("workspace-")
    assert body["active_project_id"] == body["projects"][0]["project_id"]
    assert client.get("/v1/project/settings").status_code == 200
    assert _global_auth_audit_actions(clean_database) == ["auth.oauth_signup"]


def test_oauth_signup_requires_explicit_server_enablement(
    client_factory: Callable[..., TestClient],
) -> None:
    client = client_factory(
        google_oauth_client_id="google-client",
        google_oauth_client_secret="google-secret",
        google_oauth_redirect_uri="http://localhost:8080/v1/auth/oauth/google/callback",
    )

    response = client.get(
        "/v1/auth/oauth/google/authorize?intent=signup",
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/signup?auth_error=signup_disabled"
    assert client.cookies.get("bv_oauth_state") is None


def test_oauth_start_rate_limit_redirects_back_to_login(
    client_factory: Callable[..., TestClient],
) -> None:
    client = client_factory(
        google_oauth_client_id="google-client",
        google_oauth_client_secret="google-secret",
        google_oauth_redirect_uri="http://localhost:8080/v1/auth/oauth/google/callback",
        login_rate_limit=1,
        login_rate_window_seconds=60,
    )

    first = client.get("/v1/auth/oauth/google/authorize", follow_redirects=False)
    limited = client.get("/v1/auth/oauth/google/authorize", follow_redirects=False)

    assert first.status_code == 303
    assert first.headers["location"].startswith("https://accounts.google.com/")
    assert limited.status_code == 303
    assert limited.headers["location"] == "/login?auth_error=rate_limited"


def test_oauth_start_service_outage_redirects_to_login(
    client_factory: Callable[..., TestClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = client_factory(
        google_oauth_client_id="google-client",
        google_oauth_client_secret="google-secret",
        google_oauth_redirect_uri="http://localhost:8080/v1/auth/oauth/google/callback",
    )

    async def fail_closed(*_args: object, **_kwargs: object) -> None:
        raise ApiProblem(
            status=503,
            title="Unavailable",
            detail="Rate limiting is unavailable.",
            type_slug="rate-limit-unavailable",
        )

    monkeypatch.setattr("blackvariant.api.v1.auth.consume_login_limit", fail_closed)

    response = client.get("/v1/auth/oauth/google/authorize", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/login?auth_error=temporarily_unavailable"


def test_oauth_signup_callback_rate_limit_returns_signup_error(
    client_factory: Callable[..., TestClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = client_factory(
        allow_oauth_signup=True,
        google_oauth_client_id="google-client",
        google_oauth_client_secret="google-secret",
        google_oauth_redirect_uri="http://localhost:8080/v1/auth/oauth/google/callback",
        login_rate_limit=1,
        login_rate_window_seconds=60,
    )

    async def verified_profile(
        provider: OAuthProvider,
        *,
        code: str,
        code_verifier: str,
        credentials: OAuthCredentials,
    ) -> OAuthProfile:
        return OAuthProfile(subject="new-google-user", email="new@example.com")

    monkeypatch.setattr("blackvariant.api.v1.auth.fetch_verified_profile", verified_profile)
    start = client.get(
        "/v1/auth/oauth/google/authorize?intent=signup",
        follow_redirects=False,
    )
    cookie = client.cookies.get("bv_oauth_state")
    assert cookie is not None
    state = cookie.split(".", maxsplit=3)[2]

    completed = client.get(
        "/v1/auth/oauth/google/callback",
        params={"code": "provider-code", "state": state},
        follow_redirects=False,
    )
    client.cookies.set("bv_oauth_state", cookie, path="/v1/auth/oauth")
    limited = client.get(
        "/v1/auth/oauth/google/callback",
        params={"code": "provider-code", "state": state},
        follow_redirects=False,
    )

    assert start.status_code == 303
    assert completed.headers["location"] == "/overview"
    assert limited.headers["location"] == "/signup?auth_error=rate_limited"


def test_forwarded_ip_is_trusted_only_when_proxy_headers_enabled(
    client_factory: Callable[..., TestClient],
) -> None:
    untrusted = client_factory(login_rate_limit=1, login_rate_window_seconds=60)
    first = untrusted.post(
        "/v1/auth/login",
        json={"email": "a@example.com", "password": "bad-pass-1"},
        headers={"X-Real-IP": "203.0.113.10"},
    )
    assert first.status_code == 401
    spoofed = untrusted.post(
        "/v1/auth/login",
        json={"email": "b@example.com", "password": "bad-pass-2"},
        headers={"X-Real-IP": "203.0.113.11"},
    )
    assert spoofed.status_code == 429

    trusted = client_factory(
        trust_proxy_headers=True, login_rate_limit=1, login_rate_window_seconds=60
    )
    assert (
        trusted.post(
            "/v1/auth/login",
            json={"email": "c@example.com", "password": "bad-pass-3"},
            headers={"X-Real-IP": "203.0.113.20"},
        ).status_code
        == 401
    )
    assert (
        trusted.post(
            "/v1/auth/login",
            json={"email": "d@example.com", "password": "bad-pass-4"},
            headers={"X-Real-IP": "203.0.113.20"},
        ).status_code
        == 429
    )
    other_ip = trusted.post(
        "/v1/auth/login",
        json={"email": "e@example.com", "password": "bad-pass-5"},
        headers={"X-Real-IP": "203.0.113.21"},
    )
    assert other_ip.status_code == 401
    invalid_ip = trusted.post(
        "/v1/auth/login",
        json={"email": "f@example.com", "password": "bad-pass-6"},
        headers={"X-Real-IP": "not-an-ip"},
    )
    assert invalid_ip.status_code == 429


def test_roles_and_project_context(
    client_factory: Callable[..., TestClient],
    clean_database: str,
    tenant_a: SeededProject,
    tenant_b: SeededProject,
) -> None:
    owner_id = seed_user(clean_database, email="owner@example.com", name="Owner")
    member_id = seed_user(clean_database, email="member@example.com", name="Member")
    viewer_id = seed_user(clean_database, email="viewer@example.com", name="Viewer")
    multi_id = seed_user(clean_database, email="multi@example.com", name="Multi")
    seed_user(clean_database, email="outsider@example.com", name="Outsider")
    for user_id, role in ((owner_id, "owner"), (member_id, "member"), (viewer_id, "viewer")):
        add_member(clean_database, project_id=tenant_a.project_id, user_id=user_id, role=role)
    add_member(clean_database, project_id=tenant_a.project_id, user_id=multi_id, role="owner")
    add_member(clean_database, project_id=tenant_b.project_id, user_id=multi_id, role="viewer")
    add_key(clean_database, tenant_a.project_id, "role-key")

    owner = client_factory()
    member = client_factory()
    viewer = client_factory()
    multi = client_factory()
    outsider = client_factory()
    _login(owner, "owner@example.com")
    member_me = _login(member, "member@example.com")
    viewer_me = _login(viewer, "viewer@example.com")
    multi_me = _login(multi, "multi@example.com")
    outsider_me = _login(outsider, "outsider@example.com")

    assert outsider_me["projects"] == []
    assert outsider_me["active_project_id"] is None
    assert outsider.get("/v1/scenarios").status_code == 403
    assert outsider.get("/v1/scenarios").json()["type"].endswith("no-project")
    assert (
        _post_trace(outsider, idem_key="outsider", csrf=outsider_me["csrf_token"]).status_code
        == 403
    )

    assert owner.get("/v1/project/settings").status_code == 200
    assert owner.get("/v1/project/members").status_code == 200
    assert owner.get("/v1/project/audit").status_code == 200
    assert owner.get("/v1/project/provider-secrets").status_code == 200

    member_trace = _post_trace(member, idem_key="member-1", csrf=member_me["csrf_token"])
    assert member_trace.status_code == 201, member_trace.text
    assert member.get("/v1/scenarios").status_code == 200
    assert member.get("/v1/traces").status_code == 200
    for path in (
        "/v1/project/settings",
        "/v1/project/members",
        "/v1/project/audit",
        "/v1/project/provider-secrets",
    ):
        denied = member.get(path)
        assert denied.status_code == 403, path
        assert denied.json()["type"].endswith("insufficient-role")
    assert member.patch("/v1/project/settings", json={"kill_switch": True}).status_code == 403
    assert (
        member.put(
            "/v1/project/provider-secrets/anthropic",
            json={"label": "x", "secret": "sk-ant-x"},
            headers=_csrf(member_me["csrf_token"]),
        ).status_code
        == 403
    )

    assert viewer.get("/v1/scenarios").status_code == 200
    assert viewer.get("/v1/traces").status_code == 200
    assert _post_trace(viewer, idem_key="viewer-1", csrf=viewer_me["csrf_token"]).status_code == 403
    assert (
        viewer.post(
            "/v1/scenarios",
            json={"yaml": "name: Viewer attempt\nuser_turns: [hi]\n"},
            headers=_csrf(viewer_me["csrf_token"]),
        ).status_code
        == 403
    )
    assert viewer.get("/v1/project/settings").status_code == 403

    api_key_headers = {"Authorization": f"Bearer {tenant_a.api_key}"}
    assert owner.get("/v1/traces", headers=api_key_headers).status_code == 200
    key_write = _post_trace_key(owner, api_key_headers, "api-key-trace")
    assert key_write.status_code == 201, key_write.text
    assert owner.get("/v1/project/settings", headers=api_key_headers).status_code == 403

    cross = owner.get("/v1/scenarios", headers={"X-BV-Project-ID": tenant_b.project_id})
    assert cross.status_code == 403
    assert cross.json()["type"].endswith("project-access-denied")

    assert multi_me["active_project_id"] is None
    no_header = multi.get("/v1/scenarios")
    assert no_header.status_code == 400
    assert no_header.json()["type"].endswith("project-context-required")
    bad_header = multi.get("/v1/scenarios", headers={"X-BV-Project-ID": "not-a-uuid"})
    assert bad_header.status_code == 400
    assert bad_header.json()["type"].endswith("invalid-project-id")
    in_a = multi.get("/v1/scenarios", headers={"X-BV-Project-ID": tenant_a.project_id})
    assert in_a.status_code == 200
    in_b = multi.get("/v1/scenarios", headers={"X-BV-Project-ID": tenant_b.project_id})
    assert in_b.status_code == 200
    assert in_b.json()["items"] == []
    assert (
        multi.post(
            "/v1/scenarios",
            json={"yaml": "name: Viewer write\nuser_turns: [hi]\n"},
            headers={**_csrf(multi_me["csrf_token"], tenant_b.project_id)},
        ).status_code
        == 403
    )
    assert (
        multi.get(
            "/v1/project/settings", headers={"X-BV-Project-ID": tenant_b.project_id}
        ).status_code
        == 403
    )


def _post_trace_key(client: TestClient, headers: dict[str, str], idem_key: str) -> Any:
    return client.post(
        "/v1/traces",
        content=json.dumps(make_trace_payload()).encode(),
        headers={
            "Content-Type": "application/json",
            "Idempotency-Key": idem_key,
            **headers,
        },
    )


def test_login_rate_limit_is_enforced_per_ip_and_fails_with_429(
    client_factory: Callable[..., TestClient],
    clean_database: str,
) -> None:
    seed_user(clean_database, email="owner@example.com", password=PASSWORD)
    client = client_factory(login_rate_limit=2, login_rate_window_seconds=60)

    first = client.post("/v1/auth/login", json={"email": "a@example.com", "password": "bad-pass-1"})
    second = client.post(
        "/v1/auth/login", json={"email": "b@example.com", "password": "bad-pass-2"}
    )
    assert first.status_code == 401
    assert second.status_code == 401
    limited = client.post(
        "/v1/auth/login", json={"email": "c@example.com", "password": "bad-pass-3"}
    )
    assert limited.status_code == 429
    assert limited.headers["content-type"].startswith("application/problem+json")
    body = limited.json()
    assert body["type"].endswith("rate-limited")
    assert int(limited.headers["retry-after"]) >= 1
    assert "Rate limit exceeded" in body["detail"]

    good = client.post("/v1/auth/login", json={"email": "owner@example.com", "password": PASSWORD})
    assert good.status_code == 429


def test_write_rate_limit_applies_to_authenticated_writes_only(
    client_factory: Callable[..., TestClient],
    clean_database: str,
    tenant_a: SeededProject,
) -> None:
    user_id = seed_user(clean_database, email=EMAIL, password=PASSWORD)
    add_member(clean_database, project_id=tenant_a.project_id, user_id=user_id, role="owner")
    client = client_factory(write_rate_limit=2, write_rate_window_seconds=60)
    me = _login(client)
    csrf = me["csrf_token"]

    assert _post_trace(client, idem_key="w1", csrf=csrf).status_code == 201
    assert _post_trace(client, idem_key="w2", csrf=csrf).status_code == 201
    limited = _post_trace(client, idem_key="w3", csrf=csrf)
    assert limited.status_code == 429
    assert limited.json()["type"].endswith("rate-limited")
    assert int(limited.headers["retry-after"]) >= 1
    assert client.get("/v1/traces").status_code == 200

    api_limited = _post_trace_key(
        client,
        {"Authorization": f"Bearer {tenant_a.api_key}"},
        "w4",
    )
    assert api_limited.status_code == 429


def test_health_remains_public_and_bad_payloads_are_rejected(
    api_client: TestClient, tenant_a: SeededProject
) -> None:
    assert api_client.get("/healthz").status_code == 200
    assert api_client.get("/readyz").status_code == 200
    invalid = api_client.post("/v1/auth/login", json={"email": "only-email"})
    assert invalid.status_code == 422
    extra = api_client.post(
        "/v1/auth/login",
        json={"email": EMAIL, "password": PASSWORD, "extra": True},
    )
    assert extra.status_code == 422
