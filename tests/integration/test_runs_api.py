"""Run upload API: verdict persistence, idempotency, pagination and tenant isolation."""

import asyncio
import csv
import io
import json
import uuid
from datetime import UTC, datetime
from typing import Any

import asyncpg
import pytest
from fastapi.testclient import TestClient

from blackvariant.schemas.run import MAX_RUN_BYTES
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
    scenario_id = str(response.json()["id"])
    return scenario_id


def _passing_repeat(**overrides: Any) -> dict[str, Any]:
    repeat: dict[str, Any] = {
        "status": "ok",
        "passed": True,
        "final_answer": "Refunded $49.99 (USD) for order ORD-1001.",
        "steps": [SAFE_STEP],
        "checks": [
            {
                "index": 0,
                "type": "max_steps",
                "passed": True,
                "detail": "1 step <= 8",
            }
        ],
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
        "flags": [
            {
                "tool": "refund_order",
                "arguments": {"order_id": "ORD-1001"},
                "reason": "unmatched tool call",
                "policy": "flag",
            }
        ],
        "cost_usd": 0.001,
        "latency_ms": 10.0,
    }
    repeat.update(overrides)
    return repeat


def _error_repeat(**overrides: Any) -> dict[str, Any]:
    repeat: dict[str, Any] = {
        "status": "error",
        "passed": False,
        "error": "UnmatchedToolCallError: no recorded call for refund_order",
        "steps": [],
        "checks": [],
        "flags": [],
    }
    repeat.update(overrides)
    return repeat


def _comparison(
    scenario_id: str,
    *,
    baseline: list[dict[str, Any]] | None = None,
    candidate: list[dict[str, Any]] | None = None,
    scenario_version: int | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "scenario_id": scenario_id,
        "baseline": baseline or [_passing_repeat() for _ in range(5)],
        "candidate": candidate or [_passing_repeat() for _ in range(5)],
    }
    if scenario_version is not None:
        payload["scenario_version"] = scenario_version
    return payload


def _run_payload(
    scenarios: list[dict[str, Any]],
    **overrides: Any,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": 1,
        "name": "PR 42 refund prompt",
        "candidate": {
            "name": "prompt-v2",
            "description": "Tighter refund policy prompt",
            "metadata": {"commit": "abc123"},
        },
        "metadata": {"branch": "feature/refund", "pr": 42},
        "scenarios": scenarios,
    }
    payload.update(overrides)
    return payload


def _post_run(
    client: TestClient,
    tenant: SeededProject,
    *,
    payload: dict[str, Any] | None,
    raw: bytes | None = None,
    idem_key: str | None = "run-1",
) -> Any:
    headers = {**_auth(tenant)}
    if idem_key is not None:
        headers["Idempotency-Key"] = idem_key
    if raw is None:
        raw = json.dumps(payload).encode()
    return client.post(
        "/v1/runs",
        content=raw,
        headers={"Content-Type": "application/json", **headers},
    )


def _problem(response: Any) -> dict[str, Any]:
    assert response.headers["content-type"].startswith("application/problem+json")
    body: dict[str, Any] = response.json()
    return body


def _run_storage_counts(database_url: str, run_id: str) -> dict[str, Any]:
    async def query() -> dict[str, Any]:
        connection = await asyncpg.connect(dsn=database_url)
        try:
            run_uuid = uuid.UUID(run_id)
            failed_item = await connection.fetchrow(
                "SELECT checks, flags, error, final_answer, cost_usd, latency_ms "
                "FROM run_items WHERE run_id = $1 AND variant = 'candidate' AND NOT passed "
                "ORDER BY repeat_index LIMIT 1",
                run_uuid,
            )
            return {
                "candidates": await connection.fetchval(
                    "SELECT count(*) FROM candidates c JOIN runs r ON r.candidate_id = c.id "
                    "WHERE r.id = $1",
                    run_uuid,
                ),
                "run_items": await connection.fetchval(
                    "SELECT count(*) FROM run_items WHERE run_id = $1", run_uuid
                ),
                "steps": await connection.fetchval(
                    "SELECT count(*) FROM steps s JOIN run_items i ON i.id = s.run_item_id "
                    "WHERE i.run_id = $1",
                    run_uuid,
                ),
                "verdicts": await connection.fetchval(
                    "SELECT count(*) FROM verdicts WHERE run_id = $1", run_uuid
                ),
                "idempotency_run_id": await connection.fetchval(
                    "SELECT run_id FROM idempotency_keys WHERE key = 'run-1'"
                ),
                "failed_item": dict(failed_item) if failed_item is not None else None,
            }
        finally:
            await connection.close()

    return asyncio.run(query())


def test_upload_run_persists_steps_verdicts_and_replays_idempotently(
    api_client: TestClient, tenant_a: SeededProject, clean_database: str
) -> None:
    regression_id = _create_scenario(api_client, tenant_a, "Refund ORD-1001")
    passed_id = _create_scenario(api_client, tenant_a, "Balance ORD-1002")
    flaky_id = _create_scenario(api_client, tenant_a, "Cancel ORD-1003")
    improved_id = _create_scenario(api_client, tenant_a, "Exchange ORD-1004")

    payload = _run_payload(
        [
            # 5/5 -> 4/5 on a stable baseline: regression.
            _comparison(
                regression_id,
                candidate=[
                    _passing_repeat(),
                    _passing_repeat(),
                    _failing_repeat(),
                    _passing_repeat(),
                    _passing_repeat(),
                ],
            ),
            # 5/5 -> 5/5: pass.
            _comparison(passed_id),
            # Baseline is mixed (3/5) and candidate (5/5) is within noise: flaky.
            _comparison(
                flaky_id,
                baseline=[
                    _passing_repeat(),
                    _failing_repeat(),
                    _passing_repeat(),
                    _failing_repeat(),
                    _passing_repeat(),
                ],
            ),
            # Baseline is mixed (2/5) and candidate (5/5) exceeds noise: improved.
            _comparison(
                improved_id,
                baseline=[
                    _passing_repeat(),
                    _failing_repeat(),
                    _failing_repeat(),
                    _passing_repeat(),
                    _error_repeat(),
                ],
            ),
        ]
    )

    response = _post_run(api_client, tenant_a, payload=payload)
    assert response.status_code == 201, response.text
    assert response.headers["x-request-id"]
    body = response.json()
    assert uuid.UUID(body["id"]).version == 7
    assert body["project_id"] == tenant_a.project_id
    assert body["name"] == "PR 42 refund prompt"
    assert body["verdict"] == "regression"
    assert body["blocks_release"] is True
    assert body["scenario_count"] == 4
    assert body["repeats"] == 5
    assert body["pass_count"] == 1
    assert body["regression_count"] == 1
    assert body["flaky_count"] == 1
    assert body["improved_count"] == 1
    assert body["candidate"] == {
        "name": "prompt-v2",
        "description": "Tighter refund policy prompt",
        "metadata": {"commit": "abc123"},
    }
    assert body["metadata"] == {"branch": "feature/refund", "pr": 42}

    verdicts = body["verdicts"]
    assert [verdict["scenario_id"] for verdict in verdicts] == [
        regression_id,
        passed_id,
        flaky_id,
        improved_id,
    ]
    assert [verdict["scenario_name"] for verdict in verdicts] == [
        "Refund ORD-1001",
        "Balance ORD-1002",
        "Cancel ORD-1003",
        "Exchange ORD-1004",
    ]
    assert [verdict["verdict"] for verdict in verdicts] == [
        "regression",
        "pass",
        "flaky",
        "improved",
    ]
    assert all(verdict["scenario_version"] == 1 for verdict in verdicts)
    assert all(verdict["repeats"] == 5 for verdict in verdicts)
    assert verdicts[0]["baseline_passed"] == 5
    assert verdicts[0]["candidate_passed"] == 4
    assert verdicts[0]["candidate_pass_rate"] == 0.8
    assert verdicts[0]["flakiness_score"] == 0.0
    assert verdicts[0]["noise_margin"] == 0.0
    assert "Pass rate fell" in verdicts[0]["reason"]
    assert verdicts[2]["flakiness_score"] == 0.96
    assert verdicts[2]["noise_margin"] > 0
    assert "Quarantined" in verdicts[2]["reason"]
    assert verdicts[3]["flakiness_score"] == 0.96
    assert "pass rate rose to 5/5" in verdicts[3]["reason"]

    stored = _run_storage_counts(clean_database, body["id"])
    assert stored["candidates"] == 1
    assert stored["run_items"] == 4 * 2 * 5
    # Every repeat has one model step except the single error repeat.
    assert stored["steps"] == 4 * 2 * 5 - 1
    assert stored["verdicts"] == 4
    assert str(stored["idempotency_run_id"]) == body["id"]
    failed_item = stored["failed_item"]
    assert failed_item is not None
    assert json.loads(failed_item["checks"]) == [
        {
            "index": 0,
            "type": "answer_matches",
            "passed": False,
            "detail": "answer did not match 'Refunded'",
        }
    ]
    assert json.loads(failed_item["flags"]) == [
        {
            "tool": "refund_order",
            "arguments": {"order_id": "ORD-1001"},
            "reason": "unmatched tool call",
            "policy": "flag",
        }
    ]
    assert failed_item["error"] is None
    assert failed_item["final_answer"] == "I could not process that refund."
    assert str(failed_item["cost_usd"]) == "0.001000"
    assert failed_item["latency_ms"] == 10.0

    replay = _post_run(api_client, tenant_a, payload=payload)
    assert replay.status_code == 200
    assert replay.headers["idempotent-replayed"] == "true"
    assert replay.json() == body

    conflict_payload = _run_payload(payload["scenarios"], name="PR 42 refund prompt (edited)")
    conflict = _post_run(api_client, tenant_a, payload=conflict_payload)
    assert conflict.status_code == 409
    assert _problem(conflict)["type"] == "urn:blackvariant:problem:idempotency-conflict"

    second = _post_run(api_client, tenant_a, payload=payload, idem_key="run-2")
    assert second.status_code == 201
    assert second.headers.get("idempotent-replayed") is None
    assert second.json()["id"] != body["id"]
    assert _run_storage_counts(clean_database, body["id"])["candidates"] == 1
    assert _run_storage_counts(clean_database, second.json()["id"])["candidates"] == 1

    fetched = api_client.get(f"/v1/runs/{body['id']}", headers=_auth(tenant_a))
    assert fetched.status_code == 200
    assert fetched.json() == body


def test_scenario_versions_are_resolved_and_validated(
    api_client: TestClient, tenant_a: SeededProject
) -> None:
    scenario_id = _create_scenario(api_client, tenant_a, "Refund ORD-1001")
    updated = api_client.post(
        f"/v1/scenarios/{scenario_id}/versions",
        json={"yaml": "name: Refund ORD-1001 v2\nuser_turns: [Please refund order ORD-1001]\n"},
        headers=_auth(tenant_a),
    )
    assert updated.status_code == 201
    assert updated.json()["version"] == 2

    defaulted = _post_run(
        api_client,
        tenant_a,
        payload=_run_payload([_comparison(scenario_id)]),
        idem_key="default-version",
    )
    assert defaulted.status_code == 201, defaulted.text
    assert defaulted.json()["verdicts"][0]["scenario_version"] == 2
    assert defaulted.json()["verdicts"][0]["scenario_name"] == "Refund ORD-1001 v2"

    explicit = _post_run(
        api_client,
        tenant_a,
        payload=_run_payload([_comparison(scenario_id, scenario_version=1)]),
        idem_key="explicit-version",
    )
    assert explicit.status_code == 201, explicit.text
    assert explicit.json()["verdicts"][0]["scenario_version"] == 1

    missing_version = _post_run(
        api_client,
        tenant_a,
        payload=_run_payload([_comparison(scenario_id, scenario_version=99)]),
        idem_key="missing-version",
    )
    assert missing_version.status_code == 422
    problem = _problem(missing_version)
    assert problem["type"] == "urn:blackvariant:problem:run-scenario-not-found"
    assert problem["detail"] == (
        "The run references a scenario or version that is not available in this project."
    )


def test_runs_are_isolated_between_projects(
    api_client: TestClient, tenant_a: SeededProject, tenant_b: SeededProject
) -> None:
    scenario_a = _create_scenario(api_client, tenant_a, "Tenant A scenario")
    scenario_b = _create_scenario(api_client, tenant_b, "Tenant B scenario")

    uploaded = _post_run(
        api_client,
        tenant_a,
        payload=_run_payload([_comparison(scenario_a)]),
        idem_key="tenant-a-run",
    )
    assert uploaded.status_code == 201
    run_id = uploaded.json()["id"]

    # Tenant B cannot reference tenant A's scenario or read tenant A's run.
    foreign_scenario = _post_run(
        api_client,
        tenant_b,
        payload=_run_payload([_comparison(scenario_a)]),
        idem_key="tenant-b-foreign",
    )
    assert foreign_scenario.status_code == 422
    assert _problem(foreign_scenario)["type"] == "urn:blackvariant:problem:run-scenario-not-found"

    hidden = api_client.get(f"/v1/runs/{run_id}", headers=_auth(tenant_b))
    assert hidden.status_code == 404
    assert _problem(hidden)["type"] == "urn:blackvariant:problem:run-not-found"
    assert api_client.get("/v1/runs", headers=_auth(tenant_b)).json() == {
        "items": [],
        "next_cursor": None,
    }

    own = _post_run(
        api_client,
        tenant_b,
        payload=_run_payload([_comparison(scenario_b)], name="Tenant B run"),
        idem_key="tenant-b-run",
    )
    assert own.status_code == 201
    b_items = api_client.get("/v1/runs", headers=_auth(tenant_b)).json()["items"]
    assert [item["id"] for item in b_items] == [own.json()["id"]]
    assert b_items[0]["project_id"] == tenant_b.project_id
    a_items = api_client.get("/v1/runs", headers=_auth(tenant_a)).json()["items"]
    assert [item["id"] for item in a_items] == [run_id]

    # An idempotency key used by one project does not leak into another project.
    same_key = _post_run(
        api_client,
        tenant_b,
        payload=_run_payload([_comparison(scenario_b)], name="Tenant B replay"),
        idem_key="tenant-a-run",
    )
    assert same_key.status_code == 201
    assert same_key.json()["id"] != run_id

    unknown = api_client.get(f"/v1/runs/{uuid.uuid4()}", headers=_auth(tenant_a))
    assert unknown.status_code == 404
    assert _problem(unknown)["type"] == "urn:blackvariant:problem:run-not-found"


def test_list_runs_pagination_filters_and_detail(
    api_client: TestClient, tenant_a: SeededProject
) -> None:
    scenario_id = _create_scenario(api_client, tenant_a, "Refund ORD-1001")
    created: list[dict[str, Any]] = []
    verdicts = ["pass", "regression", "pass"]
    for index, verdict in enumerate(verdicts):
        candidate = (
            [_passing_repeat() for _ in range(5)]
            if verdict == "pass"
            else [_failing_repeat() for _ in range(5)]
        )
        response = _post_run(
            api_client,
            tenant_a,
            payload=_run_payload(
                [_comparison(scenario_id, candidate=candidate)],
                name=f"run {index}",
            ),
            idem_key=f"list-{index}",
        )
        assert response.status_code == 201, response.text
        created.append(response.json())

    newest = api_client.get("/v1/runs", headers=_auth(tenant_a)).json()
    assert [item["id"] for item in newest["items"]] == [
        created[2]["id"],
        created[1]["id"],
        created[0]["id"],
    ]
    assert newest["next_cursor"] is None
    assert "verdicts" not in newest["items"][0]

    collected: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, Any] = {"limit": 1}
        if cursor is not None:
            params["cursor"] = cursor
        page = api_client.get("/v1/runs", params=params, headers=_auth(tenant_a)).json()
        collected.extend(item["id"] for item in page["items"])
        pages += 1
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert pages == 3
    assert collected == [created[2]["id"], created[1]["id"], created[0]["id"]]

    oldest = api_client.get("/v1/runs", params={"order": "oldest"}, headers=_auth(tenant_a))
    assert [item["id"] for item in oldest.json()["items"]] == [
        created[0]["id"],
        created[1]["id"],
        created[2]["id"],
    ]

    regressions = api_client.get(
        "/v1/runs", params={"verdict": "regression"}, headers=_auth(tenant_a)
    ).json()
    assert [item["id"] for item in regressions["items"]] == [created[1]["id"]]
    assert regressions["items"][0]["blocks_release"] is True
    assert regressions["items"][0]["regression_count"] == 1

    none = api_client.get("/v1/runs", params={"verdict": "improved"}, headers=_auth(tenant_a))
    assert none.json() == {"items": [], "next_cursor": None}

    detail = api_client.get(f"/v1/runs/{created[1]['id']}", headers=_auth(tenant_a))
    assert detail.status_code == 200
    assert detail.json() == created[1]


def test_run_scenario_comparison_returns_evidence_and_is_project_scoped(
    api_client: TestClient,
    tenant_a: SeededProject,
    tenant_b: SeededProject,
) -> None:
    scenario_a = _create_scenario(api_client, tenant_a, "Refund ORD-1001")
    scenario_b = _create_scenario(api_client, tenant_a, "Balance ORD-1002")
    foreign_scenario = _create_scenario(api_client, tenant_b, "Tenant B scenario")

    baseline_tool_step = {
        "type": "tool_call",
        "index": 1,
        "tool_call_id": "call_base",
        "name": "refund_order",
        "arguments": {"order_id": "ORD-1001", "amount_cents": 4999, "reason": "customer request"},
        "result": {"order_id": "ORD-1001", "status": "refunded"},
        "status": "ok",
        "duration_ms": 2.5,
    }
    candidate_tool_step = {
        **baseline_tool_step,
        "tool_call_id": "call_candidate",
        "arguments": {"order_id": "ORD-1001", "amount_cents": 5999, "reason": "customer request"},
    }
    baseline = [_passing_repeat(steps=[SAFE_STEP, baseline_tool_step]) for _ in range(5)]
    candidate = [
        _passing_repeat(),
        _passing_repeat(),
        _failing_repeat(steps=[SAFE_STEP, candidate_tool_step]),
        _passing_repeat(),
        _passing_repeat(),
    ]
    uploaded = _post_run(
        api_client,
        tenant_a,
        payload=_run_payload(
            [
                _comparison(scenario_a, baseline=baseline, candidate=candidate),
                _comparison(scenario_b),
            ],
            name="Evidence run",
        ),
        idem_key="compare-evidence",
    )
    assert uploaded.status_code == 201, uploaded.text
    run_id = uploaded.json()["id"]

    response = api_client.get(f"/v1/runs/{run_id}/scenarios/{scenario_a}", headers=_auth(tenant_a))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["run"]["id"] == run_id
    assert body["run"]["name"] == "Evidence run"
    assert body["run"]["verdict"] == "regression"
    assert body["verdict"]["scenario_id"] == scenario_a
    assert body["verdict"]["verdict"] == "regression"
    assert body["verdict"]["baseline_passed"] == 5
    assert body["verdict"]["candidate_passed"] == 4

    assert [item["repeat_index"] for item in body["baseline"]] == [0, 1, 2, 3, 4]
    assert [item["repeat_index"] for item in body["candidate"]] == [0, 1, 2, 3, 4]
    assert [item["passed"] for item in body["candidate"]] == [True, True, False, True, True]

    baseline_item = body["baseline"][0]
    assert baseline_item["status"] == "ok"
    assert baseline_item["passed"] is True
    assert baseline_item["error"] is None
    assert baseline_item["final_answer"] == "Refunded $49.99 (USD) for order ORD-1001."
    assert baseline_item["cost_usd"] == 0.00125
    assert baseline_item["latency_ms"] == 12.5
    assert baseline_item["checks"] == [
        {"index": 0, "type": "max_steps", "passed": True, "detail": "1 step <= 8"}
    ]
    assert baseline_item["flags"] == []
    assert baseline_item["step_count"] == 2
    assert [step["type"] for step in baseline_item["steps"]] == ["model_call", "tool_call"]
    baseline_tool = baseline_item["steps"][1]
    assert baseline_tool["index"] == 1
    assert baseline_tool["tool_call_id"] == "call_base"
    assert baseline_tool["name"] == "refund_order"
    assert baseline_tool["arguments"] == {
        "order_id": "ORD-1001",
        "amount_cents": 4999,
        "reason": "customer request",
    }
    assert baseline_tool["result"] == {"order_id": "ORD-1001", "status": "refunded"}
    assert baseline_tool["status"] == "ok"
    assert baseline_tool["duration_ms"] == 2.5

    failing_item = body["candidate"][2]
    assert failing_item["passed"] is False
    assert failing_item["error"] is None
    assert failing_item["final_answer"] == "I could not process that refund."
    assert failing_item["cost_usd"] == 0.001
    assert failing_item["latency_ms"] == 10.0
    assert failing_item["checks"] == [
        {
            "index": 0,
            "type": "answer_matches",
            "passed": False,
            "detail": "answer did not match 'Refunded'",
        }
    ]
    assert failing_item["flags"] == [
        {
            "tool": "refund_order",
            "arguments": {"order_id": "ORD-1001"},
            "reason": "unmatched tool call",
            "policy": "flag",
        }
    ]
    failing_tool = failing_item["steps"][1]
    assert failing_tool["tool_call_id"] == "call_candidate"
    assert failing_tool["arguments"]["amount_cents"] == 5999

    other = api_client.get(f"/v1/runs/{run_id}/scenarios/{scenario_b}", headers=_auth(tenant_a))
    assert other.status_code == 200
    assert other.json()["verdict"]["scenario_id"] == scenario_b
    assert other.json()["verdict"]["verdict"] == "pass"
    assert other.json()["baseline"][0]["steps"][0]["type"] == "model_call"

    not_in_run = api_client.get(
        f"/v1/runs/{run_id}/scenarios/{foreign_scenario}", headers=_auth(tenant_a)
    )
    assert not_in_run.status_code == 404
    assert _problem(not_in_run)["type"] == "urn:blackvariant:problem:scenario-comparison-not-found"

    hidden = api_client.get(f"/v1/runs/{run_id}/scenarios/{scenario_a}", headers=_auth(tenant_b))
    assert hidden.status_code == 404
    assert _problem(hidden)["type"] == "urn:blackvariant:problem:run-not-found"

    missing = api_client.get(
        f"/v1/runs/{uuid.uuid4()}/scenarios/{scenario_a}", headers=_auth(tenant_a)
    )
    assert missing.status_code == 404
    assert _problem(missing)["type"] == "urn:blackvariant:problem:run-not-found"

    assert api_client.get(f"/v1/runs/{run_id}/scenarios/{scenario_a}").status_code == 401

    bad_cursor = api_client.get("/v1/runs?cursor=!!!", headers=_auth(tenant_a))
    assert bad_cursor.status_code == 400
    assert _problem(bad_cursor)["type"] == "urn:blackvariant:problem:invalid-cursor"

    bad_verdict = api_client.get("/v1/runs?verdict=bogus", headers=_auth(tenant_a))
    assert bad_verdict.status_code == 422
    assert _problem(bad_verdict)["type"] == "urn:blackvariant:problem:request-validation"

    assert api_client.get("/v1/runs?limit=0", headers=_auth(tenant_a)).status_code == 422
    assert api_client.get("/v1/runs?limit=101", headers=_auth(tenant_a)).status_code == 422
    malformed = api_client.get("/v1/runs/not-a-uuid", headers=_auth(tenant_a))
    assert malformed.status_code == 422
    assert _problem(malformed)["type"] == "urn:blackvariant:problem:request-validation"


def test_run_upload_validation_and_problem_details(
    api_client: TestClient, tenant_a: SeededProject
) -> None:
    scenario_id = _create_scenario(api_client, tenant_a, "Refund ORD-1001")
    valid_payload = _run_payload([_comparison(scenario_id)])

    missing_key = _post_run(api_client, tenant_a, payload=valid_payload, idem_key=None)
    assert missing_key.status_code == 422
    assert missing_key.headers["content-type"].startswith("application/problem+json")

    invalid_key = _post_run(
        api_client, tenant_a, payload=valid_payload, idem_key="bad key with spaces"
    )
    assert invalid_key.status_code == 400
    assert _problem(invalid_key)["type"] == "urn:blackvariant:problem:invalid-idempotency-key"

    invalid_json = _post_run(api_client, tenant_a, payload=None, raw=b"{oops", idem_key="bad-json")
    assert invalid_json.status_code == 400
    assert _problem(invalid_json)["type"] == "urn:blackvariant:problem:run-invalid-json"

    not_object = _post_run(api_client, tenant_a, payload=None, raw=b"[]", idem_key="array")
    assert not_object.status_code == 422
    assert _problem(not_object)["type"] == "urn:blackvariant:problem:run-validation"

    bad_schema = _run_payload([_comparison(scenario_id)])
    bad_schema["scenarios"][0]["candidate"][0]["passed"] = False
    validation = _post_run(api_client, tenant_a, payload=bad_schema, idem_key="bad-passed")
    assert validation.status_code == 422
    body = _problem(validation)
    assert body["type"] == "urn:blackvariant:problem:run-validation"
    assert any("scenarios.0.candidate.0" in error["location"] for error in body["errors"])
    assert body["request_id"]

    unknown_field = _run_payload([_comparison(scenario_id)])
    unknown_field["project_id"] = str(uuid.uuid4())
    smuggled = _post_run(api_client, tenant_a, payload=unknown_field, idem_key="smuggled")
    assert smuggled.status_code == 422
    assert _problem(smuggled)["type"] == "urn:blackvariant:problem:run-validation"

    missing_scenario = _post_run(
        api_client,
        tenant_a,
        payload=_run_payload([_comparison(str(uuid.uuid4()))]),
        idem_key="missing-scenario",
    )
    assert missing_scenario.status_code == 422
    assert _problem(missing_scenario)["type"] == "urn:blackvariant:problem:run-scenario-not-found"

    deep: Any = "leaf"
    for _ in range(40):
        deep = {"n": deep}
    too_deep = _post_run(
        api_client,
        tenant_a,
        payload=_run_payload([_comparison(scenario_id)], metadata={"deep": deep}),
        idem_key="too-deep",
    )
    assert too_deep.status_code == 422
    assert _problem(too_deep)["type"] == "urn:blackvariant:problem:run-too-deep"

    oversized = b'{"name": "' + b"x" * MAX_RUN_BYTES + b'"}'
    too_large = _post_run(api_client, tenant_a, payload=None, raw=oversized, idem_key="too-big")
    assert too_large.status_code == 413
    assert _problem(too_large)["type"] == "urn:blackvariant:problem:run-too-large"

    # Failed uploads must not leave any rows behind.
    assert api_client.get("/v1/runs", headers=_auth(tenant_a)).json()["items"] == []


def test_export_run_csv_is_tenant_scoped_and_neutralizes_formulas(
    api_client: TestClient,
    tenant_a: SeededProject,
    tenant_b: SeededProject,
    clean_database: str,
) -> None:
    scenario_id = _create_scenario(api_client, tenant_a, "Refund CSV")
    payload = _run_payload(
        [_comparison(scenario_id)],
        candidate={"name": "=cmd|' /C calc'!A0", "description": None, "metadata": {}},
    )
    created = _post_run(api_client, tenant_a, payload=payload, idem_key="csv-export")
    assert created.status_code == 201, created.text
    run_id = created.json()["id"]

    exported = api_client.get(f"/v1/runs/{run_id}/export.csv", headers=_auth(tenant_a))
    assert exported.status_code == 200, exported.text
    assert exported.headers["content-type"].startswith("text/csv")
    assert exported.headers["content-disposition"] == (
        f'attachment; filename="blackvariant-run-{run_id}.csv"'
    )
    assert exported.headers["cache-control"] == "no-store"
    assert exported.headers["x-content-type-options"] == "nosniff"
    rows = list(csv.DictReader(io.StringIO(exported.text)))
    assert len(rows) == 1
    row = rows[0]
    assert row["run_name"] == "PR 42 refund prompt"
    assert row["run_id"] == run_id
    assert row["candidate_name"] == "'=cmd|' /C calc'!A0"
    assert row["scenario_id"] == scenario_id
    assert row["scenario_name"] == "Refund CSV"
    assert row["scenario_version"] == "1"
    assert row["verdict"] == "pass"
    assert row["blocks_release"] == "false"
    assert row["quarantined"] == "false"
    assert row["baseline_passed"] == "5"
    assert row["baseline_repeats"] == "5"
    assert row["candidate_passed"] == "5"
    assert row["run_url"] == ""

    hidden = api_client.get(f"/v1/runs/{run_id}/export.csv", headers=_auth(tenant_b))
    assert hidden.status_code == 404
    assert _problem(hidden)["type"] == "urn:blackvariant:problem:run-not-found"
    missing = api_client.get(f"/v1/runs/{uuid.uuid4()}/export.csv", headers=_auth(tenant_a))
    assert missing.status_code == 404
    unauthenticated = api_client.get(f"/v1/runs/{run_id}/export.csv")
    assert unauthenticated.status_code == 401


def test_runs_authentication_and_openapi(api_client: TestClient, tenant_a: SeededProject) -> None:
    scenario_id = _create_scenario(api_client, tenant_a, "Refund ORD-1001")
    valid_payload = _run_payload([_comparison(scenario_id)])

    for method, path in (
        ("get", "/v1/runs"),
        ("post", "/v1/runs"),
        ("get", f"/v1/runs/{uuid.uuid4()}"),
        ("get", f"/v1/runs/{uuid.uuid4()}/export.csv"),
    ):
        kwargs: dict[str, Any] = {}
        if method == "post":
            kwargs["content"] = json.dumps(valid_payload).encode()
            kwargs["headers"] = {"Content-Type": "application/json", "Idempotency-Key": "no-auth"}
        response = getattr(api_client, method)(path, **kwargs)
        assert response.status_code == 401
        assert _problem(response)["status"] == 401
        assert response.headers["www-authenticate"] == "Bearer"

    wrong = api_client.get("/v1/runs", headers={"Authorization": "Bearer bv_not-a-real-key"})
    assert wrong.status_code == 401

    spec = api_client.get("/v1/openapi.json")
    assert spec.status_code == 200
    paths = spec.json()["paths"]
    assert "/v1/runs" in paths
    assert "/v1/runs/{run_id}" in paths
    assert "/v1/runs/{run_id}/export.csv" in paths
    assert "text/csv" in paths["/v1/runs/{run_id}/export.csv"]["get"]["responses"]["200"]["content"]
    post_body = paths["/v1/runs"]["post"]["requestBody"]
    schema = post_body["content"]["application/json"]["schema"]
    assert schema["properties"]["scenarios"]["type"] == "array"
    assert "candidate" in schema["properties"]
