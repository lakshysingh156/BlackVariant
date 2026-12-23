"""CLI bootstrap flow: project + key creation, listing, revocation, auth against API."""

import asyncio
import json
import uuid
from collections.abc import Iterator
from typing import Any

import asyncpg
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from blackvariant.cli import app
from blackvariant.config import get_settings
from blackvariant.security.keys import hash_api_key
from tests.factories import make_trace_payload

pytestmark = pytest.mark.integration

runner = CliRunner()


@pytest.fixture(autouse=True)
def _database_env(monkeypatch: pytest.MonkeyPatch, clean_database: str) -> Iterator[None]:
    monkeypatch.setenv("BV_DATABASE_URL", clean_database)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _text(result: Any) -> str:
    stderr = getattr(result, "stderr", "") or ""
    return f"{result.output}{stderr}"


def _create_project(name: str = "Demo") -> uuid.UUID:
    result = runner.invoke(app, ["projects", "create", name])
    assert result.exit_code == 0, _text(result)
    return uuid.UUID(result.output.split()[0])


def _create_key(project_id: uuid.UUID, name: str = "ci") -> tuple[uuid.UUID, str]:
    result = runner.invoke(app, ["keys", "create", str(project_id), "--name", name])
    assert result.exit_code == 0, _text(result)
    lines = result.output.splitlines()
    key_id = uuid.UUID(next(line.split()[1] for line in lines if line.startswith("id:")))
    plaintext = next(line.split("key:")[1].strip() for line in lines if line.startswith("key:"))
    return key_id, plaintext


def _key_row(key_id: uuid.UUID, database_url: str) -> tuple[str, Any]:
    async def run() -> tuple[str, Any]:
        connection = await asyncpg.connect(dsn=database_url)
        try:
            row = await connection.fetchrow(
                "SELECT key_hash, revoked_at FROM api_keys WHERE id = $1", key_id
            )
            assert row is not None
            return str(row["key_hash"]), row["revoked_at"]
        finally:
            await connection.close()

    return asyncio.run(run())


def test_project_and_key_bootstrap_flow_works_end_to_end(
    api_client: TestClient, clean_database: str
) -> None:
    project_id = _create_project("Demo")
    key_id, plaintext = _create_key(project_id, "ci")
    assert plaintext.startswith("bv_")

    # Only the hash is stored.
    stored_hash, revoked_at = _key_row(key_id, clean_database)
    assert stored_hash == hash_api_key(plaintext)
    assert plaintext not in stored_hash
    assert revoked_at is None

    listed = runner.invoke(app, ["projects", "list"])
    assert listed.exit_code == 0
    assert str(project_id) in listed.output
    assert "demo" in listed.output

    keys_listed = runner.invoke(app, ["keys", "list", str(project_id)])
    assert keys_listed.exit_code == 0
    assert str(key_id) in keys_listed.output
    assert plaintext not in keys_listed.output
    assert plaintext[:12] in keys_listed.output

    response = api_client.post(
        "/v1/traces",
        content=json.dumps(make_trace_payload()).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {plaintext}",
            "Idempotency-Key": "cli-bootstrap",
        },
    )
    assert response.status_code == 201
    assert response.json()["project_id"] == str(project_id)

    revoked = runner.invoke(app, ["keys", "revoke", str(key_id), "--project", str(project_id)])
    assert revoked.exit_code == 0
    assert f"revoked {key_id}" in revoked.output
    _, revoked_at_after = _key_row(key_id, clean_database)
    assert revoked_at_after is not None

    rejected = api_client.post(
        "/v1/traces",
        content=json.dumps(make_trace_payload()).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {plaintext}",
            "Idempotency-Key": "after-revoke",
        },
    )
    assert rejected.status_code == 401
    assert response.json()["id"]


def test_duplicate_slug_is_reported() -> None:
    _create_project("Demo")
    duplicate = runner.invoke(app, ["projects", "create", "Demo"])
    assert duplicate.exit_code == 1
    assert "already in use" in _text(duplicate)


def test_invalid_arguments_are_reported() -> None:
    bad_key = runner.invoke(app, ["keys", "create", "not-a-uuid"])
    assert bad_key.exit_code == 2
    assert "not a valid UUID" in _text(bad_key)

    missing_project = runner.invoke(app, ["keys", "create", str(uuid.uuid4())])
    assert missing_project.exit_code == 1
    assert "does not exist" in _text(missing_project)

    missing_key = runner.invoke(
        app, ["keys", "revoke", str(uuid.uuid4()), "--project", str(uuid.uuid4())]
    )
    assert missing_key.exit_code == 1
    assert "no API key" in _text(missing_key)
