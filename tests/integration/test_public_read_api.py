"""Public read-only access: anonymous reads of the configured project, nothing else."""

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.factories import make_trace_payload
from tests.integration.helpers import SeededProject

pytestmark = pytest.mark.integration

SAFE_STEP = {
    "type": "model_call",
    "index": 0,
    "provider": "scripted",
    "model": "scripted-v1",
    "params": {"temperature": 0},
    "messages": [{"role": "user", "content": "Please refund order ORD-1001"}],
    "response": {"role": "assistant", "content": "Refunded $49.99 (USD) for order ORD-1001."},
    "latency_ms": 4.0,
    "started_at": datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC).isoformat(),
}


def _auth(tenant: SeededProject) -> dict[str, str]:
    return {"Authorization": f"Bearer {tenant.api_key}"}


def _passing_repeat() -> dict[str, Any]:
    return {
        "status": "ok",
        "passed": True,
        "final_answer": "Refunded $49.99 (USD) for order ORD-1001.",
        "steps": [SAFE_STEP],
        "checks": [{"index": 0, "type": "max_steps", "passed": True, "detail": "1 step <= 8"}],
        "flags": [],
        "cost_usd": 0.00125,
        "latency_ms": 12.5,
    }


def _create_scenario(client: TestClient, tenant: SeededProject, name: str) -> str:
    response = client.post(
        "/v1/scenarios",
        json={"yaml": f"name: {name}\nuser_turns: [Please refund order ORD-1001]\n"},
        headers=_auth(tenant),
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _upload_run(client: TestClient, tenant: SeededProject, scenario_id: str, key: str) -> str:
    payload = {
        "schema_version": 1,
        "name": f"Public run {key}",
        "candidate": {"name": "prompt-v2", "description": "Candidate", "metadata": {}},
        "metadata": {},
        "scenarios": [
            {
                "scenario_id": scenario_id,
                "baseline": [_passing_repeat() for _ in range(5)],
                "candidate": [_passing_repeat() for _ in range(5)],
            }
        ],
    }
    response = client.post(
        "/v1/runs",
        content=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Idempotency-Key": key,
            **_auth(tenant),
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _upload_trace(client: TestClient, tenant: SeededProject, key: str) -> str:
    response = client.post(
        "/v1/traces",
        content=json.dumps(make_trace_payload()).encode(),
        headers={
            "Content-Type": "application/json",
            "Idempotency-Key": key,
            **_auth(tenant),
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _seed_content(client: TestClient, tenant: SeededProject, prefix: str) -> tuple[str, str, str]:
    scenario_id = _create_scenario(client, tenant, f"{prefix} refund scenario")
    run_id = _upload_run(client, tenant, scenario_id, f"{prefix}-run-1")
    trace_id = _upload_trace(client, tenant, f"{prefix}-trace-1")
    return scenario_id, run_id, trace_id


def test_anonymous_visitor_can_read_the_public_project_without_credentials(
    client_factory: Any, tenant_a: SeededProject
) -> None:
    writer = client_factory()
    scenario_id, run_id, _ = _seed_content(writer, tenant_a, "tenant-a")
    public = client_factory(public_read_project_slug="tenant-a")

    context = public.get("/v1/auth/public")
    assert context.status_code == 200
    assert context.json() == {
        "enabled": True,
        "project": {
            "project_id": tenant_a.project_id,
            "name": "Tenant A",
            "slug": "tenant-a",
            "role": "viewer",
        },
        "role": "viewer",
    }

    runs = public.get("/v1/runs")
    assert runs.status_code == 200
    assert [item["id"] for item in runs.json()["items"]] == [run_id]

    run_detail = public.get(f"/v1/runs/{run_id}")
    assert run_detail.status_code == 200
    assert run_detail.json()["id"] == run_id
    assert len(run_detail.json()["verdicts"]) == 1

    comparison = public.get(f"/v1/runs/{run_id}/scenarios/{scenario_id}")
    assert comparison.status_code == 200
    assert comparison.json()["run"]["id"] == run_id
    assert len(comparison.json()["baseline"]) == 5
    assert len(comparison.json()["candidate"]) == 5

    csv_export = public.get(f"/v1/runs/{run_id}/export.csv")
    assert csv_export.status_code == 200
    assert csv_export.headers["content-type"].startswith("text/csv")
    assert "tenant-a refund scenario" in csv_export.text

    scenarios = public.get("/v1/scenarios")
    assert scenarios.status_code == 200
    assert [item["id"] for item in scenarios.json()["items"]] == [scenario_id]

    scenario = public.get(f"/v1/scenarios/{scenario_id}")
    assert scenario.status_code == 200
    assert scenario.json()["id"] == scenario_id

    versions = public.get(f"/v1/scenarios/{scenario_id}/versions")
    assert versions.status_code == 200
    assert [item["version"] for item in versions.json()["items"]] == [1]

    version = public.get(f"/v1/scenarios/{scenario_id}/versions/1")
    assert version.status_code == 200
    assert version.json()["version"] == 1

    trends = public.get("/v1/trends")
    assert trends.status_code == 200
    assert [item["scenario"]["id"] for item in trends.json()["items"]] == [scenario_id]

    scenario_trends = public.get(f"/v1/scenarios/{scenario_id}/trends")
    assert scenario_trends.status_code == 200
    assert scenario_trends.json()["scenario"]["id"] == scenario_id
    assert scenario_trends.json()["total"] == 1


def test_public_read_project_header_is_validated(
    client_factory: Any, tenant_a: SeededProject, tenant_b: SeededProject
) -> None:
    public = client_factory(public_read_project_slug="tenant-a")

    matches = public.get("/v1/runs", headers={"X-BV-Project-ID": tenant_a.project_id})
    assert matches.status_code == 200

    other = public.get("/v1/runs", headers={"X-BV-Project-ID": tenant_b.project_id})
    assert other.status_code == 403
    assert other.headers["content-type"].startswith("application/problem+json")
    assert other.json()["type"].endswith("project-access-denied")

    malformed = public.get("/v1/runs", headers={"X-BV-Project-ID": "not-a-uuid"})
    assert malformed.status_code == 400
    assert malformed.json()["type"].endswith("invalid-project-id")

    blank = public.get("/v1/runs", headers={"X-BV-Project-ID": "   "})
    assert blank.status_code == 200


def test_anonymous_visitor_cannot_write_or_read_sensitive_endpoints(
    client_factory: Any, tenant_a: SeededProject
) -> None:
    writer = client_factory()
    scenario_id, run_id, trace_id = _seed_content(writer, tenant_a, "tenant-a")
    public = client_factory(public_read_project_slug="tenant-a")

    run_payload = {
        "schema_version": 1,
        "name": "Anonymous run",
        "candidate": {"name": "x", "description": None, "metadata": {}},
        "metadata": {},
        "scenarios": [{"scenario_id": scenario_id, "baseline": [], "candidate": []}],
    }
    write_attempts = [
        public.post(
            "/v1/runs",
            content=json.dumps(run_payload).encode(),
            headers={"Content-Type": "application/json", "Idempotency-Key": "anon-run"},
        ),
        public.post("/v1/scenarios", json={"yaml": "name: anon\nuser_turns: [hi]\n"}),
        public.post("/v1/scenarios/validate", json={"yaml": "name: anon\nuser_turns: [hi]\n"}),
        public.post(
            f"/v1/scenarios/{scenario_id}/versions",
            json={"yaml": "name: anon v2\nuser_turns: [hi]\n"},
        ),
        public.post(
            "/v1/traces",
            content=json.dumps(make_trace_payload()).encode(),
            headers={"Content-Type": "application/json", "Idempotency-Key": "anon-trace"},
        ),
        public.delete(f"/v1/api-keys/{tenant_a.key_id}"),
    ]
    for response in write_attempts:
        assert response.status_code == 401, (response.request.url, response.text)
        assert response.headers["content-type"].startswith("application/problem+json")

    sensitive_reads = [
        "/v1/traces",
        f"/v1/traces/{trace_id}",
        "/v1/api-keys",
        "/v1/project/settings",
        "/v1/project/members",
        "/v1/project/provider-secrets",
        "/v1/project/audit",
    ]
    for path in sensitive_reads:
        response = public.get(path)
        assert response.status_code == 401, (path, response.text)
        assert response.headers["content-type"].startswith("application/problem+json")

    # Confirm nothing was created by the rejected anonymous writes.
    assert [item["id"] for item in public.get("/v1/runs").json()["items"]] == [run_id]
    assert len(public.get("/v1/scenarios").json()["items"]) == 1


def test_guest_reads_stay_inside_the_public_project(
    client_factory: Any, tenant_a: SeededProject, tenant_b: SeededProject
) -> None:
    writer = client_factory()
    scenario_a, run_a, _ = _seed_content(writer, tenant_a, "tenant-a")
    scenario_b, run_b, _ = _seed_content(writer, tenant_b, "tenant-b")
    public = client_factory(public_read_project_slug="tenant-a")

    assert [item["id"] for item in public.get("/v1/runs").json()["items"]] == [run_a]
    assert [item["id"] for item in public.get("/v1/scenarios").json()["items"]] == [scenario_a]

    hidden = [
        f"/v1/runs/{run_b}",
        f"/v1/runs/{run_b}/scenarios/{scenario_b}",
        f"/v1/runs/{run_b}/export.csv",
        f"/v1/scenarios/{scenario_b}",
        f"/v1/scenarios/{scenario_b}/versions",
        f"/v1/scenarios/{scenario_b}/versions/1",
        f"/v1/scenarios/{scenario_b}/trends",
    ]
    for path in hidden:
        response = public.get(path)
        assert response.status_code == 404, (path, response.text)

    # Cross-project comparison ids also stay hidden even when the run id is public.
    crossed = public.get(f"/v1/runs/{run_a}/scenarios/{scenario_b}")
    assert crossed.status_code == 404


def test_public_read_is_off_unless_the_slug_exists_and_is_configured(
    client_factory: Any, tenant_a: SeededProject
) -> None:
    writer = client_factory()
    _seed_content(writer, tenant_a, "tenant-a")

    disabled = client_factory()
    assert disabled.get("/v1/auth/public").json() == {
        "enabled": False,
        "project": None,
        "role": "viewer",
    }
    for path in ("/v1/runs", "/v1/scenarios", "/v1/trends"):
        response = disabled.get(path)
        assert response.status_code == 401, path

    missing_slug = client_factory(public_read_project_slug="does-not-exist")
    assert missing_slug.get("/v1/auth/public").json()["enabled"] is False
    assert missing_slug.get("/v1/runs").status_code == 401

    # Presented bad credentials must never fall back to guest access.
    public = client_factory(public_read_project_slug="tenant-a")
    bad_headers: list[dict[str, str]] = [
        {"Authorization": "Bearer bv_not-a-real-key"},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": ""},
    ]
    for headers in bad_headers:
        response = public.get("/v1/runs", headers=headers)
        assert response.status_code == 401, headers
        assert response.headers["content-type"].startswith("application/problem+json")

    public.cookies.set("bv_session", "stale-or-invalid-session-token")
    stale = public.get("/v1/runs")
    assert stale.status_code == 401
    assert stale.json()["type"].endswith("unauthorized")


def test_public_read_rate_limit_is_enforced_per_ip_and_not_for_authenticated_reads(
    client_factory: Any, tenant_a: SeededProject
) -> None:
    writer = client_factory()
    _seed_content(writer, tenant_a, "tenant-a")
    public = client_factory(
        public_read_project_slug="tenant-a",
        public_read_rate_limit=2,
        public_read_rate_window_seconds=60,
    )

    assert public.get("/v1/runs").status_code == 200
    assert public.get("/v1/scenarios").status_code == 200
    limited = public.get("/v1/trends")
    assert limited.status_code == 429
    assert limited.json()["type"].endswith("rate-limited")
    assert int(limited.headers["retry-after"]) >= 1

    # Signed-in callers and API keys are authenticated and keep their own budget.
    assert public.get("/v1/runs", headers=_auth(tenant_a)).status_code == 200
    assert public.get("/v1/scenarios", headers=_auth(tenant_a)).status_code == 200
    assert public.get("/v1/trends", headers=_auth(tenant_a)).status_code == 200


def test_valid_credentials_override_guest_identity(
    client_factory: Any, tenant_a: SeededProject, tenant_b: SeededProject
) -> None:
    writer = client_factory()
    _seed_content(writer, tenant_a, "tenant-a")
    scenario_b, run_b, _ = _seed_content(writer, tenant_b, "tenant-b")
    public = client_factory(public_read_project_slug="tenant-a")

    # A valid key for another project is served that project, never the public one.
    runs = public.get("/v1/runs", headers=_auth(tenant_b))
    assert runs.status_code == 200
    assert [item["id"] for item in runs.json()["items"]] == [run_b]
    scenario = public.get(f"/v1/scenarios/{scenario_b}", headers=_auth(tenant_b))
    assert scenario.status_code == 200
    assert scenario.json()["id"] == scenario_b
    assert public.get("/v1/project/settings", headers=_auth(tenant_a)).status_code == 403
