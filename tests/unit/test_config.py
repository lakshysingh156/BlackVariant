from collections.abc import Iterator

import pytest
from pydantic import ValidationError

from blackvariant.config import Settings, get_settings


@pytest.fixture(autouse=True)
def _clear_settings_cache() -> Iterator[None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_reads_every_value_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BV_ENVIRONMENT", "production")
    monkeypatch.setenv("BV_LOG_LEVEL", "debug")
    monkeypatch.setenv("BV_DATABASE_URL", "postgresql://u:p@db.internal:5432/app")
    monkeypatch.setenv("BV_REDIS_URL", "rediss://cache.internal:6380/1")

    loaded = get_settings()

    assert loaded.environment == "production"
    assert loaded.log_level == "debug"
    assert loaded.database_url == "postgresql://u:p@db.internal:5432/app"
    assert loaded.redis_url == "rediss://cache.internal:6380/1"


def test_missing_required_settings_name_the_missing_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("BV_DATABASE_URL", raising=False)
    monkeypatch.delenv("BV_REDIS_URL", raising=False)

    with pytest.raises(ValidationError) as excinfo:
        get_settings()

    message = str(excinfo.value)
    assert "database_url" in message
    assert "redis_url" in message


def test_defaults_apply_to_non_secret_settings() -> None:
    loaded = Settings(database_url="postgresql://u:p@h:5432/d", redis_url="redis://h:6379/0")

    assert loaded.environment == "development"
    assert loaded.log_level == "info"


@pytest.mark.parametrize(
    "bad_url",
    ["mysql://u:p@h:3306/d", "sqlite:///tmp/db.sqlite", "postgresql+asyncpg://u:p@h:5432/d"],
)
def test_database_url_must_be_postgres(bad_url: str) -> None:
    with pytest.raises(ValidationError, match="postgresql://"):
        Settings(database_url=bad_url, redis_url="redis://h:6379/0")


@pytest.mark.parametrize("bad_url", ["http://cache:6379", "cache:6379", "memcached://cache"])
def test_redis_url_must_be_redis(bad_url: str) -> None:
    with pytest.raises(ValidationError, match="redis://"):
        Settings(database_url="postgresql://u:p@h:5432/d", redis_url=bad_url)


def test_environment_is_restricted_to_known_values() -> None:
    with pytest.raises(ValidationError):
        Settings(
            environment="staging",
            database_url="postgresql://u:p@h:5432/d",
            redis_url="redis://h:6379/0",
        )


def test_settings_are_immutable() -> None:
    loaded = Settings(database_url="postgresql://u:p@h:5432/d", redis_url="redis://h:6379/0")

    with pytest.raises(ValidationError):
        loaded.log_level = "debug"  # type: ignore[misc]


def test_get_settings_is_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BV_DATABASE_URL", "postgresql://u:p@h:5432/d")
    monkeypatch.setenv("BV_REDIS_URL", "redis://h:6379/0")

    first = get_settings()
    second = get_settings()

    assert first is second
