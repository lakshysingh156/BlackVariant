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
    assert directory.get_heads() == ["0002_scenarios"]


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
        "alembic_version",
    } <= tables

    downgrade_base(scratch_database)
    dropped = set(_list_tables(scratch_database))
    assert "projects" not in dropped
    assert "api_keys" not in dropped
    assert "traces" not in dropped
    assert "idempotency_keys" not in dropped
    assert "scenarios" not in dropped
    assert "scenario_versions" not in dropped

    upgrade_head(scratch_database)
    assert "traces" in _list_tables(scratch_database)
    assert "scenarios" in _list_tables(scratch_database)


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
        finally:
            await connection.close()

    asyncio.run(check())
