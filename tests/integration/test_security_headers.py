"""CORS allowlist and API security headers/response policies."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from tests.integration.helpers import SeededProject

pytestmark = pytest.mark.integration

API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
ALLOWED_ORIGIN = "https://console.example.com"


def _parse_csp(header: str) -> dict[str, list[str]]:
    directives: dict[str, list[str]] = {}
    for raw_directive in header.split(";"):
        parts = raw_directive.strip().split()
        if parts:
            directives[parts[0]] = parts[1:]
    return directives


def test_security_headers_on_api_docs_and_error_responses(
    api_client: TestClient, tenant_a: SeededProject
) -> None:
    ready = api_client.get("/readyz")
    assert ready.status_code == 200
    assert ready.headers["x-content-type-options"] == "nosniff"
    assert ready.headers["x-frame-options"] == "DENY"
    assert ready.headers["referrer-policy"] == "no-referrer"
    assert ready.headers["permissions-policy"] == "camera=(), microphone=(), geolocation=()"
    assert ready.headers["content-security-policy"] == API_CSP
    assert ready.headers["x-request-id"]

    api = api_client.get("/v1/scenarios", headers={"Authorization": f"Bearer {tenant_a.api_key}"})
    assert api.status_code == 200
    assert api.headers["content-security-policy"] == API_CSP
    assert api.headers["cache-control"] == "no-store"

    unauthorized = api_client.post(
        "/v1/traces",
        content=b"{}",
        headers={"Content-Type": "application/json", "Idempotency-Key": "k"},
    )
    assert unauthorized.status_code == 401
    assert unauthorized.headers["content-security-policy"] == API_CSP
    assert unauthorized.headers["cache-control"] == "no-store"
    assert unauthorized.headers["x-content-type-options"] == "nosniff"
    assert unauthorized.headers["x-request-id"]

    docs = api_client.get("/v1/docs")
    assert docs.status_code == 200
    docs_csp = docs.headers["content-security-policy"]
    assert docs_csp != API_CSP
    directives = _parse_csp(docs_csp)
    assert directives["default-src"] == ["'self'"]
    assert directives["script-src"] == [
        "'self'",
        "https://cdn.jsdelivr.net",
        "'unsafe-inline'",
    ]
    assert directives["frame-ancestors"] == ["'none'"]
    assert docs.headers["x-content-type-options"] == "nosniff"


def test_cors_allowlist_allows_only_configured_origins(
    client_factory: Callable[..., TestClient],
) -> None:
    client = client_factory(cors_origins=(ALLOWED_ORIGIN,))

    preflight = client.options(
        "/v1/runs",
        headers={
            "Origin": ALLOWED_ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type, x-csrf-token, x-bv-project-id",
        },
    )
    assert preflight.status_code == 200, preflight.text
    assert preflight.headers["access-control-allow-origin"] == ALLOWED_ORIGIN
    assert preflight.headers["access-control-allow-credentials"] == "true"
    assert "POST" in preflight.headers["access-control-allow-methods"]
    assert "x-csrf-token" in preflight.headers["access-control-allow-headers"].lower()
    assert "x-bv-project-id" in preflight.headers["access-control-allow-headers"].lower()
    assert preflight.headers["access-control-max-age"] == "600"

    rejected = client.options(
        "/v1/runs",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert rejected.status_code == 400
    assert "access-control-allow-origin" not in rejected.headers

    simple_allowed = client.get("/readyz", headers={"Origin": ALLOWED_ORIGIN})
    assert simple_allowed.status_code == 200
    assert simple_allowed.headers["access-control-allow-origin"] == ALLOWED_ORIGIN
    assert simple_allowed.headers["access-control-allow-credentials"] == "true"
    exposed = simple_allowed.headers["access-control-expose-headers"].lower()
    for header in ("x-request-id", "retry-after", "idempotent-replayed", "content-disposition"):
        assert header in exposed

    simple_rejected = client.get("/readyz", headers={"Origin": "https://evil.example"})
    assert simple_rejected.status_code == 200
    assert "access-control-allow-origin" not in simple_rejected.headers

    wrong_scheme = client.get("/readyz", headers={"Origin": "http://console.example.com"})
    assert "access-control-allow-origin" not in wrong_scheme.headers


def test_no_cors_headers_when_allowlist_is_empty(api_client: TestClient) -> None:
    response = api_client.get("/readyz", headers={"Origin": ALLOWED_ORIGIN})
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers
    preflight = api_client.options(
        "/v1/runs",
        headers={
            "Origin": ALLOWED_ORIGIN,
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "access-control-allow-origin" not in preflight.headers
