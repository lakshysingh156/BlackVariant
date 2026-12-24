"""Admin CLI: user accounts, memberships, password reset, retention and demo seed."""

import asyncio
import json
from dataclasses import replace
from typing import Any

import asyncpg
import pytest
from typer.testing import CliRunner

import blackvariant.demo as demo_module
from blackvariant.cli import app
from tests.integration.helpers import SeededProject

pytestmark = pytest.mark.integration

runner = CliRunner()
PASSWORD = "correct horse battery staple"
NEW_PASSWORD = "a brand new long passphrase"


def _text(result: Any) -> str:
    stderr = getattr(result, "stderr", "") or ""
    return f"{result.output}{stderr}"


async def _demo_counts(database_url: str) -> dict[str, Any]:
    connection = await asyncpg.connect(dsn=database_url)
    try:
        runs = await connection.fetch(
            "SELECT verdict, scenario_count, regression_count, pass_count, repeats "
            "FROM runs ORDER BY created_at ASC"
        )
        return {
            "projects": await connection.fetchval("SELECT count(*) FROM projects"),
            "slug": await connection.fetchval("SELECT slug FROM projects"),
            "users": await connection.fetchval("SELECT count(*) FROM users"),
            "members": await connection.fetch(
                "SELECT role FROM project_members ORDER BY created_at"
            ),
            "scenarios": await connection.fetchval("SELECT count(*) FROM scenarios"),
            "scenario_names": [
                row["name"]
                for row in await connection.fetch("SELECT name FROM scenarios ORDER BY name ASC")
            ],
            "traces": await connection.fetchval("SELECT count(*) FROM traces"),
            "trace_names": [
                row["name"]
                for row in await connection.fetch("SELECT name FROM traces ORDER BY name ASC")
            ],
            "runs": [dict(row) for row in runs],
            "run_count": await connection.fetchval("SELECT count(*) FROM runs"),
            "verdicts": await connection.fetchval("SELECT count(*) FROM verdicts"),
            "total_spend": await connection.fetchval(
                "SELECT coalesce(sum(cost_usd), 0) FROM run_items"
            ),
        }
    finally:
        await connection.close()


def test_users_and_members_cli_manage_accounts_and_sessions(
    clean_database: str,
    client_factory: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BV_DATABASE_URL", clean_database)

    created_project = runner.invoke(
        app, ["projects", "create", "CLI Project", "--slug", "cli-project"]
    )
    assert created_project.exit_code == 0, _text(created_project)
    project_id = created_project.output.split()[0]

    created_user = runner.invoke(
        app,
        ["users", "create", "--email", "Owner@Example.com", "--name", "Ada"],
        input=f"{PASSWORD}\n{PASSWORD}\n",
    )
    assert created_user.exit_code == 0, _text(created_user)
    assert "owner@example.com" in created_user.output
    assert PASSWORD not in _text(created_user)

    short = runner.invoke(
        app,
        ["users", "create", "--email", "short@example.com", "--name", "Short"],
        input="short\nshort\n",
    )
    assert short.exit_code == 2
    assert "at least 12 characters" in _text(short)

    duplicate = runner.invoke(
        app,
        ["users", "create", "--email", "owner@example.com", "--name", "Again"],
        input=f"{PASSWORD}\n{PASSWORD}\n",
    )
    assert duplicate.exit_code == 1
    assert "already exists" in _text(duplicate)

    viewer = runner.invoke(
        app,
        ["users", "create", "--email", "viewer@example.com", "--name", "Vee", "--password-stdin"],
        input=f"{PASSWORD}\n",
    )
    assert viewer.exit_code == 0, _text(viewer)

    listed = runner.invoke(app, ["users", "list"])
    assert listed.exit_code == 0, _text(listed)
    assert "owner@example.com" in listed.output
    assert "viewer@example.com" in listed.output
    assert "argon2" not in listed.output

    missing_user = runner.invoke(
        app,
        [
            "members",
            "add",
            project_id,
            "--email",
            "nobody@example.com",
            "--role",
            "member",
        ],
    )
    assert missing_user.exit_code == 1
    assert "create the account first" in _text(missing_user)

    bad_role = runner.invoke(
        app,
        ["members", "add", project_id, "--email", "owner@example.com", "--role", "admin"],
    )
    assert bad_role.exit_code == 2
    assert "role must be one of" in _text(bad_role)

    added_owner = runner.invoke(
        app,
        ["members", "add", project_id, "--email", "owner@example.com", "--role", "owner"],
    )
    assert added_owner.exit_code == 0, _text(added_owner)
    added_viewer = runner.invoke(
        app,
        ["members", "add", project_id, "--email", "viewer@example.com", "--role", "viewer"],
    )
    assert added_viewer.exit_code == 0, _text(added_viewer)

    duplicate_member = runner.invoke(
        app,
        ["members", "add", project_id, "--email", "viewer@example.com", "--role", "viewer"],
    )
    assert duplicate_member.exit_code == 1
    assert "already a member" in _text(duplicate_member)

    listed_members = runner.invoke(app, ["members", "list", project_id])
    assert listed_members.exit_code == 0, _text(listed_members)
    assert "owner" in listed_members.output
    assert "viewer@example.com" in listed_members.output

    promoted = runner.invoke(
        app,
        ["members", "set-role", project_id, "--email", "viewer@example.com", "--role", "member"],
    )
    assert promoted.exit_code == 0, _text(promoted)
    assert "viewer@example.com to member" in promoted.output

    last_owner = runner.invoke(
        app,
        ["members", "remove", project_id, "--email", "owner@example.com"],
    )
    assert last_owner.exit_code == 1
    assert "at least one owner" in _text(last_owner)

    removed = runner.invoke(app, ["members", "remove", project_id, "--email", "viewer@example.com"])
    assert removed.exit_code == 0, _text(removed)
    assert "removed viewer@example.com" in removed.output

    client = client_factory()
    login = client.post("/v1/auth/login", json={"email": "owner@example.com", "password": PASSWORD})
    assert login.status_code == 200, login.text
    assert client.get("/v1/auth/me").status_code == 200

    reset = runner.invoke(
        app,
        ["users", "set-password", "--email", "owner@example.com", "--password-stdin"],
        input=f"{NEW_PASSWORD}\n",
    )
    assert reset.exit_code == 0, _text(reset)
    assert "revoked 1 session(s)" in reset.output
    assert NEW_PASSWORD not in _text(reset)

    assert client.get("/v1/auth/me").status_code == 401
    old_login = client.post(
        "/v1/auth/login", json={"email": "owner@example.com", "password": PASSWORD}
    )
    assert old_login.status_code == 401
    new_login = client.post(
        "/v1/auth/login", json={"email": "owner@example.com", "password": NEW_PASSWORD}
    )
    assert new_login.status_code == 200, new_login.text


def test_retention_purge_cli_validates_settings_and_prints_report(
    clean_database: str,
    tenant_a: SeededProject,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BV_DATABASE_URL", clean_database)
    monkeypatch.setenv("BV_DEFAULT_RETENTION_DAYS", "0")
    invalid = runner.invoke(app, ["retention", "purge"])
    assert invalid.exit_code == 2
    assert "BV_DEFAULT_RETENTION_DAYS must be between 1 and 3650" in _text(invalid)

    monkeypatch.delenv("BV_DEFAULT_RETENTION_DAYS")
    missing = runner.invoke(app, ["retention", "purge", "--project", "not-a-uuid"])
    assert missing.exit_code == 2
    assert "not a valid UUID" in _text(missing)

    scoped = runner.invoke(app, ["retention", "purge", "--project", tenant_a.project_id])
    assert scoped.exit_code == 0, _text(scoped)
    report = json.loads(scoped.output)
    assert report == {
        "projects_scanned": 1,
        "traces_deleted": 0,
        "runs_deleted": 0,
        "idempotency_keys_deleted": 0,
        "audit_events_deleted": 0,
        "sessions_deleted": 0,
    }

    global_purge = runner.invoke(app, ["retention", "purge"])
    assert global_purge.exit_code == 0, _text(global_purge)
    global_report = json.loads(global_purge.output)
    assert global_report["projects_scanned"] == 1
    assert global_report["traces_deleted"] == 0


def test_demo_seed_cli_is_idempotent_and_populates_console(
    clean_database: str,
    client_factory: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BV_DATABASE_URL", clean_database)

    first = runner.invoke(
        app,
        ["demo", "seed", "--email", "Demo@Example.com", "--password-stdin"],
        input=f"{PASSWORD}\n",
    )
    assert first.exit_code == 0, _text(first)
    output = _text(first)
    assert "project:" in output
    assert "demo@example.com" in output
    assert "project=1 membership=1 user=1 scenarios=4 traces=2 runs=6" in output
    assert PASSWORD not in output

    counts = asyncio.run(_demo_counts(clean_database))
    assert counts["projects"] == 1
    assert counts["slug"] == "demo"
    assert counts["users"] == 1
    assert [row["role"] for row in counts["members"]] == ["owner"]
    assert counts["scenarios"] == 4
    assert counts["scenario_names"] == [
        "Book meeting with Dr. Rao",
        "No slot for Dr. Rao",
        "Refund ORD-1001",
        "Refund ORD-1003 (already refunded)",
    ]
    assert counts["traces"] == 2
    assert counts["trace_names"] == [
        "Demo calendar request",
        "Demo refund request ORD-1001",
    ]
    assert counts["run_count"] == 6
    assert counts["verdicts"] == 24
    assert [run["verdict"] for run in counts["runs"]] == [
        "pass",
        "regression",
        "pass",
        "regression",
        "pass",
        "pass",
    ]
    assert [run["regression_count"] for run in counts["runs"]] == [0, 1, 0, 2, 0, 0]
    assert all(run["scenario_count"] == 4 for run in counts["runs"])
    assert all(run["repeats"] == 3 for run in counts["runs"])
    assert float(counts["total_spend"]) == pytest.approx(0.1728)

    second = runner.invoke(app, ["demo", "seed", "--email", "demo@example.com"])
    assert second.exit_code == 0, _text(second)
    assert "project=0 membership=0 user=0 scenarios=0 traces=0 runs=0" in _text(second)
    assert "demo already seeded" in _text(second)
    again = asyncio.run(_demo_counts(clean_database))
    assert again["run_count"] == 6
    assert again["verdicts"] == 24

    client = client_factory()
    login = client.post("/v1/auth/login", json={"email": "demo@example.com", "password": PASSWORD})
    assert login.status_code == 200, login.text
    me = login.json()
    assert me["role"] == "owner"
    assert me["active_project_id"] is not None
    assert me["projects"][0]["slug"] == "demo"

    runs = client.get("/v1/runs")
    assert runs.status_code == 200, runs.text
    items = runs.json()["items"]
    assert [item["verdict"] for item in items] == [
        "pass",
        "pass",
        "regression",
        "pass",
        "regression",
        "pass",
    ]

    trends = client.get("/v1/trends")
    assert trends.status_code == 200, trends.text
    trend_items = trends.json()["items"]
    assert len(trend_items) == 4
    refund_trend = next(
        item for item in trend_items if item["scenario"]["name"] == "Refund ORD-1001"
    )
    assert refund_trend["total"] == 6
    assert refund_trend["totals"] == {
        "pass_count": 5,
        "regression_count": 1,
        "flaky_count": 0,
        "improved_count": 0,
    }
    assert [point["verdict"] for point in refund_trend["recent"]] == [
        "pass",
        "pass",
        "pass",
        "pass",
        "regression",
        "pass",
    ]


def test_demo_seed_cli_survives_changed_seed_content_on_existing_project(
    clean_database: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BV_DATABASE_URL", clean_database)

    first = runner.invoke(
        app,
        ["demo", "seed", "--email", "demo@example.com", "--password-stdin"],
        input=f"{PASSWORD}\n",
    )
    assert first.exit_code == 0, _text(first)

    changed_runs = tuple(
        replace(spec, name=f"{spec.name} refreshed") for spec in demo_module._DEMO_RUNS
    )
    original_refund_trace = demo_module._refund_trace_payload

    def changed_refund_trace() -> dict[str, Any]:
        payload = original_refund_trace()
        payload["name"] = "Demo refund request ORD-1001 refreshed"
        return payload

    monkeypatch.setattr(demo_module, "_DEMO_RUNS", changed_runs)
    monkeypatch.setattr(demo_module, "_refund_trace_payload", changed_refund_trace)

    second = runner.invoke(app, ["demo", "seed", "--email", "demo@example.com"])
    assert second.exit_code == 0, _text(second)
    assert "project=0 membership=0 user=0 scenarios=0 traces=0 runs=0" in _text(second)
    assert "demo already seeded" in _text(second)

    counts = asyncio.run(_demo_counts(clean_database))
    assert counts["run_count"] == 6
    assert counts["traces"] == 2
    assert counts["trace_names"] == [
        "Demo calendar request",
        "Demo refund request ORD-1001",
    ]


def test_demo_seed_cli_can_seed_a_read_only_viewer(
    clean_database: str,
    client_factory: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BV_DATABASE_URL", clean_database)

    rejected = runner.invoke(
        app,
        [
            "demo",
            "seed",
            "--email",
            "viewer@example.com",
            "--role",
            "admin",
            "--password-stdin",
        ],
        input=f"{PASSWORD}\n",
    )
    assert rejected.exit_code == 2
    assert "role must be one of" in _text(rejected)

    seeded = runner.invoke(
        app,
        [
            "demo",
            "seed",
            "--email",
            "viewer@example.com",
            "--role",
            "viewer",
            "--password-stdin",
        ],
        input=f"{PASSWORD}\n",
    )
    assert seeded.exit_code == 0, _text(seeded)
    assert "role=viewer" in _text(seeded)

    counts = asyncio.run(_demo_counts(clean_database))
    assert [row["role"] for row in counts["members"]] == ["viewer"]

    client = client_factory()
    login = client.post(
        "/v1/auth/login", json={"email": "viewer@example.com", "password": PASSWORD}
    )
    assert login.status_code == 200, login.text
    me = login.json()
    assert me["role"] == "viewer"
    project_id = me["active_project_id"]
    assert project_id is not None

    runs = client.get("/v1/runs")
    assert runs.status_code == 200, runs.text
    assert len(runs.json()["items"]) == 6

    denied = client.patch(
        "/v1/project/settings",
        json={"kill_switch": True},
        headers={"X-BV-Project-ID": project_id, "X-CSRF-Token": me["csrf_token"]},
    )
    assert denied.status_code == 403, denied.text
