"""Migrations are reversible and constraints are enforced by the database itself."""

import asyncio
import uuid
from collections.abc import Iterator

import asyncpg
import pytest
from alembic.script import ScriptDirectory
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import create_async_engine

from blackvariant.db.session import to_asyncpg_url
from tests.integration.helpers import (
    alembic_config,
    downgrade_base,
    upgrade_head,
)

pytestmark = pytest.mark.integration


def _admin_url(database_url: str) -> str:
    return database_url.rsplit("/", 1)[0] + "/postgres"


async def _create_database(admin_url: str, name: str) -> None:
    connection = await asyncpg.connect(dsn=admin_url)
    try:
        await connection.execute(f'CREATE DATABASE "{name}"')
    finally:
        await connection.close()


async def _drop_database(admin_url: str, name: str) -> None:
    connection = await asyncpg.connect(dsn=admin_url)
    try:
        await connection.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = $1",
            name,
        )
        await connection.execute(f'DROP DATABASE IF EXISTS "{name}"')
    finally:
        await connection.close()


def _list_tables(database_url: str) -> list[str]:
    async def run() -> list[str]:
        engine = create_async_engine(to_asyncpg_url(database_url))
        try:
            async with engine.connect() as connection:
                return await connection.run_sync(
                    lambda sync_connection: inspect(sync_connection).get_table_names()
                )
        finally:
            await engine.dispose()

    return asyncio.run(run())


@pytest.fixture
def scratch_database(migrated_database: str) -> Iterator[str]:
    admin_url = _admin_url(migrated_database)
    name = f"bv_mig_{uuid.uuid4().hex[:12]}"
    asyncio.run(_create_database(admin_url, name))
    scratch_url = migrated_database.rsplit("/", 1)[0] + f"/{name}"
    try:
        yield scratch_url
    finally:
        asyncio.run(_drop_database(admin_url, name))


def test_single_head_revision() -> None:
    config = alembic_config("postgresql://unused/unused")
    directory = ScriptDirectory.from_config(config)
    assert directory.get_heads() == ["0005_oauth_identities"]


def test_fresh_upgrade_downgrade_and_reupgrade(scratch_database: str) -> None:
    upgrade_head(scratch_database)
    tables = set(_list_tables(scratch_database))
    assert {
        "projects",
        "api_keys",
        "traces",
        "idempotency_keys",
        "scenarios",
        "scenario_versions",
        "candidates",
        "runs",
        "run_items",
        "steps",
        "verdicts",
        "users",
        "project_members",
        "sessions",
        "audit_events",
        "provider_secrets",
        "oauth_identities",
        "alembic_version",
    } <= tables

    downgrade_base(scratch_database)
    dropped = set(_list_tables(scratch_database))
    for table in (
        "projects",
        "api_keys",
        "traces",
        "idempotency_keys",
        "scenarios",
        "scenario_versions",
        "candidates",
        "runs",
        "run_items",
        "steps",
        "verdicts",
        "users",
        "project_members",
        "sessions",
        "audit_events",
        "provider_secrets",
        "oauth_identities",
    ):
        assert table not in dropped

    upgrade_head(scratch_database)
    tables = set(_list_tables(scratch_database))
    assert "traces" in tables
    assert "scenarios" in tables
    assert "runs" in tables
    assert "verdicts" in tables
    assert "users" in tables
    assert "provider_secrets" in tables
    assert "oauth_identities" in tables


def test_database_enforces_constraints(scratch_database: str) -> None:
    upgrade_head(scratch_database)

    async def check() -> None:
        connection = await asyncpg.connect(dsn=scratch_database)
        try:
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO projects (id, name, slug) VALUES ($1, 'Bad', 'Not A Slug!')",
                    uuid.uuid4(),
                )

            project_id = uuid.uuid4()
            await connection.execute(
                "INSERT INTO projects (id, name, slug) VALUES ($1, 'Good', 'good-slug')",
                project_id,
            )

            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO projects (id, name, slug) VALUES ($1, 'Empty', $2)",
                    uuid.uuid4(),
                    "x",
                )

            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO projects (id, name, slug, monthly_budget_usd) "
                    "VALUES ($1, 'Negative budget', 'neg-budget', -1)",
                    uuid.uuid4(),
                )
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO projects (id, name, slug, max_cost_per_run_usd) "
                    "VALUES ($1, 'Negative run', 'neg-run', -0.01)",
                    uuid.uuid4(),
                )
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO projects (id, name, slug, retention_days) "
                    "VALUES ($1, 'Zero retention', 'zero-retention', 0)",
                    uuid.uuid4(),
                )
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO projects (id, name, slug, max_concurrent_runs) "
                    "VALUES ($1, 'Zero concurrency', 'zero-concurrency', 0)",
                    uuid.uuid4(),
                )

            user_id = uuid.uuid4()
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO users (id, email, name, password_hash) "
                    "VALUES ($1, 'Owner@Example.com', 'Owner', 'hash')",
                    uuid.uuid4(),
                )
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO users (id, email, name, password_hash) "
                    "VALUES ($1, 'empty@example.com', '', 'hash')",
                    uuid.uuid4(),
                )
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO users (id, email, name, password_hash) "
                    "VALUES ($1, 'nohash@example.com', 'No Hash', '')",
                    uuid.uuid4(),
                )
            await connection.execute(
                "INSERT INTO users (id, email, name, password_hash) "
                "VALUES ($1, 'owner@example.com', 'Owner', 'argon2id-hash')",
                user_id,
            )
            with pytest.raises(asyncpg.UniqueViolationError):
                await connection.execute(
                    "INSERT INTO users (id, email, name, password_hash) "
                    "VALUES ($1, 'owner@example.com', 'Dup', 'argon2id-hash')",
                    uuid.uuid4(),
                )

            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO project_members (project_id, user_id, role) "
                    "VALUES ($1, $2, 'admin')",
                    project_id,
                    user_id,
                )
            with pytest.raises(asyncpg.ForeignKeyViolationError):
                await connection.execute(
                    "INSERT INTO project_members (project_id, user_id, role) "
                    "VALUES ($1, $2, 'member')",
                    project_id,
                    uuid.uuid4(),
                )
            await connection.execute(
                "INSERT INTO project_members (project_id, user_id, role) VALUES ($1, $2, 'owner')",
                project_id,
                user_id,
            )
            with pytest.raises(asyncpg.UniqueViolationError):
                await connection.execute(
                    "INSERT INTO project_members (project_id, user_id, role) "
                    "VALUES ($1, $2, 'viewer')",
                    project_id,
                    user_id,
                )

            session_token_hash = "e" * 64
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO sessions (id, user_id, token_hash, csrf_token, expires_at) "
                    "VALUES ($1, $2, 'short', $3, now() + interval '1 hour')",
                    uuid.uuid4(),
                    user_id,
                    "f" * 40,
                )
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO sessions (id, user_id, token_hash, csrf_token, expires_at) "
                    "VALUES ($1, $2, $3, 'too-short', now() + interval '1 hour')",
                    uuid.uuid4(),
                    user_id,
                    session_token_hash,
                )
            session_id = uuid.uuid4()
            await connection.execute(
                "INSERT INTO sessions (id, user_id, token_hash, csrf_token, expires_at) "
                "VALUES ($1, $2, $3, $4, now() + interval '1 hour')",
                session_id,
                user_id,
                session_token_hash,
                "f" * 40,
            )
            with pytest.raises(asyncpg.UniqueViolationError):
                await connection.execute(
                    "INSERT INTO sessions (id, user_id, token_hash, csrf_token, expires_at) "
                    "VALUES ($1, $2, $3, $4, now() + interval '1 hour')",
                    uuid.uuid4(),
                    user_id,
                    session_token_hash,
                    "g" * 40,
                )

            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO audit_events (id, project_id, actor_type, action) "
                    "VALUES ($1, $2, 'robot', 'run.uploaded')",
                    uuid.uuid4(),
                    project_id,
                )
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO audit_events (id, project_id, actor_type, action) "
                    "VALUES ($1, $2, 'user', '')",
                    uuid.uuid4(),
                    project_id,
                )
            with pytest.raises(asyncpg.ForeignKeyViolationError):
                await connection.execute(
                    "INSERT INTO audit_events (id, project_id, actor_type, action) "
                    "VALUES ($1, $2, 'system', 'retention.purged')",
                    uuid.uuid4(),
                    uuid.uuid4(),
                )
            await connection.execute(
                "INSERT INTO audit_events (id, project_id, actor_type, action) "
                "VALUES ($1, $2, 'user', 'run.uploaded')",
                uuid.uuid4(),
                project_id,
            )

            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO provider_secrets (id, project_id, provider, label, nonce, "
                    "ciphertext) VALUES ($1, $2, 'gemini', 'key', 'nonce', 'cipher')",
                    uuid.uuid4(),
                    project_id,
                )
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO provider_secrets (id, project_id, provider, label, nonce, "
                    "ciphertext) VALUES ($1, $2, 'openai', '', 'nonce', 'cipher')",
                    uuid.uuid4(),
                    project_id,
                )
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO provider_secrets (id, project_id, provider, label, nonce, "
                    "ciphertext, key_version) VALUES ($1, $2, 'openai', 'key', 'nonce', "
                    "'cipher', 0)",
                    uuid.uuid4(),
                    project_id,
                )
            with pytest.raises(asyncpg.ForeignKeyViolationError):
                await connection.execute(
                    "INSERT INTO provider_secrets (id, project_id, provider, label, nonce, "
                    "ciphertext, created_by_user_id) "
                    "VALUES ($1, $2, 'openai', 'key', 'nonce', 'cipher', $3)",
                    uuid.uuid4(),
                    project_id,
                    uuid.uuid4(),
                )
            await connection.execute(
                "INSERT INTO provider_secrets (id, project_id, provider, label, nonce, "
                "ciphertext, created_by_user_id) "
                "VALUES ($1, $2, 'anthropic', 'primary', 'nonce', 'cipher', $3)",
                uuid.uuid4(),
                project_id,
                user_id,
            )
            with pytest.raises(asyncpg.UniqueViolationError):
                await connection.execute(
                    "INSERT INTO provider_secrets (id, project_id, provider, label, nonce, "
                    "ciphertext) VALUES ($1, $2, 'anthropic', 'duplicate', 'nonce2', 'cipher2')",
                    uuid.uuid4(),
                    project_id,
                )
            await connection.execute(
                "DELETE FROM sessions WHERE id = $1",
                session_id,
            )

            with pytest.raises(asyncpg.ForeignKeyViolationError):
                await connection.execute(
                    "INSERT INTO api_keys (id, project_id, name, key_prefix, key_hash) "
                    "VALUES ($1, $2, 'k', 'bv_x', $3)",
                    uuid.uuid4(),
                    uuid.uuid4(),
                    "0" * 64,
                )

            key_hash = "a" * 64
            api_key_id = uuid.uuid4()
            await connection.execute(
                "INSERT INTO api_keys (id, project_id, name, key_prefix, key_hash) "
                "VALUES ($1, $2, 'k', 'bv_x', $3)",
                api_key_id,
                project_id,
                key_hash,
            )
            with pytest.raises(asyncpg.UniqueViolationError):
                await connection.execute(
                    "INSERT INTO api_keys (id, project_id, name, key_prefix, key_hash) "
                    "VALUES ($1, $2, 'k2', 'bv_y', $3)",
                    uuid.uuid4(),
                    project_id,
                    key_hash,
                )

            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO traces (id, project_id, schema_version, name, agent_name, "
                    "status, step_count, size_bytes, payload, started_at) "
                    "VALUES ($1, $2, 1, 't', 'a', 'bogus', 0, 10, '{}', now())",
                    uuid.uuid4(),
                    project_id,
                )

            idempotency_id = uuid.uuid4()
            await connection.execute(
                "INSERT INTO idempotency_keys (id, project_id, key, request_hash) "
                "VALUES ($1, $2, 'same-key', $3)",
                idempotency_id,
                project_id,
                "b" * 64,
            )
            with pytest.raises(asyncpg.UniqueViolationError):
                await connection.execute(
                    "INSERT INTO idempotency_keys (id, project_id, key, request_hash) "
                    "VALUES ($1, $2, 'same-key', $3)",
                    uuid.uuid4(),
                    project_id,
                    "c" * 64,
                )

            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO scenarios (id, project_id, name, latest_version) "
                    "VALUES ($1, $2, 'Bad version', 0)",
                    uuid.uuid4(),
                    project_id,
                )
            with pytest.raises(asyncpg.ForeignKeyViolationError):
                await connection.execute(
                    "INSERT INTO scenarios (id, project_id, name, latest_version) "
                    "VALUES ($1, $2, 'Orphan', 1)",
                    uuid.uuid4(),
                    uuid.uuid4(),
                )

            scenario_id = uuid.uuid4()
            await connection.execute(
                "INSERT INTO scenarios (id, project_id, name, latest_version) "
                "VALUES ($1, $2, 'Refund', 1)",
                scenario_id,
                project_id,
            )
            with pytest.raises(asyncpg.ForeignKeyViolationError):
                await connection.execute(
                    "INSERT INTO scenario_versions (id, scenario_id, version, schema_version, "
                    "yaml, payload) VALUES ($1, $2, 1, 1, 'name: x', '{}')",
                    uuid.uuid4(),
                    uuid.uuid4(),
                )
            with pytest.raises(asyncpg.ForeignKeyViolationError):
                await connection.execute(
                    "INSERT INTO scenario_versions (id, scenario_id, version, schema_version, "
                    "yaml, payload, source_trace_id) "
                    "VALUES ($1, $2, 1, 1, 'name: x', '{}', $3)",
                    uuid.uuid4(),
                    scenario_id,
                    uuid.uuid4(),
                )
            await connection.execute(
                "INSERT INTO scenario_versions (id, scenario_id, version, schema_version, "
                "yaml, payload) VALUES ($1, $2, 1, 1, 'name: x', '{}')",
                uuid.uuid4(),
                scenario_id,
            )
            with pytest.raises(asyncpg.UniqueViolationError):
                await connection.execute(
                    "INSERT INTO scenario_versions (id, scenario_id, version, schema_version, "
                    "yaml, payload) VALUES ($1, $2, 1, 1, 'name: y', '{}')",
                    uuid.uuid4(),
                    scenario_id,
                )

            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    "INSERT INTO candidates (id, project_id, name) VALUES ($1, $2, '')",
                    uuid.uuid4(),
                    project_id,
                )
            candidate_id = uuid.uuid4()
            await connection.execute(
                "INSERT INTO candidates (id, project_id, name) VALUES ($1, $2, 'prompt-v2')",
                candidate_id,
                project_id,
            )

            run_insert = (
                "INSERT INTO runs (id, project_id, candidate_id, schema_version, name, verdict, "
                "scenario_count, repeats, pass_count, regression_count, flaky_count, "
                "improved_count) VALUES ($1, $2, $3, 1, 'Run', $4, $5, 5, $6, 0, 0, 0)"
            )
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    run_insert,
                    uuid.uuid4(),
                    project_id,
                    candidate_id,
                    "bogus",
                    1,
                    1,
                )
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    run_insert,
                    uuid.uuid4(),
                    project_id,
                    candidate_id,
                    "pass",
                    2,
                    1,
                )
            with pytest.raises(asyncpg.ForeignKeyViolationError):
                await connection.execute(
                    run_insert,
                    uuid.uuid4(),
                    project_id,
                    uuid.uuid4(),
                    "pass",
                    1,
                    1,
                )
            run_id = uuid.uuid4()
            await connection.execute(
                run_insert,
                run_id,
                project_id,
                candidate_id,
                "pass",
                1,
                1,
            )

            item_insert = (
                "INSERT INTO run_items (id, run_id, scenario_id, variant, repeat_index, status, "
                "passed, step_count, check_count, cost_usd) "
                "VALUES ($1, $2, $3, $4, $5, 'ok', true, 0, 0, $6)"
            )
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    item_insert,
                    uuid.uuid4(),
                    run_id,
                    scenario_id,
                    "bogus",
                    0,
                    None,
                )
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    item_insert,
                    uuid.uuid4(),
                    run_id,
                    scenario_id,
                    "baseline",
                    0,
                    "-1",
                )
            with pytest.raises(asyncpg.ForeignKeyViolationError):
                await connection.execute(
                    item_insert,
                    uuid.uuid4(),
                    uuid.uuid4(),
                    scenario_id,
                    "baseline",
                    0,
                    None,
                )
            run_item_id = uuid.uuid4()
            await connection.execute(
                item_insert,
                run_item_id,
                run_id,
                scenario_id,
                "baseline",
                0,
                "0.001",
            )
            with pytest.raises(asyncpg.UniqueViolationError):
                await connection.execute(
                    item_insert,
                    uuid.uuid4(),
                    run_id,
                    scenario_id,
                    "baseline",
                    0,
                    None,
                )

            step_insert = (
                "INSERT INTO steps (id, run_item_id, step_index, type, payload) "
                "VALUES ($1, $2, $3, $4, '{}')"
            )
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    step_insert,
                    uuid.uuid4(),
                    run_item_id,
                    0,
                    "bogus",
                )
            await connection.execute(
                step_insert,
                uuid.uuid4(),
                run_item_id,
                0,
                "model_call",
            )
            with pytest.raises(asyncpg.UniqueViolationError):
                await connection.execute(
                    step_insert,
                    uuid.uuid4(),
                    run_item_id,
                    0,
                    "tool_call",
                )

            verdict_insert = (
                "INSERT INTO verdicts (id, run_id, scenario_id, scenario_name, "
                "scenario_version, verdict, repeats, baseline_passed, candidate_passed, "
                "baseline_pass_rate, candidate_pass_rate, flakiness_score, noise_margin, "
                "reason) VALUES ($1, $2, $3, 'Refund', 1, $4, 5, $5, $6, $7, $8, 0, 0, 'ok')"
            )
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    verdict_insert,
                    uuid.uuid4(),
                    run_id,
                    scenario_id,
                    "bogus",
                    5,
                    5,
                    1.0,
                    1.0,
                )
            with pytest.raises(asyncpg.CheckViolationError):
                await connection.execute(
                    verdict_insert,
                    uuid.uuid4(),
                    run_id,
                    scenario_id,
                    "pass",
                    6,
                    5,
                    0.5,
                    0.5,
                )
            await connection.execute(
                verdict_insert,
                uuid.uuid4(),
                run_id,
                scenario_id,
                "pass",
                5,
                5,
                1.0,
                1.0,
            )
            with pytest.raises(asyncpg.UniqueViolationError):
                await connection.execute(
                    verdict_insert,
                    uuid.uuid4(),
                    run_id,
                    scenario_id,
                    "pass",
                    5,
                    5,
                    1.0,
                    1.0,
                )

            with pytest.raises(asyncpg.ForeignKeyViolationError):
                await connection.execute(
                    "INSERT INTO idempotency_keys (id, project_id, key, request_hash, run_id) "
                    "VALUES ($1, $2, 'run-key', $3, $4)",
                    uuid.uuid4(),
                    project_id,
                    "d" * 64,
                    uuid.uuid4(),
                )
            await connection.execute(
                "INSERT INTO idempotency_keys (id, project_id, key, request_hash, run_id) "
                "VALUES ($1, $2, 'run-key', $3, $4)",
                uuid.uuid4(),
                project_id,
                "d" * 64,
                run_id,
            )
        finally:
            await connection.close()

    asyncio.run(check())
