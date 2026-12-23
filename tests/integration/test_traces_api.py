"""API contract and tenant-isolation tests against real Postgres."""

import asyncio
import json
import uuid
from typing import Any

import asyncpg
import pytest
from fastapi.testclient import TestClient

from blackvariant.schemas.trace import MAX_TRACE_BYTES
from tests.factories import make_trace_payload
from tests.integration.helpers import SeededProject, add_key

pytestmark = pytest.mark.integration


def _auth(tenant: SeededProject) -> dict[str, str]:
    return {"Authorization": f"Bearer {tenant.api_key}"}


def _post_trace(
    client: TestClient,
    tenant: SeededProject,
    *,
    payload: dict[str, Any] | None = None,
    idem_key: str | None = "idem-1",
    raw: bytes | None = None,
) -> Any:
    headers = {"Content-Type": "application/json", **_auth(tenant)}
    if idem_key is not None:
        headers["Idempotency-Key"] = idem_key
    body = raw if raw is not None else json.dumps(payload or make_trace_payload()).encode()
    return client.post("/v1/traces", content=body, headers=headers)


def _fetch_key_times(database_url: str, key_id: str) -> tuple[Any, Any]:
    async def run() -> tuple[Any, Any]:
        connection = await asyncpg.connect(dsn=database_url)
        try:
            row = await connection.fetchrow(
                "SELECT last_used_at, revoked_at FROM api_keys WHERE id = $1", uuid.UUID(key_id)
            )
            assert row is not None
            return row["last_used_at"], row["revoked_at"]
        finally:
            await connection.close()

    return asyncio.run(run())


def test_upload_and_fetch_trace(api_client: TestClient, tenant_a: SeededProject) -> None:
    response = _post_trace(api_client, tenant_a)
    assert response.status_code == 201
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["x-request-id"]
    assert response.headers["x-content-type-options"] == "nosniff"
    body = response.json()
    assert uuid.UUID(body["id"]).version == 7
    assert body["project_id"] == tenant_a.project_id
    assert body["schema_version"] == 1
    assert body["name"] == "refund request"
    assert body["agent_name"] == "refund-agent"
    assert body["agent_version"] == "0.1.0"
    assert body["model_provider"] == "scripted"
    assert body["model_name"] == "scripted-refund-v1"
    assert body["status"] == "ok"
    assert body["step_count"] == 3
    assert body["size_bytes"] > 0
    assert body["final_answer"] == "Refunded $49.99 (USD) for order ORD-1001."
    assert body["trace"]["steps"][0]["type"] == "model_call"
    assert body["trace"]["steps"][1]["name"] == "get_order"
    assert body["created_at"]
    assert body["updated_at"]

    fetched = api_client.get(f"/v1/traces/{body['id']}", headers=_auth(tenant_a))
    assert fetched.status_code == 200
    assert fetched.json() == body

    listed = api_client.get("/v1/traces", headers=_auth(tenant_a))
    assert listed.status_code == 200
    listing = listed.json()
    assert listing["next_cursor"] is None
    assert [item["id"] for item in listing["items"]] == [body["id"]]


def test_authentication_failures_are_problem_json(
    api_client: TestClient, tenant_a: SeededProject
) -> None:
    cases: list[dict[str, str]] = [
        {},
        {"Authorization": "Basic abc"},
        {"Authorization": "Bearer not-a-bv-key"},
        {"Authorization": "Bearer bv_doesnotexistdoesnotexist"},
        {"Authorization": f"Bearer {tenant_a.api_key}x"},
    ]
    for headers in cases:
        response = api_client.post(
            "/v1/traces",
            content=json.dumps(make_trace_payload()).encode(),
            headers={"Content-Type": "application/json", "Idempotency-Key": "k", **headers},
        )
        assert response.status_code == 401, headers
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.headers["www-authenticate"] == "Bearer"
        body = response.json()
        assert body["status"] == 401
        assert body["title"] == "Unauthorized"
        assert body["request_id"]
        assert "type" in body
        assert "detail" in body
        assert "instance" in body


def test_revoked_key_is_rejected_and_other_key_still_works(
    api_client: TestClient, clean_database: str, tenant_a: SeededProject
) -> None:
    second_key_id, second_plaintext = add_key(clean_database, tenant_a.project_id, "second")

    revoked = api_client.delete(f"/v1/api-keys/{tenant_a.key_id}", headers=_auth(tenant_a))
    assert revoked.status_code == 200
    assert revoked.json()["revoked_at"] is not None

    rejected = _post_trace(api_client, tenant_a)
    assert rejected.status_code == 401
    assert rejected.json()["detail"] == "Invalid or revoked API key."

    other = SeededProject(tenant_a.project_id, second_key_id, second_plaintext)
    accepted = _post_trace(api_client, other)
    assert accepted.status_code == 201


def test_last_used_at_is_set_on_authenticated_use(
    api_client: TestClient, clean_database: str, tenant_a: SeededProject
) -> None:
    before_used, before_revoked = _fetch_key_times(clean_database, tenant_a.key_id)
    assert before_used is None
    assert before_revoked is None

    assert _post_trace(api_client, tenant_a).status_code == 201
    after_used, _ = _fetch_key_times(clean_database, tenant_a.key_id)
    assert after_used is not None

    listing = api_client.get("/v1/api-keys", headers=_auth(tenant_a))
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == tenant_a.key_id
    assert items[0]["last_used_at"] is not None


def test_cross_project_isolation(
    api_client: TestClient, tenant_a: SeededProject, tenant_b: SeededProject
) -> None:
    trace_a = _post_trace(api_client, tenant_a).json()
    trace_b = _post_trace(api_client, tenant_b, idem_key="same-key").json()

    # B cannot read A's trace, even knowing its exact id.
    stolen = api_client.get(f"/v1/traces/{trace_a['id']}", headers=_auth(tenant_b))
    assert stolen.status_code == 404
    assert stolen.json()["type"] == "urn:blackvariant:problem:trace-not-found"

    # Lists only show own traces.
    list_a = api_client.get("/v1/traces", headers=_auth(tenant_a)).json()
    list_b = api_client.get("/v1/traces", headers=_auth(tenant_b)).json()
    assert [item["id"] for item in list_a["items"]] == [trace_a["id"]]
    assert [item["id"] for item in list_b["items"]] == [trace_b["id"]]
    assert list_a["items"][0]["project_id"] == tenant_a.project_id
    assert list_b["items"][0]["project_id"] == tenant_b.project_id

    # B cannot revoke A's key.
    cannot_revoke = api_client.delete(f"/v1/api-keys/{tenant_a.key_id}", headers=_auth(tenant_b))
    assert cannot_revoke.status_code == 404
    assert cannot_revoke.json()["type"] == "urn:blackvariant:problem:api-key-not-found"

    # Key lists are project-scoped.
    keys_a = api_client.get("/v1/api-keys", headers=_auth(tenant_a)).json()["items"]
    keys_b = api_client.get("/v1/api-keys", headers=_auth(tenant_b)).json()["items"]
    assert {key["id"] for key in keys_a} == {tenant_a.key_id}
    assert {key["id"] for key in keys_b} == {tenant_b.key_id}

    # The same idempotency key in another project is independent.
    assert trace_a["id"] != trace_b["id"]
    assert trace_b["project_id"] == tenant_b.project_id


def test_idempotent_replay_and_conflict(api_client: TestClient, tenant_a: SeededProject) -> None:
    first = _post_trace(api_client, tenant_a, idem_key="upload-1")
    assert first.status_code == 201
    assert "Idempotent-Replayed" not in first.headers

    replay = _post_trace(api_client, tenant_a, idem_key="upload-1")
    assert replay.status_code == 200
    assert replay.headers["Idempotent-Replayed"] == "true"
    assert replay.json()["id"] == first.json()["id"]
    assert replay.json()["trace"] == first.json()["trace"]

    conflict_payload = make_trace_payload(name="a different trace")
    conflict = _post_trace(api_client, tenant_a, payload=conflict_payload, idem_key="upload-1")
    assert conflict.status_code == 409
    assert conflict.json()["type"] == "urn:blackvariant:problem:idempotency-conflict"

    another = _post_trace(api_client, tenant_a, idem_key="upload-2")
    assert another.status_code == 201
    assert another.json()["id"] != first.json()["id"]

    listing = api_client.get("/v1/traces", headers=_auth(tenant_a)).json()
    assert len(listing["items"]) == 2


def test_idempotency_key_validation(api_client: TestClient, tenant_a: SeededProject) -> None:
    missing = _post_trace(api_client, tenant_a, idem_key=None)
    assert missing.status_code == 422
    assert missing.headers["content-type"].startswith("application/problem+json")

    invalid = _post_trace(api_client, tenant_a, idem_key="bad key with spaces")
    assert invalid.status_code == 400
    assert invalid.json()["type"] == "urn:blackvariant:problem:invalid-idempotency-key"


def test_invalid_payloads_return_problem_details(
    api_client: TestClient, tenant_a: SeededProject
) -> None:
    invalid_json = _post_trace(api_client, tenant_a, raw=b"{oops")
    assert invalid_json.status_code == 400
    assert invalid_json.json()["type"] == "urn:blackvariant:problem:trace-invalid-json"

    bad_schema = make_trace_payload()
    del bad_schema["name"]
    validation = _post_trace(api_client, tenant_a, payload=bad_schema)
    assert validation.status_code == 422
    body = validation.json()
    assert body["type"] == "urn:blackvariant:problem:trace-validation"
    assert any("name" in error["location"] for error in body["errors"])
    assert body["request_id"]

    unknown_version = _post_trace(
        api_client, tenant_a, payload=make_trace_payload(schema_version=2)
    )
    assert unknown_version.status_code == 422

    # A client cannot smuggle a project_id into the payload.
    smuggled = _post_trace(
        api_client, tenant_a, payload=make_trace_payload(project_id=str(uuid.uuid4()))
    )
    assert smuggled.status_code == 422

    deep: Any = "leaf"
    for _ in range(40):
        deep = {"n": deep}
    too_deep = _post_trace(api_client, tenant_a, payload=make_trace_payload(metadata={"d": deep}))
    assert too_deep.status_code == 422
    assert too_deep.json()["type"] == "urn:blackvariant:problem:trace-too-deep"

    oversized = b'{"schema_version": 1, "padding": "' + b"x" * MAX_TRACE_BYTES + b'"}'
    too_large = _post_trace(api_client, tenant_a, raw=oversized)
    assert too_large.status_code == 413
    assert too_large.json()["type"] == "urn:blackvariant:problem:trace-too-large"


def test_pagination_order_and_filters(api_client: TestClient, tenant_a: SeededProject) -> None:
    uploaded: list[str] = []
    for index in range(5):
        payload = make_trace_payload(
            name=f"trace {index}",
            agent={"name": "other-agent" if index == 0 else "refund-agent"},
            status="error" if index == 4 else "ok",
        )
        response = _post_trace(api_client, tenant_a, payload=payload, idem_key=f"page-{index}")
        assert response.status_code == 201
        uploaded.append(response.json()["id"])

    collected: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, Any] = {"limit": 2}
        if cursor is not None:
            params["cursor"] = cursor
        page = api_client.get("/v1/traces", params=params, headers=_auth(tenant_a)).json()
        collected.extend(item["id"] for item in page["items"])
        pages += 1
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert pages == 3
    assert collected == list(reversed(uploaded))

    oldest_first: list[str] = []
    cursor = None
    while True:
        params = {"limit": 3, "order": "oldest"}
        if cursor is not None:
            params["cursor"] = cursor
        page = api_client.get("/v1/traces", params=params, headers=_auth(tenant_a)).json()
        oldest_first.extend(item["id"] for item in page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert oldest_first == uploaded

    by_status = api_client.get(
        "/v1/traces", params={"status": "error"}, headers=_auth(tenant_a)
    ).json()
    assert [item["id"] for item in by_status["items"]] == [uploaded[4]]

    by_agent = api_client.get(
        "/v1/traces", params={"agent": "other-agent"}, headers=_auth(tenant_a)
    ).json()
    assert [item["id"] for item in by_agent["items"]] == [uploaded[0]]

    no_match = api_client.get(
        "/v1/traces", params={"agent": "nobody"}, headers=_auth(tenant_a)
    ).json()
    assert no_match["items"] == []

    bad_cursor = api_client.get("/v1/traces", params={"cursor": "!!!"}, headers=_auth(tenant_a))
    assert bad_cursor.status_code == 400
    assert bad_cursor.json()["type"] == "urn:blackvariant:problem:invalid-cursor"

    assert (
        api_client.get("/v1/traces", params={"limit": 0}, headers=_auth(tenant_a)).status_code
        == 422
    )
    assert (
        api_client.get("/v1/traces", params={"limit": 101}, headers=_auth(tenant_a)).status_code
        == 422
    )


def test_unknown_and_malformed_trace_ids(api_client: TestClient, tenant_a: SeededProject) -> None:
    missing = api_client.get(f"/v1/traces/{uuid.uuid4()}", headers=_auth(tenant_a))
    assert missing.status_code == 404
    assert missing.json()["type"] == "urn:blackvariant:problem:trace-not-found"

    malformed = api_client.get("/v1/traces/not-a-uuid", headers=_auth(tenant_a))
    assert malformed.status_code == 422
    assert malformed.headers["content-type"].startswith("application/problem+json")


def test_key_listing_never_exposes_secrets(api_client: TestClient, tenant_a: SeededProject) -> None:
    response = api_client.get("/v1/api-keys", headers=_auth(tenant_a))
    assert response.status_code == 200
    text = response.text
    assert tenant_a.api_key not in text
    item = response.json()["items"][0]
    assert item["key_prefix"] == tenant_a.api_key[:12]
    assert "key_hash" not in item
    assert "key" not in item


def test_revoking_unknown_key_returns_404(api_client: TestClient, tenant_a: SeededProject) -> None:
    response = api_client.delete(f"/v1/api-keys/{uuid.uuid4()}", headers=_auth(tenant_a))
    assert response.status_code == 404
    assert response.json()["title"] == "API Key Not Found"


def test_openapi_documents_v1(api_client: TestClient) -> None:
    spec = api_client.get("/v1/openapi.json")
    assert spec.status_code == 200
    paths = spec.json()["paths"]
    assert "/v1/traces" in paths
    assert "/v1/traces/{trace_id}" in paths
    assert "/v1/api-keys" in paths
    post_body = paths["/v1/traces"]["post"]["requestBody"]
    assert post_body["content"]["application/json"]["schema"]
