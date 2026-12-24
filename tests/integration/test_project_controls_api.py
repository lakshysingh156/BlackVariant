"""Project controls: settings, spend limits, kill switch, secrets, audit, concurrency, retention."""

import asyncio
import base64
import json
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import asyncpg
import pytest
import redis
from fastapi.testclient import TestClient

from blackvariant.db import security_repositories
from blackvariant.db.session import create_engine, create_session_factory
from blackvariant.security.secrets import SecretBox, SecretBoxError, provider_secret_aad
from tests.factories import make_trace_payload
from tests.integration.helpers import SeededProject, add_member, seed_user

pytestmark = pytest.mark.integration

PASSWORD = "correct horse battery staple"
OWNER_EMAIL = "owner@example.com"
ENCRYPTION_KEY = base64.urlsafe_b64encode(b"\x11" * 32).decode()
SCENARIO_YAML = "name: Refund ORD-1001\nuser_turns: [Please refund order ORD-1001]\n"


def _login(client: TestClient, email: str = OWNER_EMAIL) -> dict[str, Any]:
    response = client.post("/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _owner_client(
    client_factory: Callable[..., TestClient],
    clean_database: str,
    tenant: SeededProject,
    **overrides: Any,
) -> tuple[TestClient, str]:
    user_id = seed_user(clean_database, email=OWNER_EMAIL, password=PASSWORD)
    add_member(clean_database, project_id=tenant.project_id, user_id=user_id, role="owner")
    client = client_factory(**overrides)
    me = _login(client)
    return client, me["csrf_token"]


def _api_key_headers(tenant: SeededProject) -> dict[str, str]:
    return {"Authorization": f"Bearer {tenant.api_key}"}


def _create_scenario(client: TestClient, headers: dict[str, str], name: str = "Refund") -> str:
    yaml = f"name: {name}\nuser_turns: [Please refund order ORD-1001]\n"
    response = client.post("/v1/scenarios", json={"yaml": yaml}, headers=headers)
    assert response.status_code == 201, response.text
    scenario_id = str(response.json()["id"])
    return scenario_id


def _repeat(cost_usd: float) -> dict[str, Any]:
    return {
        "status": "ok",
        "passed": True,
        "final_answer": "ok",
        "steps": [],
        "checks": [],
        "flags": [],
        "cost_usd": cost_usd,
        "latency_ms": 1.0,
    }


def _run_payload(scenario_id: str, cost_usd: float) -> dict[str, Any]:
    return {
        "name": "cost check",
        "candidate": {"name": "candidate-1"},
        "scenarios": [
            {
                "scenario_id": scenario_id,
                "baseline": [_repeat(cost_usd)],
                "candidate": [_repeat(cost_usd)],
            }
        ],
    }


def _post_run(
    client: TestClient,
    headers: dict[str, str],
    payload: dict[str, Any],
    key: str,
    csrf: str | None = None,
) -> Any:
    request_headers = {
        "Content-Type": "application/json",
        "Idempotency-Key": key,
        **headers,
    }
    if csrf is not None:
        request_headers["X-CSRF-Token"] = csrf
    return client.post(
        "/v1/runs",
        content=json.dumps(payload).encode(),
        headers=request_headers,
    )


def _post_trace_api(client: TestClient, tenant: SeededProject, key: str = "trace-1") -> Any:
    return client.post(
        "/v1/traces",
        content=json.dumps(make_trace_payload()).encode(),
        headers={
            "Content-Type": "application/json",
            "Idempotency-Key": key,
            **_api_key_headers(tenant),
        },
    )


def test_project_settings_spend_audit_and_pagination(
    client_factory: Callable[..., TestClient],
    clean_database: str,
    tenant_a: SeededProject,
) -> None:
    owner, csrf = _owner_client(client_factory, clean_database, tenant_a)
    initial = owner.get("/v1/project/settings")
    assert initial.status_code == 200
    data = initial.json()
    assert data["project"]["id"] == tenant_a.project_id
    assert data["project"]["kill_switch"] is False
    assert data["project"]["monthly_budget_usd"] is None
    assert data["project"]["max_cost_per_run_usd"] is None
    assert data["project"]["retention_days"] is None
    assert data["project"]["max_concurrent_runs"] is None
    assert data["effective_retention_days"] == 30
    assert data["effective_max_concurrent_runs"] == 8
    assert data["month_to_date_spend_usd"] == 0.0

    scenario = owner.post(
        "/v1/scenarios", json={"yaml": SCENARIO_YAML}, headers={"X-CSRF-Token": csrf}
    )
    assert scenario.status_code == 201, scenario.text
    scenario_id = scenario.json()["id"]
    run = _post_run(owner, {}, _run_payload(scenario_id, 0.5), "run-1", csrf=csrf)
    assert run.status_code == 201, run.text

    after_run = owner.get("/v1/project/settings")
    assert after_run.status_code == 200
    assert after_run.json()["month_to_date_spend_usd"] == pytest.approx(1.0)

    patched = owner.patch(
        "/v1/project/settings",
        json={
            "kill_switch": True,
            "monthly_budget_usd": 10,
            "max_cost_per_run_usd": 2.5,
            "retention_days": 45,
            "max_concurrent_runs": 3,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert patched.status_code == 200, patched.text
    body = patched.json()
    assert body["project"]["kill_switch"] is True
    assert body["project"]["monthly_budget_usd"] == 10.0
    assert body["project"]["max_cost_per_run_usd"] == 2.5
    assert body["project"]["retention_days"] == 45
    assert body["project"]["max_concurrent_runs"] == 3
    assert body["effective_retention_days"] == 45
    assert body["effective_max_concurrent_runs"] == 3

    cleared = owner.patch(
        "/v1/project/settings",
        json={
            "monthly_budget_usd": None,
            "max_cost_per_run_usd": None,
            "retention_days": None,
            "max_concurrent_runs": None,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert cleared.status_code == 200, cleared.text
    cleared_body = cleared.json()
    assert cleared_body["project"]["kill_switch"] is True
    assert cleared_body["project"]["monthly_budget_usd"] is None
    assert cleared_body["project"]["max_cost_per_run_usd"] is None
    assert cleared_body["project"]["retention_days"] is None
    assert cleared_body["project"]["max_concurrent_runs"] is None
    assert cleared_body["effective_retention_days"] == 30
    assert cleared_body["effective_max_concurrent_runs"] == 8

    assert (
        owner.patch(
            "/v1/project/settings",
            json={"kill_switch": None},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )
    assert (
        owner.patch(
            "/v1/project/settings",
            json={"retention_days": 0},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )
    assert (
        owner.patch(
            "/v1/project/settings",
            json={"monthly_budget_usd": -1},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )
    assert (
        owner.patch(
            "/v1/project/settings",
            json={"unknown_field": 1},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )
    assert owner.patch("/v1/project/settings", json={"kill_switch": False}).status_code == 403

    audit = owner.get("/v1/project/audit")
    assert audit.status_code == 200
    items = audit.json()["items"]
    actions = [item["action"] for item in items]
    assert actions.count("scenario.created") == 1
    assert actions.count("run.uploaded") == 1
    assert actions.count("project.settings_updated") == 2
    run_event = next(item for item in items if item["action"] == "run.uploaded")
    assert run_event["actor_type"] == "user"
    assert run_event["actor_user_id"] is not None
    assert run_event["target_id"] == run.json()["id"]
    assert run_event["metadata"] == {
        "verdict": "pass",
        "scenario_count": 1,
        "regression_count": 0,
    }
    assert run_event["request_id"]
    settings_events = [item for item in items if item["action"] == "project.settings_updated"]
    changed_sets = sorted(sorted(event["metadata"]["changed_fields"]) for event in settings_events)
    assert changed_sets == [
        [
            "kill_switch",
            "max_concurrent_runs",
            "max_cost_per_run_usd",
            "monthly_budget_usd",
            "retention_days",
        ],
        [
            "max_concurrent_runs",
            "max_cost_per_run_usd",
            "monthly_budget_usd",
            "retention_days",
        ],
    ]
    assert all("secret" not in json.dumps(item["metadata"]).lower() for item in items)

    filtered = owner.get("/v1/project/audit", params={"action": "project.settings_updated"})
    assert filtered.status_code == 200
    assert [item["action"] for item in filtered.json()["items"]] == ["project.settings_updated"] * 2

    first_page = owner.get("/v1/project/audit", params={"limit": 2})
    assert first_page.status_code == 200
    first_body = first_page.json()
    assert len(first_body["items"]) == 2
    assert first_body["next_cursor"] is not None
    second_page = owner.get(
        "/v1/project/audit", params={"limit": 2, "cursor": first_body["next_cursor"]}
    )
    assert second_page.status_code == 200
    second_body = second_page.json()
    assert len(second_body["items"]) == 2
    assert {item["id"] for item in first_body["items"]}.isdisjoint(
        {item["id"] for item in second_body["items"]}
    )
    bad_cursor = owner.get("/v1/project/audit", params={"cursor": "not-a-cursor"})
    assert bad_cursor.status_code == 400
    assert bad_cursor.json()["type"].endswith("invalid-cursor")


def test_run_spend_budgets_kill_switch_and_idempotent_replay(
    client_factory: Callable[..., TestClient],
    clean_database: str,
    tenant_a: SeededProject,
) -> None:
    owner, csrf = _owner_client(client_factory, clean_database, tenant_a)
    scenario_id = _create_scenario(owner, {"X-CSRF-Token": csrf})
    csrf_header = {"X-CSRF-Token": csrf}

    assert (
        owner.patch(
            "/v1/project/settings", json={"max_cost_per_run_usd": 1.0}, headers=csrf_header
        ).status_code
        == 200
    )
    too_expensive = _post_run(owner, {}, _run_payload(scenario_id, 0.6), "too-expensive", csrf=csrf)
    assert too_expensive.status_code == 402
    assert too_expensive.json()["type"].endswith("per_run_budget")
    assert "per-run limit" in too_expensive.json()["detail"]

    ok_payload = _run_payload(scenario_id, 0.4)
    ok_run = _post_run(owner, {}, ok_payload, "ok-1", csrf=csrf)
    assert ok_run.status_code == 201, ok_run.text
    ok_run_id = ok_run.json()["id"]
    assert owner.get("/v1/project/settings").json()["month_to_date_spend_usd"] == pytest.approx(0.8)

    assert (
        owner.patch(
            "/v1/project/settings",
            json={"max_cost_per_run_usd": None, "monthly_budget_usd": 1.0},
            headers=csrf_header,
        ).status_code
        == 200
    )
    over_monthly = _post_run(owner, {}, _run_payload(scenario_id, 0.2), "over-monthly", csrf=csrf)
    assert over_monthly.status_code == 402
    assert over_monthly.json()["type"].endswith("monthly_budget")
    assert "monthly budget" in over_monthly.json()["detail"]
    assert owner.get("/v1/project/settings").json()["month_to_date_spend_usd"] == pytest.approx(0.8)

    assert (
        owner.patch(
            "/v1/project/settings", json={"monthly_budget_usd": 0.85}, headers=csrf_header
        ).status_code
        == 200
    )
    tiny = _post_run(owner, {}, _run_payload(scenario_id, 0.01), "tiny", csrf=csrf)
    assert tiny.status_code == 201, tiny.text
    assert owner.get("/v1/project/settings").json()["month_to_date_spend_usd"] == pytest.approx(
        0.82
    )

    assert (
        owner.patch(
            "/v1/project/settings", json={"kill_switch": True}, headers=csrf_header
        ).status_code
        == 200
    )
    blocked = _post_run(owner, {}, _run_payload(scenario_id, 0.0), "blocked", csrf=csrf)
    assert blocked.status_code == 403
    assert blocked.json()["type"].endswith("kill-switch-enabled")

    replay = _post_run(owner, {}, ok_payload, "ok-1", csrf=csrf)
    assert replay.status_code == 200, replay.text
    assert replay.headers["idempotent-replayed"] == "true"
    assert replay.json()["id"] == ok_run_id
    assert owner.get("/v1/project/settings").json()["month_to_date_spend_usd"] == pytest.approx(
        0.82
    )

    assert (
        owner.patch(
            "/v1/project/settings", json={"kill_switch": False}, headers=csrf_header
        ).status_code
        == 200
    )
    after = _post_run(owner, {}, _run_payload(scenario_id, 0.0), "after-kill", csrf=csrf)
    assert after.status_code == 201, after.text
    audit = owner.get("/v1/project/audit", params={"action": "run.uploaded"})
    assert len(audit.json()["items"]) == 3


def test_provider_secrets_are_encrypted_rotated_and_never_returned(
    client_factory: Callable[..., TestClient],
    clean_database: str,
    tenant_a: SeededProject,
    tenant_b: SeededProject,
) -> None:
    owner, csrf = _owner_client(
        client_factory, clean_database, tenant_a, encryption_key=ENCRYPTION_KEY
    )
    csrf_header = {"X-CSRF-Token": csrf}

    stored = owner.put(
        "/v1/project/provider-secrets/anthropic",
        json={"label": "prod key", "secret": "sk-ant-very-secret-value"},
        headers=csrf_header,
    )
    assert stored.status_code == 200, stored.text
    stored_body = stored.json()
    assert set(stored_body) == {"provider", "label", "key_version", "created_at", "updated_at"}
    assert stored_body["provider"] == "anthropic"
    assert stored_body["label"] == "prod key"
    assert stored_body["key_version"] == 1
    assert "sk-ant-very-secret-value" not in stored.text

    listed = owner.get("/v1/project/provider-secrets")
    assert listed.status_code == 200
    assert [item["provider"] for item in listed.json()["items"]] == ["anthropic"]
    assert "sk-ant-very-secret-value" not in listed.text

    async def _fetch_secret(provider: str) -> asyncpg.Record:
        connection = await asyncpg.connect(dsn=clean_database)
        try:
            row = await connection.fetchrow(
                "SELECT nonce, ciphertext, label FROM provider_secrets "
                "WHERE project_id = $1 AND provider = $2",
                uuid.UUID(tenant_a.project_id),
                provider,
            )
            assert row is not None
            return row
        finally:
            await connection.close()

    first = asyncio.run(_fetch_secret("anthropic"))
    assert first["label"] == "prod key"
    assert "sk-ant-very-secret-value" not in first["ciphertext"]
    key = base64.urlsafe_b64decode(ENCRYPTION_KEY)
    box = SecretBox(key)
    aad = provider_secret_aad(uuid.UUID(tenant_a.project_id), "anthropic")
    assert (
        box.decrypt(nonce=first["nonce"], ciphertext=first["ciphertext"], aad=aad)
        == "sk-ant-very-secret-value"
    )
    with pytest.raises(SecretBoxError):
        box.decrypt(
            nonce=first["nonce"],
            ciphertext=first["ciphertext"],
            aad=provider_secret_aad(uuid.UUID(tenant_b.project_id), "anthropic"),
        )

    rotated = owner.put(
        "/v1/project/provider-secrets/anthropic",
        json={"label": "prod key v2", "secret": "sk-ant-rotated-value"},
        headers=csrf_header,
    )
    assert rotated.status_code == 200, rotated.text
    assert rotated.json()["label"] == "prod key v2"
    second = asyncio.run(_fetch_secret("anthropic"))
    assert second["nonce"] != first["nonce"]
    assert second["ciphertext"] != first["ciphertext"]
    assert (
        box.decrypt(nonce=second["nonce"], ciphertext=second["ciphertext"], aad=aad)
        == "sk-ant-rotated-value"
    )

    openai = owner.put(
        "/v1/project/provider-secrets/openai",
        json={"label": "openai key", "secret": "sk-openai-secret"},
        headers=csrf_header,
    )
    assert openai.status_code == 200, openai.text
    providers = owner.get("/v1/project/provider-secrets").json()["items"]
    assert [item["provider"] for item in providers] == ["anthropic", "openai"]

    assert (
        owner.put(
            "/v1/project/provider-secrets/gemini",
            json={"label": "bad", "secret": "x"},
            headers=csrf_header,
        ).status_code
        == 422
    )
    assert (
        owner.put(
            "/v1/project/provider-secrets/anthropic",
            json={"label": "", "secret": "x"},
            headers=csrf_header,
        ).status_code
        == 422
    )
    assert (
        owner.put(
            "/v1/project/provider-secrets/anthropic",
            json={"label": "too long", "secret": "x" * 4097},
            headers=csrf_header,
        ).status_code
        == 422
    )

    audit = owner.get("/v1/project/audit", params={"action": "provider_secret.configured"})
    audit_items = audit.json()["items"]
    assert len(audit_items) == 3
    assert all(
        set(item["metadata"]) <= {"provider", "label", "key_version"} for item in audit_items
    )
    audit_text = json.dumps(audit_items)
    for forbidden in (
        "sk-ant-very-secret-value",
        "sk-ant-rotated-value",
        "sk-openai-secret",
        first["nonce"],
        first["ciphertext"],
        second["nonce"],
        second["ciphertext"],
    ):
        assert forbidden not in audit_text

    deleted = owner.delete("/v1/project/provider-secrets/openai", headers=csrf_header)
    assert deleted.status_code == 204
    missing = owner.delete("/v1/project/provider-secrets/openai", headers=csrf_header)
    assert missing.status_code == 404
    assert missing.json()["type"].endswith("provider-secret-not-found")
    assert [
        item["provider"] for item in owner.get("/v1/project/provider-secrets").json()["items"]
    ] == ["anthropic"]

    member_id = seed_user(clean_database, email="member@example.com", name="Member")
    add_member(clean_database, project_id=tenant_a.project_id, user_id=member_id, role="member")
    member_client = client_factory()
    member_me = _login(member_client, "member@example.com")
    assert member_client.get("/v1/project/provider-secrets").status_code == 403
    assert (
        member_client.put(
            "/v1/project/provider-secrets/anthropic",
            json={"label": "nope", "secret": "nope"},
            headers={"X-CSRF-Token": member_me["csrf_token"]},
        ).status_code
        == 403
    )
    assert (
        owner.get("/v1/project/provider-secrets", headers=_api_key_headers(tenant_a)).status_code
        == 403
    )


def test_provider_secret_requires_encryption_key(
    client_factory: Callable[..., TestClient],
    clean_database: str,
    tenant_a: SeededProject,
) -> None:
    owner, csrf = _owner_client(client_factory, clean_database, tenant_a)
    response = owner.put(
        "/v1/project/provider-secrets/anthropic",
        json={"label": "prod", "secret": "sk-ant-secret"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 503
    assert response.json()["type"].endswith("encryption-not-configured")
    assert "BV_ENCRYPTION_KEY" in response.json()["detail"]
    assert owner.get("/v1/project/provider-secrets").status_code == 200


def test_run_concurrency_limit_is_enforced_and_released(
    client_factory: Callable[..., TestClient],
    clean_database: str,
    tenant_a: SeededProject,
    redis_url: str,
) -> None:
    owner, csrf = _owner_client(client_factory, clean_database, tenant_a)
    csrf_header = {"X-CSRF-Token": csrf}
    assert (
        owner.patch(
            "/v1/project/settings", json={"max_concurrent_runs": 1}, headers=csrf_header
        ).status_code
        == 200
    )
    scenario_id = _create_scenario(owner, _api_key_headers(tenant_a))

    lease_client = redis.Redis.from_url(redis_url)
    lease_key = f"bv:conc:runs:{tenant_a.project_id}"
    lease_client.zadd(lease_key, {"held-by-test": time.time()})
    lease_client.pexpire(lease_key, 60_000)
    try:
        blocked = _post_run(
            owner,
            _api_key_headers(tenant_a),
            _run_payload(scenario_id, 0.01),
            "held-key",
        )
        assert blocked.status_code == 429, blocked.text
        body = blocked.json()
        assert body["type"].endswith("run-concurrency-limit")
        assert blocked.headers["retry-after"] == "1"
    finally:
        lease_client.zrem(lease_key, "held-by-test")
        lease_client.close()

    allowed = _post_run(
        owner,
        _api_key_headers(tenant_a),
        _run_payload(scenario_id, 0.01),
        "held-key",
    )
    assert allowed.status_code == 201, allowed.text
    second = _post_run(
        owner,
        _api_key_headers(tenant_a),
        _run_payload(scenario_id, 0.01),
        "second-key",
    )
    assert second.status_code == 201, second.text


async def _age_project_rows(database_url: str, project_id: str, days: int) -> None:
    connection = await asyncpg.connect(dsn=database_url)
    try:
        project_uuid = uuid.UUID(project_id)
        await connection.execute(
            "UPDATE traces SET created_at = now() - make_interval(days => $2) "
            "WHERE project_id = $1",
            project_uuid,
            days,
        )
        await connection.execute(
            "UPDATE runs SET created_at = now() - make_interval(days => $2) WHERE project_id = $1",
            project_uuid,
            days,
        )
        await connection.execute(
            "UPDATE idempotency_keys SET created_at = now() - make_interval(days => $2) "
            "WHERE project_id = $1",
            project_uuid,
            days,
        )
    finally:
        await connection.close()


async def _age_one_audit_event(database_url: str, project_id: str, days: int) -> str:
    connection = await asyncpg.connect(dsn=database_url)
    try:
        row = await connection.fetchrow(
            "SELECT id FROM audit_events WHERE project_id = $1 AND action = 'trace.uploaded' "
            "ORDER BY created_at ASC LIMIT 1",
            uuid.UUID(project_id),
        )
        assert row is not None
        await connection.execute(
            "UPDATE audit_events SET created_at = now() - make_interval(days => $2) WHERE id = $1",
            row["id"],
            days,
        )
        return str(row["id"])
    finally:
        await connection.close()


async def _query_counts(database_url: str, project_id: str) -> dict[str, int]:
    connection = await asyncpg.connect(dsn=database_url)
    try:
        project_uuid = uuid.UUID(project_id)
        counts: dict[str, int] = {}
        for table in ("traces", "runs", "scenarios", "provider_secrets", "audit_events"):
            value = await connection.fetchval(
                f"SELECT count(*) FROM {table} WHERE project_id = $1",  # noqa: S608
                project_uuid,
            )
            counts[table] = int(value or 0)
        audit_purged = await connection.fetchval(
            "SELECT count(*) FROM audit_events WHERE project_id = $1 "
            "AND action = 'retention.purged'",
            project_uuid,
        )
        counts["retention_purged"] = int(audit_purged or 0)
        return counts
    finally:
        await connection.close()


async def _audit_exists(database_url: str, event_id: str) -> bool:
    connection = await asyncpg.connect(dsn=database_url)
    try:
        row = await connection.fetchrow(
            "SELECT 1 FROM audit_events WHERE id = $1", uuid.UUID(event_id)
        )
        return row is not None
    finally:
        await connection.close()


async def _global_purge(
    database_url: str,
    *,
    now: datetime,
    default_retention_days: int = 30,
    audit_retention_days: int = 365,
) -> dict[str, int]:
    engine = create_engine(database_url)
    try:
        factory = create_session_factory(engine)
        async with factory() as session:
            report = await security_repositories.purge_expired_data(
                session,
                default_retention_days=default_retention_days,
                audit_retention_days=audit_retention_days,
                now=now,
            )
            return report.as_dict()
    finally:
        await engine.dispose()


def test_retention_purge_is_project_scoped_and_keeps_scenarios_and_secrets(
    client_factory: Callable[..., TestClient],
    clean_database: str,
    tenant_a: SeededProject,
    tenant_b: SeededProject,
) -> None:
    owner, csrf = _owner_client(
        client_factory, clean_database, tenant_a, encryption_key=ENCRYPTION_KEY
    )
    csrf_header = {"X-CSRF-Token": csrf}
    owner.post("/v1/auth/logout", headers=csrf_header)
    me = _login(owner)
    csrf = me["csrf_token"]
    csrf_header = {"X-CSRF-Token": csrf}

    assert (
        owner.put(
            "/v1/project/provider-secrets/anthropic",
            json={"label": "prod", "secret": "sk-ant-keep-me"},
            headers=csrf_header,
        ).status_code
        == 200
    )

    scenario_a = _create_scenario(owner, _api_key_headers(tenant_a))
    trace_a = _post_trace_api(owner, tenant_a, "trace-a")
    assert trace_a.status_code == 201, trace_a.text
    run_a = _post_run(
        owner,
        _api_key_headers(tenant_a),
        _run_payload(scenario_a, 0.01),
        "run-a",
    )
    assert run_a.status_code == 201, run_a.text
    trace_a_id = trace_a.json()["id"]
    run_a_id = run_a.json()["id"]

    scenario_b = _create_scenario(owner, _api_key_headers(tenant_b))
    trace_b = _post_trace_api(owner, tenant_b, "trace-b")
    assert trace_b.status_code == 201, trace_b.text
    run_b = _post_run(
        owner,
        _api_key_headers(tenant_b),
        _run_payload(scenario_b, 0.01),
        "run-b",
    )
    assert run_b.status_code == 201, run_b.text
    trace_b_id = trace_b.json()["id"]
    run_b_id = run_b.json()["id"]

    asyncio.run(_age_project_rows(clean_database, tenant_a.project_id, 40))
    asyncio.run(_age_project_rows(clean_database, tenant_b.project_id, 40))
    old_audit_id = asyncio.run(_age_one_audit_event(clean_database, tenant_a.project_id, 400))

    assert (
        owner.patch(
            "/v1/project/settings", json={"retention_days": 90}, headers=csrf_header
        ).status_code
        == 200
    )
    kept = owner.post("/v1/project/retention/purge", headers=csrf_header)
    assert kept.status_code == 200, kept.text
    kept_body = kept.json()
    assert kept_body["projects_scanned"] == 1
    assert kept_body["traces_deleted"] == 0
    assert kept_body["runs_deleted"] == 0
    assert kept_body["idempotency_keys_deleted"] == 0
    assert kept_body["audit_events_deleted"] == 0
    assert kept_body["sessions_deleted"] == 0
    assert (
        owner.get(f"/v1/traces/{trace_a_id}", headers=_api_key_headers(tenant_a)).status_code == 200
    )
    assert owner.get(f"/v1/runs/{run_a_id}", headers=_api_key_headers(tenant_a)).status_code == 200

    assert (
        owner.patch(
            "/v1/project/settings", json={"retention_days": 30}, headers=csrf_header
        ).status_code
        == 200
    )
    purged = owner.post("/v1/project/retention/purge", headers=csrf_header)
    assert purged.status_code == 200, purged.text
    purged_body = purged.json()
    assert purged_body["projects_scanned"] == 1
    assert purged_body["traces_deleted"] == 1
    assert purged_body["runs_deleted"] == 1
    assert purged_body["idempotency_keys_deleted"] == 2
    assert purged_body["audit_events_deleted"] == 0
    assert purged_body["sessions_deleted"] == 0

    assert (
        owner.get(f"/v1/traces/{trace_a_id}", headers=_api_key_headers(tenant_a)).status_code == 404
    )
    assert owner.get(f"/v1/runs/{run_a_id}", headers=_api_key_headers(tenant_a)).status_code == 404
    assert (
        owner.get(f"/v1/scenarios/{scenario_a}", headers=_api_key_headers(tenant_a)).status_code
        == 200
    )
    assert owner.get("/v1/project/provider-secrets").json()["items"][0]["provider"] == "anthropic"
    assert (
        owner.get(f"/v1/traces/{trace_b_id}", headers=_api_key_headers(tenant_b)).status_code == 200
    )
    assert owner.get(f"/v1/runs/{run_b_id}", headers=_api_key_headers(tenant_b)).status_code == 200
    assert asyncio.run(_audit_exists(clean_database, old_audit_id)) is True

    purge_audit = owner.get("/v1/project/audit", params={"action": "retention.purged"}).json()[
        "items"
    ]
    assert len(purge_audit) == 1
    event = purge_audit[0]
    assert event["actor_type"] == "system"
    assert event["actor_user_id"] is None
    assert event["metadata"] == {
        "retention_days": 30,
        "traces_deleted": 1,
        "runs_deleted": 1,
        "idempotency_keys_deleted": 2,
    }

    before_global_a = asyncio.run(_query_counts(clean_database, tenant_a.project_id))
    before_global_b = asyncio.run(_query_counts(clean_database, tenant_b.project_id))
    assert before_global_a["traces"] == 0
    assert before_global_a["runs"] == 0
    assert before_global_a["scenarios"] == 1
    assert before_global_a["provider_secrets"] == 1
    assert before_global_b["traces"] == 1
    assert before_global_b["runs"] == 1

    global_report = asyncio.run(_global_purge(clean_database, now=datetime.now(UTC)))
    assert global_report["projects_scanned"] == 2
    assert global_report["traces_deleted"] == 1
    assert global_report["runs_deleted"] == 1
    assert global_report["idempotency_keys_deleted"] == 2
    assert global_report["audit_events_deleted"] >= 1
    assert global_report["sessions_deleted"] >= 1

    assert asyncio.run(_audit_exists(clean_database, old_audit_id)) is False
    assert (
        owner.get(f"/v1/traces/{trace_b_id}", headers=_api_key_headers(tenant_b)).status_code == 404
    )
    assert owner.get(f"/v1/runs/{run_b_id}", headers=_api_key_headers(tenant_b)).status_code == 404
    assert (
        owner.get(f"/v1/scenarios/{scenario_b}", headers=_api_key_headers(tenant_b)).status_code
        == 200
    )
    assert (
        owner.get(f"/v1/scenarios/{scenario_a}", headers=_api_key_headers(tenant_a)).status_code
        == 200
    )
    after_a = asyncio.run(_query_counts(clean_database, tenant_a.project_id))
    after_b = asyncio.run(_query_counts(clean_database, tenant_b.project_id))
    assert after_a["scenarios"] == 1
    assert after_a["provider_secrets"] == 1
    assert after_b["scenarios"] == 1
    assert after_b["retention_purged"] == 1
    assert owner.get("/v1/project/settings").status_code == 200


def test_scheduled_retention_purges_expired_rows_at_startup(
    client_factory: Callable[..., TestClient],
    clean_database: str,
    clean_redis: str,
    tenant_a: SeededProject,
) -> None:
    setup = client_factory()
    headers = _api_key_headers(tenant_a)
    scenario_id = _create_scenario(setup, headers)
    trace = _post_trace_api(setup, tenant_a, "scheduled-trace")
    assert trace.status_code == 201, trace.text
    run = _post_run(setup, headers, _run_payload(scenario_id, 0.01), "scheduled-run")
    assert run.status_code == 201, run.text

    asyncio.run(_age_project_rows(clean_database, tenant_a.project_id, 40))
    before = asyncio.run(_query_counts(clean_database, tenant_a.project_id))
    assert before["traces"] == 1
    assert before["runs"] == 1

    client_factory(retention_interval_seconds=3600)

    counts = before
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        counts = asyncio.run(_query_counts(clean_database, tenant_a.project_id))
        if counts["retention_purged"] >= 1 and counts["traces"] == 0 and counts["runs"] == 0:
            break
        time.sleep(0.05)

    assert counts["traces"] == 0
    assert counts["runs"] == 0
    assert counts["retention_purged"] == 1
    assert counts["scenarios"] == 1
