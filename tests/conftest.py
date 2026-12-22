from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from blackvariant.api.app import create_app
from blackvariant.config import Settings

TEST_DATABASE_URL = "postgresql://blackvariant:blackvariant@127.0.0.1:1/blackvariant"
TEST_REDIS_URL = "redis://127.0.0.1:1/0"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        environment="test",
        log_level="warning",
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
    )


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
