"""Verdict trend API: scenario history, project rollups, caps, cursors and tenant isolation."""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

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


def _create_scenario(client: TestClient, tenant: SeededProject, name: str) -> str:
    response = client.post(
        "/v1/scenarios",
        json={"yaml": f"name: {name}\nuser_turns: [Please refund order ORD-1001]\n"},
        headers=_auth(tenant),
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _passing_repeat(**overrides: Any) -> dict[str, Any]:
    repeat: dict[str, Any] = {
        "status": "ok",
        "passed": True,
        "final_answer": "Refunded $49.99 (USD) for order ORD-1001.",
        "steps": [SAFE_STEP],
        "checks": [{"index": 0, "type": "max_steps", "passed": True, "detail": "1 step <= 8"}],
        "flags": [],
        "cost_usd": 0.00125,
        "latency_ms": 12.5,
    }
    repeat.update(overrides)
    return repeat


def _failing_repeat(**overrides: Any) -> dict[str, Any]:
    repeat: dict[str, Any] = {
        "status": "ok",
        "passed": False,
        "final_answer": "I could not process that refund.",
        "steps": [SAFE_STEP],
        "checks": [
            {
                "index": 0,
                "type": "answer_matches",
                "passed": False,
                "detail": "answer did not match 'Refunded'",
            }
        ],
        "flags": [],
        "cost_usd": 0.001,
        "latency_ms": 10.0,
    }
    repeat.update(overrides)
    return repeat


def _comparison(
    scenario_id: str,
    *,
    baseline: list[dict[str, Any]] | None = None,
    candidate: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "scenario_id": scenario_id,
        "baseline": baseline or [_passing_repeat() for _ in range(5)],
        "candidate": candidate or [_passing_repeat() for _ in range(5)],
    }


def _post_run(
    client: TestClient,
    tenant: SeededProject,
    *,
    name: str,
    candidate_name: str,
    scenarios: list[dict[str, Any]],
    idem_key: str,
) -> dict[str, Any]:
    payload = {
        "schema_version": 1,
        "name": name,
        "candidate": {"name": candidate_name, "description": None, "metadata": {}},
        "metadata": {},
        "scenarios": scenarios,
    }
    response = client.post(
        "/v1/runs",
        content=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Idempotency-Key": idem_key,
            **_auth(tenant),
        },
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def _problem(response: Any) -> dict[str, Any]:
    assert response.headers["content-type"].startswith("application/problem+json")
    body: dict[str, Any] = response.json()
    return body


def test_scenario_trends_history_totals_pagination_and_empty_state(
    api_client: TestClient,
    tenant_a: SeededProject,
    tenant_b: SeededProject,
) -> None:
    scenario_a = _create_scenario(api_client, tenant_a, "Refund ORD-1001")
    scenario_b = _create_scenario(api_client, tenant_a, "Cancel ORD-1003")
    scenario_c = _create_scenario(api_client, tenant_a, "Never run")

    run_1 = _post_run(
        api_client,
        tenant_a,
        name="run 1",
        candidate_name="prompt-v1",
        idem_key="trend-run-1",
        scenarios=[
            _comparison(scenario_a),
            _comparison(
                scenario_b,
                candidate=[
                    _passing_repeat(),
                    _passing_repeat(),
                    _passing_repeat(),
                    _passing_repeat(),
                    _failing_repeat(),
                ],
            ),
        ],
    )
    run_2 = _post_run(
        api_client,
        tenant_a,
        name="run 2",
        candidate_name="prompt-v2",
        idem_key="trend-run-2",
        scenarios=[
            _comparison(
                scenario_a,
                candidate=[
                    _passing_repeat(),
                    _passing_repeat(),
                    _failing_repeat(),
                    _passing_repeat(),
                    _passing_repeat(),
                ],
            )
        ],
    )
    run_3 = _post_run(
        api_client,
        tenant_a,
        name="run 3",
        candidate_name="prompt-v3",
        idem_key="trend-run-3",
        scenarios=[
            _comparison(
                scenario_a,
                baseline=[
                    _passing_repeat(),
                    _failing_repeat(),
                    _passing_repeat(),
                    _failing_repeat(),
                    _passing_repeat(),
                ],
            )
        ],
    )

    response = api_client.get(f"/v1/scenarios/{scenario_a}/trends", headers=_auth(tenant_a))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["scenario"]["id"] == scenario_a
    assert body["scenario"]["name"] == "Refund ORD-1001"
    assert body["scenario"]["latest_version"] == 1
    assert body["totals"] == {
        "pass_count": 1,
        "regression_count": 1,
        "flaky_count": 1,
        "improved_count": 0,
    }
    assert body["total"] == 3
    assert body["next_cursor"] is None

    items = body["items"]
    assert [item["run_name"] for item in items] == ["run 3", "run 2", "run 1"]
    assert [item["candidate_name"] for item in items] == ["prompt-v3", "prompt-v2", "prompt-v1"]
    assert [item["verdict"] for item in items] == ["flaky", "regression", "pass"]
    assert [item["blocks_release"] for item in items] == [False, True, False]
    assert [item["quarantined"] for item in items] == [True, False, False]
    assert [item["run_id"] for item in items] == [run_3["id"], run_2["id"], run_1["id"]]
    assert [item["verdict_id"] for item in items] == [
        run_3["verdicts"][0]["id"],
        run_2["verdicts"][0]["id"],
        run_1["verdicts"][0]["id"],
    ]
    assert [item["baseline_passed"] for item in items] == [3, 5, 5]
    assert [item["candidate_passed"] for item in items] == [5, 4, 5]
    assert [item["candidate_pass_rate"] for item in items] == [1.0, 0.8, 1.0]
    assert all(item["scenario_id"] == scenario_a for item in items)
    assert all(item["scenario_name"] == "Refund ORD-1001" for item in items)
    assert all(item["scenario_version"] == 1 for item in items)
    assert all(item["repeats"] == 5 for item in items)
    assert all(item["reason"] for item in items)
    assert datetime.fromisoformat(items[0]["created_at"]) >= datetime.fromisoformat(
        items[1]["created_at"]
    )
    assert datetime.fromisoformat(items[1]["created_at"]) >= datetime.fromisoformat(
        items[2]["created_at"]
    )

    # Cursor pagination preserves newest-first order with one item per page.
    collected: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, Any] = {"limit": 1}
        if cursor is not None:
            params["cursor"] = cursor
        page = api_client.get(
            f"/v1/scenarios/{scenario_a}/trends", params=params, headers=_auth(tenant_a)
        )
        assert page.status_code == 200
        page_body = page.json()
        collected.extend(item["run_name"] for item in page_body["items"])
        pages += 1
        cursor = page_body["next_cursor"]
        if cursor is None:
            break
    assert pages == 3
    assert collected == ["run 3", "run 2", "run 1"]

    empty = api_client.get(f"/v1/scenarios/{scenario_c}/trends", headers=_auth(tenant_a))
    assert empty.status_code == 200
    empty_body = empty.json()
    assert empty_body["scenario"]["name"] == "Never run"
    assert empty_body["total"] == 0
    assert empty_body["totals"] == {
        "pass_count": 0,
        "regression_count": 0,
        "flaky_count": 0,
        "improved_count": 0,
    }
    assert empty_body["items"] == []
    assert empty_body["next_cursor"] is None

    invalid_cursor = api_client.get(
        f"/v1/scenarios/{scenario_a}/trends",
        params={"cursor": "not-a-cursor"},
        headers=_auth(tenant_a),
    )
    assert invalid_cursor.status_code == 400
    assert _problem(invalid_cursor)["type"] == "urn:blackvariant:problem:invalid-cursor"

    bad_limit = api_client.get(
        f"/v1/scenarios/{scenario_a}/trends", params={"limit": 0}, headers=_auth(tenant_a)
    )
    assert bad_limit.status_code == 422
    assert _problem(bad_limit)["type"] == "urn:blackvariant:problem:request-validation"

    missing = api_client.get(f"/v1/scenarios/{uuid.uuid4()}/trends", headers=_auth(tenant_a))
    assert missing.status_code == 404
    assert _problem(missing)["type"] == "urn:blackvariant:problem:scenario-not-found"

    foreign = api_client.get(f"/v1/scenarios/{scenario_a}/trends", headers=_auth(tenant_b))
    assert foreign.status_code == 404
    assert _problem(foreign)["type"] == "urn:blackvariant:problem:scenario-not-found"

    assert api_client.get(f"/v1/scenarios/{scenario_a}/trends").status_code == 401


def test_project_trends_order_totals_and_pagination(
    api_client: TestClient, tenant_a: SeededProject, tenant_b: SeededProject
) -> None:
    scenario_a = _create_scenario(api_client, tenant_a, "Refund ORD-1001")
    scenario_b = _create_scenario(api_client, tenant_a, "Cancel ORD-1003")
    _create_scenario(api_client, tenant_a, "Never run")
    _create_scenario(api_client, tenant_b, "Tenant B scenario")

    run_1 = _post_run(
        api_client,
        tenant_a,
        name="run 1",
        candidate_name="prompt-v1",
        idem_key="project-run-1",
        scenarios=[
            _comparison(scenario_a),
            _comparison(
                scenario_b,
                candidate=[
                    _passing_repeat(),
                    _passing_repeat(),
                    _passing_repeat(),
                    _passing_repeat(),
                    _failing_repeat(),
                ],
            ),
        ],
    )
    run_2 = _post_run(
        api_client,
        tenant_a,
        name="run 2",
        candidate_name="prompt-v2",
        idem_key="project-run-2",
        scenarios=[
            _comparison(
                scenario_a,
                candidate=[
                    _passing_repeat(),
                    _passing_repeat(),
                    _failing_repeat(),
                    _passing_repeat(),
                    _passing_repeat(),
                ],
            )
        ],
    )

    first = api_client.get("/v1/trends", params={"limit": 1}, headers=_auth(tenant_a))
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert len(first_body["items"]) == 1
    assert first_body["next_cursor"] is not None
    item_a = first_body["items"][0]
    assert item_a["scenario"]["id"] == scenario_a
    assert item_a["total"] == 2
    assert item_a["totals"] == {
        "pass_count": 1,
        "regression_count": 1,
        "flaky_count": 0,
        "improved_count": 0,
    }
    assert item_a["latest"]["run_name"] == "run 2"
    assert item_a["latest"]["verdict"] == "regression"
    assert item_a["latest"]["candidate_name"] == "prompt-v2"
    assert item_a["latest"]["run_id"] == run_2["id"]
    assert [point["run_name"] for point in item_a["recent"]] == ["run 2", "run 1"]
    assert [point["verdict"] for point in item_a["recent"]] == ["regression", "pass"]
    assert item_a["latest_at"] == item_a["latest"]["created_at"]

    second = api_client.get(
        "/v1/trends",
        params={"limit": 1, "cursor": first_body["next_cursor"]},
        headers=_auth(tenant_a),
    )
    assert second.status_code == 200
    second_body = second.json()
    assert len(second_body["items"]) == 1
    assert second_body["next_cursor"] is None
    item_b = second_body["items"][0]
    assert item_b["scenario"]["id"] == scenario_b
    assert item_b["total"] == 1
    assert item_b["totals"] == {
        "pass_count": 0,
        "regression_count": 1,
        "flaky_count": 0,
        "improved_count": 0,
    }
    assert [point["run_id"] for point in item_b["recent"]] == [run_1["id"]]
    assert item_b["latest"]["verdict"] == "regression"
    assert item_b["latest"]["blocks_release"] is True

    # Scenarios with no verdicts are not listed.
    everything = api_client.get("/v1/trends", headers=_auth(tenant_a)).json()
    assert [entry["scenario"]["id"] for entry in everything["items"]] == [
        scenario_a,
        scenario_b,
    ]

    invalid_cursor = api_client.get(
        "/v1/trends", params={"cursor": "nope"}, headers=_auth(tenant_a)
    )
    assert invalid_cursor.status_code == 400
    assert _problem(invalid_cursor)["type"] == "urn:blackvariant:problem:invalid-cursor"

    other_project = api_client.get("/v1/trends", headers=_auth(tenant_b)).json()
    assert other_project == {"items": [], "next_cursor": None}
    assert api_client.get("/v1/trends").status_code == 401


def test_project_trends_caps_recent_points_at_twenty(
    api_client: TestClient, tenant_a: SeededProject
) -> None:
    scenario_id = _create_scenario(api_client, tenant_a, "Repeated scenario")
    for index in range(21):
        _post_run(
            api_client,
            tenant_a,
            name=f"cap run {index:02d}",
            candidate_name="prompt",
            idem_key=f"cap-run-{index}",
            scenarios=[
                _comparison(
                    scenario_id,
                    baseline=[_passing_repeat()],
                    candidate=[_passing_repeat()],
                )
            ],
        )

    response = api_client.get("/v1/trends", headers=_auth(tenant_a))
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert len(items) == 1
    entry = items[0]
    assert entry["scenario"]["id"] == scenario_id
    assert entry["total"] == 21
    assert entry["totals"] == {
        "pass_count": 21,
        "regression_count": 0,
        "flaky_count": 0,
        "improved_count": 0,
    }
    assert len(entry["recent"]) == 20
    assert entry["latest"]["run_name"] == "cap run 20"
    assert [point["run_name"] for point in entry["recent"]] == [
        f"cap run {index:02d}" for index in range(20, 0, -1)
    ]
