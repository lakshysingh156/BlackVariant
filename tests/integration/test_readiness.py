"""Integration tests against real Postgres 16 and Redis containers."""

from collections.abc import Iterator
from contextlib import suppress

import pytest
from docker.errors import NotFound
from fastapi.testclient import TestClient
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from blackvariant.api.app import create_app
from blackvariant.config import Settings

pytestmark = pytest.mark.integration


def _stop_ignoring_missing(container: PostgresContainer | RedisContainer) -> None:
    # The test stops containers itself to assert readiness flips; teardown
    # must tolerate the container already being gone.
    with suppress(NotFound):
        container.stop()


@pytest.fixture(scope="module")
def postgres() -> Iterator[PostgresContainer]:
    container = PostgresContainer("postgres:16.16-alpine")
    container.start()
    try:
        yield container
    finally:
        _stop_ignoring_missing(container)


@pytest.fixture(scope="module")
def redis() -> Iterator[RedisContainer]:
    container = RedisContainer("redis:8.8-alpine")
    container.start()
    try:
        yield container
    finally:
        _stop_ignoring_missing(container)


def _postgres_dsn(container: PostgresContainer) -> str:
    host = container.get_container_host_ip()
    port = container.get_exposed_port(5432)
    return (
        f"postgresql://{container.username}:{container.password}@{host}:{port}/{container.dbname}"
    )


def _redis_url(container: RedisContainer) -> str:
    host = container.get_container_host_ip()
    port = container.get_exposed_port(6379)
    return f"redis://{host}:{port}/0"


def test_readyz_follows_real_dependency_health(
    postgres: PostgresContainer, redis: RedisContainer
) -> None:
    settings = Settings(
        environment="test",
        log_level="warning",
        database_url=_postgres_dsn(postgres),
        redis_url=_redis_url(redis),
    )

    with TestClient(create_app(settings)) as client:
        healthy = client.get("/readyz")
        assert healthy.status_code == 200
        assert healthy.json()["status"] == "ready"
        assert healthy.json()["checks"]["postgres"]["ok"] is True
        assert healthy.json()["checks"]["redis"]["ok"] is True
        assert healthy.json()["checks"]["postgres"]["error"] is None

        postgres.stop()
        postgres_gone = client.get("/readyz")
        assert postgres_gone.status_code == 503
        body = postgres_gone.json()
        assert body["status"] == "not_ready"
        assert body["checks"]["postgres"]["ok"] is False
        assert body["checks"]["postgres"]["error"] is not None
        assert body["checks"]["redis"]["ok"] is True

        redis.stop()
        everything_gone = client.get("/readyz")
        assert everything_gone.status_code == 503
        body = everything_gone.json()
        assert body["checks"]["postgres"]["ok"] is False
        assert body["checks"]["redis"]["ok"] is False
