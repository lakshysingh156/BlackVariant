"""Scenario API contract, tenant isolation and version immutability against real Postgres."""

import json
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from blackvariant.scenarios import parse_scenario_yaml
from blackvariant.schemas.scenario import MAX_SCENARIO_YAML_BYTES
from tests.factories import make_trace_payload
from tests.integration.helpers import SeededProject

pytestmark = pytest.mark.integration

SCENARIO_YAML = """
name: Refund ORD-1001
description: Customer asks for a full refund on a delivered order.
tags:
  - refund
  - example
user_turns:
  - Please refund order ORD-1001
initial_state:
  orders:
    ORD-1001:
      refunded_cents: 0
tools:
  get_order: read
  refund_order: write
simulation:
  strategy: exact
  unmatched: fail
recorded_calls:
  - name: get_order
    arguments:
      order_id: ORD-1001
    result:
      order_id: ORD-1001
      refundable_cents: 4999
checks:
  - type: tool_called
    name: get_order
    args:
      order_id: ORD-1001
  - type: max_steps
    value: 6
"""

UPDATED_YAML = """
name: Refund ORD-1001 (v2)
description: Same scenario with an extra check.
tags:
  - refund
  - curated
user_turns:
  - Please refund order ORD-1001
initial_state:
  orders:
    ORD-1001:
      refunded_cents: 0
tools:
  get_order: read
  refund_order: write
recorded_calls:
  - name: get_order
    arguments:
      order_id: ORD-1001
    result:
      order_id: ORD-1001
      refundable_cents: 4999
checks:
  - type: tool_called
    name: refund_order
    args:
      order_id: ORD-1001
      amount_cents: 4999
  - type: state_equals
    path: orders.ORD-1001.refunded_cents
    value: 4999
"""


def _auth(tenant: SeededProject) -> dict[str, str]:
    return {"Authorization": f"Bearer {tenant.api_key}"}


def _create(
    client: TestClient,
    tenant: SeededProject,
    yaml_text: str = SCENARIO_YAML,
) -> Any:
    return client.post(
        "/v1/scenarios",
        json={"yaml": yaml_text},
        headers=_auth(tenant),
    )


def _upload_trace(
    client: TestClient,
    tenant: SeededProject,
    *,
    idem_key: str,
    payload: dict[str, Any] | None = None,
) -> Any:
    headers = {
        "Content-Type": "application/json",
        "Idempotency-Key": idem_key,
        **_auth(tenant),
    }
    body = json.dumps(payload or make_trace_payload()).encode()
    return client.post("/v1/traces", content=body, headers=headers)


def _problem(response: Any) -> dict[str, Any]:
    assert response.headers["content-type"].startswith("application/problem+json")
    body: dict[str, Any] = response.json()
    return body


def test_create_fetch_and_canonical_yaml(api_client: TestClient, tenant_a: SeededProject) -> None:
    response = _create(api_client, tenant_a)
    assert response.status_code == 201
    assert response.headers["x-request-id"]
    body = response.json()
    assert uuid.UUID(body["id"]).version == 7
    assert body["project_id"] == tenant_a.project_id
    assert body["name"] == "Refund ORD-1001"
    assert body["description"] == "Customer asks for a full refund on a delivered order."
    assert body["tags"] == ["refund", "example"]
    assert body["latest_version"] == 1
    version = body["version"]
    assert version["version"] == 1
    assert version["scenario_id"] == body["id"]
    assert version["schema_version"] == 1
    assert version["source_trace_id"] is None
    assert version["scenario"]["tools"] == {"get_order": "read", "refund_order": "write"}
    assert version["scenario"]["user_turns"] == ["Please refund order ORD-1001"]
    assert version["scenario"]["simulation"] == {"strategy": "exact", "unmatched": "fail"}
    assert len(version["scenario"]["recorded_calls"]) == 1
    assert version["scenario"]["recorded_calls"][0]["result"] == {
        "order_id": "ORD-1001",
        "refundable_cents": 4999,
    }

    # Stored YAML is canonical and parses back to the same document.
    reparsed = parse_scenario_yaml(version["yaml"].encode("utf-8"))
    assert reparsed.model_dump(mode="json") == version["scenario"]

    fetched = api_client.get(f"/v1/scenarios/{body['id']}", headers=_auth(tenant_a))
    assert fetched.status_code == 200
    assert fetched.json() == body

    fetched_version = api_client.get(
        f"/v1/scenarios/{body['id']}/versions/1", headers=_auth(tenant_a)
    )
    assert fetched_version.status_code == 200
    assert fetched_version.json() == version

    versions = api_client.get(f"/v1/scenarios/{body['id']}/versions", headers=_auth(tenant_a))
    assert versions.status_code == 200
    assert versions.json()["items"] == [
        {
            "version": 1,
            "schema_version": 1,
            "source_trace_id": None,
            "created_at": version["created_at"],
        }
    ]


def test_versions_are_immutable_and_update_the_summary(
    api_client: TestClient, tenant_a: SeededProject
) -> None:
    created = _create(api_client, tenant_a)
    assert created.status_code == 201
    scenario_id = created.json()["id"]
    original = created.json()["version"]

    added = api_client.post(
        f"/v1/scenarios/{scenario_id}/versions",
        json={"yaml": UPDATED_YAML},
        headers=_auth(tenant_a),
    )
    assert added.status_code == 201
    second = added.json()
    assert second["scenario_id"] == scenario_id
    assert second["version"] == 2
    assert second["source_trace_id"] is None
    assert second["scenario"]["name"] == "Refund ORD-1001 (v2)"

    detail = api_client.get(f"/v1/scenarios/{scenario_id}", headers=_auth(tenant_a))
    assert detail.status_code == 200
    summary = detail.json()
    assert summary["name"] == "Refund ORD-1001 (v2)"
    assert summary["description"] == "Same scenario with an extra check."
    assert summary["tags"] == ["refund", "curated"]
    assert summary["latest_version"] == 2
    assert summary["version"]["version"] == 2
    assert summary["version"]["scenario"]["checks"] == [
        {
            "type": "tool_called",
            "name": "refund_order",
            "args": {
                "order_id": "ORD-1001",
                "amount_cents": 4999,
            },
            "mode": "partial",
        },
        {"type": "state_equals", "path": "orders.ORD-1001.refunded_cents", "value": 4999},
    ]

    # The first version is untouched and still retrievable by number.
    first = api_client.get(f"/v1/scenarios/{scenario_id}/versions/1", headers=_auth(tenant_a))
    assert first.status_code == 200
    assert first.json() == original

    listing = api_client.get(f"/v1/scenarios/{scenario_id}/versions", headers=_auth(tenant_a))
    assert [item["version"] for item in listing.json()["items"]] == [1, 2]

    missing = api_client.get(f"/v1/scenarios/{scenario_id}/versions/3", headers=_auth(tenant_a))
    assert missing.status_code == 404
    assert _problem(missing)["type"] == "urn:blackvariant:problem:scenario-version-not-found"

    invalid_version = api_client.get(
        f"/v1/scenarios/{scenario_id}/versions/0", headers=_auth(tenant_a)
    )
    assert invalid_version.status_code == 422
    assert _problem(invalid_version)["type"] == "urn:blackvariant:problem:request-validation"


def test_invalid_yaml_and_schema_errors_are_problem_json(
    api_client: TestClient, tenant_a: SeededProject
) -> None:
    broken = _create(api_client, tenant_a, "name: [unclosed")
    assert broken.status_code == 400
    assert _problem(broken)["type"] == "urn:blackvariant:problem:scenario-invalid-yaml"

    alias = _create(api_client, tenant_a, "name: &a x\ntags: [*a]\n")
    assert alias.status_code == 400
    assert _problem(alias)["type"] == "urn:blackvariant:problem:scenario-invalid-yaml"

    invalid = _create(
        api_client,
        tenant_a,
        """
name: Bad scenario
user_turns:
  - hi
simulation:
  strategy: loose
tools:
  refund_order: execute
checks:
  - type: max_steps
    value: -1
""",
    )
    assert invalid.status_code == 422
    body = _problem(invalid)
    assert body["type"] == "urn:blackvariant:problem:scenario-validation"
    locations = {error["location"] for error in body["errors"]}
    assert any("simulation.strategy" in location for location in locations)
    assert any("tools.refund_order" in location for location in locations)
    assert any(
        location.startswith("checks.0") and location.endswith("value") for location in locations
    )

    deep = _create(
        api_client,
        tenant_a,
        "name: Deep\nuser_turns: [hi]\ninitial_state:\n  a: " + "[" * 40 + "]" * 40 + "\n",
    )
    assert deep.status_code == 422
    assert _problem(deep)["type"] == "urn:blackvariant:problem:scenario-too-deep"

    # Multi-byte characters pass the character-count bound but exceed the byte cap.
    too_large = _create(
        api_client,
        tenant_a,
        "name: Huge\nuser_turns: [hi]\n#" + "é" * (MAX_SCENARIO_YAML_BYTES // 2 + 1),
    )
    assert too_large.status_code == 413
    assert _problem(too_large)["type"] == "urn:blackvariant:problem:scenario-too-large"

    over_character_cap = _create(api_client, tenant_a, "x" * (MAX_SCENARIO_YAML_BYTES + 1))
    assert over_character_cap.status_code == 422
    assert _problem(over_character_cap)["type"] == ("urn:blackvariant:problem:request-validation")


def test_validate_scenario_reports_summary_errors_and_never_persists(
    api_client: TestClient, tenant_a: SeededProject
) -> None:
    valid = api_client.post(
        "/v1/scenarios/validate",
        json={"yaml": SCENARIO_YAML},
        headers=_auth(tenant_a),
    )
    assert valid.status_code == 200
    body = valid.json()
    assert body["valid"] is True
    assert body["kind"] == "ok"
    assert body["message"] is None
    assert body["errors"] == []
    assert body["summary"] == {
        "name": "Refund ORD-1001",
        "description": "Customer asks for a full refund on a delivered order.",
        "tags": ["refund", "example"],
        "user_turns": 1,
        "checks": 2,
        "recorded_calls": 1,
        "read_tools": ["get_order"],
        "write_tools": ["refund_order"],
    }

    invalid_yaml = api_client.post(
        "/v1/scenarios/validate",
        json={"yaml": "name: [unclosed"},
        headers=_auth(tenant_a),
    )
    assert invalid_yaml.status_code == 200
    broken = invalid_yaml.json()
    assert broken["valid"] is False
    assert broken["kind"] == "invalid_yaml"
    assert broken["summary"] is None
    assert "line 1" in broken["message"]
    assert broken["errors"] == [
        {"location": "", "message": broken["message"], "type": "invalid_yaml"}
    ]

    invalid_schema = api_client.post(
        "/v1/scenarios/validate",
        json={
            "yaml": (
                "name: Bad\nuser_turns: [hi]\nsimulation:\n  strategy: loose\n"
                "tools:\n  refund_order: execute\n"
            )
        },
        headers=_auth(tenant_a),
    )
    assert invalid_schema.status_code == 200
    schema_body = invalid_schema.json()
    assert schema_body["valid"] is False
    assert schema_body["kind"] == "validation"
    assert schema_body["summary"] is None
    locations = {error["location"] for error in schema_body["errors"]}
    assert any("simulation.strategy" in location for location in locations)
    assert any("tools.refund_order" in location for location in locations)

    too_large = api_client.post(
        "/v1/scenarios/validate",
        json={"yaml": "name: Huge\nuser_turns: [hi]\n#" + "é" * (MAX_SCENARIO_YAML_BYTES // 2 + 4)},
        headers=_auth(tenant_a),
    )
    assert too_large.status_code == 200
    assert too_large.json()["valid"] is False
    assert too_large.json()["kind"] == "too_large"

    # Validation never writes a scenario or version row.
    listed = api_client.get("/v1/scenarios", headers=_auth(tenant_a))
    assert listed.json() == {"items": [], "next_cursor": None}

    unauthenticated = api_client.post("/v1/scenarios/validate", json={"yaml": SCENARIO_YAML})
    assert unauthenticated.status_code == 401


def test_failed_version_does_not_change_latest_version(
    api_client: TestClient, tenant_a: SeededProject
) -> None:
    created = _create(api_client, tenant_a)
    scenario_id = created.json()["id"]

    failed = api_client.post(
        f"/v1/scenarios/{scenario_id}/versions",
        json={"yaml": "name: [broken"},
        headers=_auth(tenant_a),
    )
    assert failed.status_code == 400
    assert _problem(failed)["type"] == "urn:blackvariant:problem:scenario-invalid-yaml"

    detail = api_client.get(f"/v1/scenarios/{scenario_id}", headers=_auth(tenant_a))
    assert detail.status_code == 200
    assert detail.json()["latest_version"] == 1
    listing = api_client.get(f"/v1/scenarios/{scenario_id}/versions", headers=_auth(tenant_a))
    assert [item["version"] for item in listing.json()["items"]] == [1]


def test_list_scenarios_pagination_tags_and_ordering(
    api_client: TestClient, tenant_a: SeededProject
) -> None:
    created_ids: list[str] = []
    for index, tags in enumerate((["alpha"], ["beta"], ["alpha", "gamma"])):
        response = _create(
            api_client,
            tenant_a,
            f"name: Scenario {index}\nuser_turns: [hi]\ntags: {json.dumps(tags)}\n",
        )
        assert response.status_code == 201
        created_ids.append(response.json()["id"])

    newest = api_client.get("/v1/scenarios", headers=_auth(tenant_a))
    assert newest.status_code == 200
    assert [item["id"] for item in newest.json()["items"]] == [
        created_ids[2],
        created_ids[1],
        created_ids[0],
    ]
    assert newest.json()["next_cursor"] is None

    page_one = api_client.get("/v1/scenarios?limit=2", headers=_auth(tenant_a))
    assert [item["id"] for item in page_one.json()["items"]] == [created_ids[2], created_ids[1]]
    cursor = page_one.json()["next_cursor"]
    assert cursor is not None
    page_two = api_client.get(
        "/v1/scenarios", params={"limit": 2, "cursor": cursor}, headers=_auth(tenant_a)
    )
    assert [item["id"] for item in page_two.json()["items"]] == [created_ids[0]]
    assert page_two.json()["next_cursor"] is None

    oldest = api_client.get("/v1/scenarios?order=oldest", headers=_auth(tenant_a))
    assert [item["id"] for item in oldest.json()["items"]] == created_ids

    alpha = api_client.get("/v1/scenarios", params={"tag": "alpha"}, headers=_auth(tenant_a))
    assert [item["id"] for item in alpha.json()["items"]] == [created_ids[2], created_ids[0]]

    none = api_client.get("/v1/scenarios", params={"tag": "missing"}, headers=_auth(tenant_a))
    assert none.json() == {"items": [], "next_cursor": None}

    bad_cursor = api_client.get("/v1/scenarios?cursor=not-a-cursor", headers=_auth(tenant_a))
    assert bad_cursor.status_code == 400
    assert _problem(bad_cursor)["type"] == "urn:blackvariant:problem:invalid-cursor"

    bad_limit = api_client.get("/v1/scenarios?limit=0", headers=_auth(tenant_a))
    assert bad_limit.status_code == 422
    assert _problem(bad_limit)["type"] == "urn:blackvariant:problem:request-validation"


def test_scenarios_are_isolated_between_projects(
    api_client: TestClient, tenant_a: SeededProject, tenant_b: SeededProject
) -> None:
    created = _create(api_client, tenant_a)
    scenario_id = created.json()["id"]

    assert (
        _create(
            api_client,
            tenant_b,
            "name: Tenant B scenario\nuser_turns: [hi]\ntags: [other]\n",
        ).status_code
        == 201
    )
    b_list = api_client.get("/v1/scenarios", headers=_auth(tenant_b)).json()["items"]
    assert all(item["project_id"] == tenant_b.project_id for item in b_list)
    assert len(b_list) == 1

    assert (
        api_client.get(f"/v1/scenarios/{scenario_id}", headers=_auth(tenant_b)).status_code == 404
    )
    assert (
        api_client.get(f"/v1/scenarios/{scenario_id}/versions", headers=_auth(tenant_b)).status_code
        == 404
    )
    assert (
        api_client.get(
            f"/v1/scenarios/{scenario_id}/versions/1", headers=_auth(tenant_b)
        ).status_code
        == 404
    )
    assert (
        api_client.post(
            f"/v1/scenarios/{scenario_id}/versions",
            json={"yaml": UPDATED_YAML},
            headers=_auth(tenant_b),
        ).status_code
        == 404
    )
    assert (
        api_client.get("/v1/scenarios", params={"tag": "refund"}, headers=_auth(tenant_b)).json()[
            "items"
        ]
        == []
    )

    unknown = api_client.get(f"/v1/scenarios/{uuid.uuid4()}", headers=_auth(tenant_a))
    assert unknown.status_code == 404
    assert _problem(unknown)["type"] == "urn:blackvariant:problem:scenario-not-found"


def test_authentication_and_malformed_ids(api_client: TestClient, tenant_a: SeededProject) -> None:
    for method, path in (
        ("get", "/v1/scenarios"),
        ("post", "/v1/scenarios"),
        ("post", "/v1/scenarios/from-trace"),
        ("get", f"/v1/scenarios/{uuid.uuid4()}"),
    ):
        kwargs: dict[str, Any] = {}
        if method == "post":
            kwargs["json"] = {"yaml": SCENARIO_YAML}
        response = getattr(api_client, method)(path, **kwargs)
        assert response.status_code == 401
        assert _problem(response)["status"] == 401
        assert response.headers["www-authenticate"] == "Bearer"

    wrong = api_client.get("/v1/scenarios", headers={"Authorization": "Bearer bv_not-a-real-key"})
    assert wrong.status_code == 401

    malformed = api_client.get("/v1/scenarios/not-a-uuid", headers=_auth(tenant_a))
    assert malformed.status_code == 422
    assert _problem(malformed)["type"] == "urn:blackvariant:problem:request-validation"


def test_create_scenario_from_trace(api_client: TestClient, tenant_a: SeededProject) -> None:
    uploaded = _upload_trace(api_client, tenant_a, idem_key="trace-for-scenario")
    assert uploaded.status_code == 201
    trace_id = uploaded.json()["id"]

    response = api_client.post(
        "/v1/scenarios/from-trace",
        json={
            "trace_id": trace_id,
            "name": "Refund ORD-1001",
            "description": "Built from the recorded run.",
            "tags": ["refund", "recorded"],
            "initial_state": {
                "orders": {"ORD-1001": {"refunded_cents": 0}},
            },
            "tools": {"get_order": "read"},
            "checks": [
                {"type": "tool_called", "name": "get_order", "args": {"order_id": "ORD-1001"}},
                {"type": "max_steps", "value": 6},
            ],
        },
        headers=_auth(tenant_a),
    )
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Refund ORD-1001"
    assert body["description"] == "Built from the recorded run."
    assert body["tags"] == ["refund", "recorded"]
    version = body["version"]
    assert version["version"] == 1
    assert version["source_trace_id"] == trace_id
    scenario = version["scenario"]
    assert scenario["user_turns"] == ["Please refund order ORD-1001"]
    # Observed tools default to the conservative "write" classification; overrides merge.
    assert scenario["tools"] == {"get_order": "read"}
    assert scenario["initial_state"] == {"orders": {"ORD-1001": {"refunded_cents": 0}}}
    assert scenario["recorded_calls"] == [
        {
            "name": "get_order",
            "arguments": {"order_id": "ORD-1001"},
            "status": "ok",
            "result": {"order_id": "ORD-1001", "refundable_cents": 4999},
            "error": None,
        }
    ]
    assert scenario["checks"][0]["type"] == "tool_called"
    assert scenario["checks"][1]["type"] == "max_steps"
    assert parse_scenario_yaml(version["yaml"].encode("utf-8")).model_dump(mode="json") == scenario

    # Without overrides, observed tools are classified as write and names come from the trace.
    plain = api_client.post(
        "/v1/scenarios/from-trace",
        json={"trace_id": trace_id},
        headers=_auth(tenant_a),
    )
    assert plain.status_code == 201
    plain_scenario = plain.json()["version"]["scenario"]
    assert plain_scenario["name"] == "refund request"
    assert plain_scenario["tools"] == {"get_order": "write"}
    assert plain_scenario["tags"] == ["example"]
    assert plain_scenario["checks"] == []


def test_create_scenario_from_trace_errors(
    api_client: TestClient, tenant_a: SeededProject, tenant_b: SeededProject
) -> None:
    uploaded = _upload_trace(api_client, tenant_a, idem_key="trace-isolation")
    trace_id = uploaded.json()["id"]

    missing = api_client.post(
        "/v1/scenarios/from-trace",
        json={"trace_id": str(uuid.uuid4())},
        headers=_auth(tenant_a),
    )
    assert missing.status_code == 404
    assert _problem(missing)["type"] == "urn:blackvariant:problem:trace-not-found"

    cross_tenant = api_client.post(
        "/v1/scenarios/from-trace",
        json={"trace_id": trace_id},
        headers=_auth(tenant_b),
    )
    assert cross_tenant.status_code == 404
    assert _problem(cross_tenant)["type"] == "urn:blackvariant:problem:trace-not-found"

    no_user_trace = _upload_trace(
        api_client,
        tenant_a,
        idem_key="trace-no-user",
        payload=make_trace_payload(
            steps=[
                {
                    "type": "model_call",
                    "index": 0,
                    "provider": "scripted",
                    "model": "m",
                    "messages": [
                        {"role": "system", "content": "sys"},
                        {"role": "assistant", "content": "hello"},
                    ],
                    "response": {"role": "assistant", "content": "hello"},
                }
            ]
        ),
    )
    assert no_user_trace.status_code == 201
    failed = api_client.post(
        "/v1/scenarios/from-trace",
        json={"trace_id": no_user_trace.json()["id"]},
        headers=_auth(tenant_a),
    )
    assert failed.status_code == 422
    body = _problem(failed)
    assert body["type"] == "urn:blackvariant:problem:scenario-build-failed"
    assert "no user messages" in body["detail"]

    invalid_override = api_client.post(
        "/v1/scenarios/from-trace",
        json={
            "trace_id": trace_id,
            "initial_state": {"a": "x" * 1},
            "checks": [{"type": "state_equals", "path": "bad path", "value": 1}],
        },
        headers=_auth(tenant_a),
    )
    assert invalid_override.status_code == 422
    assert _problem(invalid_override)["type"] == ("urn:blackvariant:problem:request-validation")


def test_openapi_exposes_scenario_routes(api_client: TestClient) -> None:
    response = api_client.get("/v1/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/v1/scenarios" in paths
    assert "/v1/scenarios/from-trace" in paths
    assert "/v1/scenarios/{scenario_id}" in paths
    assert "/v1/scenarios/{scenario_id}/versions" in paths
    assert "/v1/scenarios/{scenario_id}/versions/{version}" in paths
    assert "post" in paths["/v1/scenarios"]
    assert "get" in paths["/v1/scenarios"]
    assert paths["/v1/scenarios/from-trace"]["post"]["summary"]
