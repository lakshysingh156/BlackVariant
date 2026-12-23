"""Shared fixtures for integration tests: real Postgres, migrated schema, clean state."""

import sys
from collections.abc import Iterator
from contextlib import suppress

import pytest
from docker.errors import NotFound
from fastapi.testclient import TestClient
from testcontainers.community.postgres import PostgresContainer

from blackvariant.api.app import create_app
from blackvariant.config import Settings
from tests.integration.helpers import SeededProject, seed_project, truncate_all, upgrade_head

TEST_REDIS_URL = "redis://127.0.0.1:1/0"


def pytest_configure(config: pytest.Config) -> None:
    if sys.platform == "win32":
        # On Windows the Proactor loop reports unclosed sockets from
        # TestClient portals only when GC collects them after the test; the
        # Linux CI loop does not. Suppress just that ResourceWarning noise.
        config.addinivalue_line(
            "filterwarnings",
            "ignore:(?s).*ResourceWarning.*unclosed.*:pytest.PytestUnraisableExceptionWarning",
        )


@pytest.fixture(scope="session")
def pg_container() -> Iterator[PostgresContainer]:
    container = PostgresContainer("postgres:16.16-alpine")
    container.start()
    try:
        yield container
    finally:
        with suppress(NotFound):
            container.stop()


@pytest.fixture(scope="session")
def database_url(pg_container: PostgresContainer) -> str:
    host = pg_container.get_container_host_ip()
    port = pg_container.get_exposed_port(5432)
    return (
        f"postgresql://{pg_container.username}:{pg_container.password}"
        f"@{host}:{port}/{pg_container.dbname}"
    )


@pytest.fixture(scope="session")
def migrated_database(database_url: str) -> str:
    upgrade_head(database_url)
    return database_url


@pytest.fixture
def clean_database(migrated_database: str) -> Iterator[str]:
    truncate_all(migrated_database)
    yield migrated_database
    truncate_all(migrated_database)


@pytest.fixture
def api_client(clean_database: str) -> Iterator[TestClient]:
    settings = Settings(
        environment="test",
        log_level="warning",
        database_url=clean_database,
        redis_url=TEST_REDIS_URL,
    )
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def tenant_a(clean_database: str) -> SeededProject:
    return seed_project(clean_database, "Tenant A", slug="tenant-a")


@pytest.fixture
def tenant_b(clean_database: str) -> SeededProject:
    return seed_project(clean_database, "Tenant B", slug="tenant-b")
