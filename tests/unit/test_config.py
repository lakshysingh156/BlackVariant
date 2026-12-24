import base64
from collections.abc import Iterator
from typing import Any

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
    assert loaded.retention_interval_seconds == 0


def test_retention_interval_is_bounded() -> None:
    base: dict[str, Any] = {
        "database_url": "postgresql://u:p@h:5432/d",
        "redis_url": "redis://h:6379/0",
    }
    assert Settings(**base, retention_interval_seconds=3600).retention_interval_seconds == 3600
    with pytest.raises(ValidationError):
        Settings(**base, retention_interval_seconds=-1)
    with pytest.raises(ValidationError):
        Settings(**base, retention_interval_seconds=604801)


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


def _base_settings(**overrides: Any) -> Settings:
    return Settings(
        database_url="postgresql://u:p@h:5432/d",
        redis_url="redis://h:6379/0",
        **overrides,
    )


def test_security_defaults_and_secure_cookie_scheme() -> None:
    development = _base_settings()
    assert development.session_ttl_hours == 12
    assert development.login_rate_limit == 5
    assert development.login_rate_window_seconds == 300
    assert development.write_rate_limit == 120
    assert development.write_rate_window_seconds == 60
    assert development.default_retention_days == 30
    assert development.audit_retention_days == 365
    assert development.max_concurrent_runs == 8
    assert development.trust_proxy_headers is False
    assert development.oauth_enabled("google") is False
    assert development.oauth_enabled("github") is False
    assert development.allow_oauth_signup is False
    assert development.encryption_key is None
    assert development.encryption_key_bytes() is None
    assert development.secure_cookies is False

    test = _base_settings(environment="test")
    assert test.secure_cookies is False

    production = _base_settings(environment="production")
    assert production.secure_cookies is True
    assert _base_settings(environment="production", cookie_secure=False).secure_cookies is False
    assert _base_settings(cookie_secure=True).secure_cookies is True


def test_encryption_key_accepts_base64_and_urlsafe_32_bytes() -> None:
    raw = bytes(range(32))
    standard = base64.b64encode(raw).decode()
    urlsafe = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    padded_urlsafe = base64.urlsafe_b64encode(b"\xfb" * 32).decode().rstrip("=")

    assert _base_settings(encryption_key=standard).encryption_key_bytes() == raw
    assert _base_settings(encryption_key=urlsafe).encryption_key_bytes() == raw
    assert _base_settings(encryption_key=padded_urlsafe).encryption_key_bytes() == b"\xfb" * 32


@pytest.mark.parametrize(
    "value",
    [
        "not-base64!!",
        base64.b64encode(b"too short").decode(),
        base64.b64encode(b"x" * 33).decode(),
        base64.b64encode(b"").decode(),
    ],
)
def test_encryption_key_rejects_wrong_length_or_malformed_values(value: str) -> None:
    with pytest.raises(ValidationError, match="32 bytes"):
        _base_settings(encryption_key=value)


def test_cors_origins_normalize_and_deduplicate() -> None:
    loaded = _base_settings(
        cors_origins=(
            "https://console.example.com/",
            " https://console.example.com ",
            "http://localhost:5173",
        )
    )
    assert loaded.cors_origins == ("https://console.example.com", "http://localhost:5173")


@pytest.mark.parametrize(
    "origin",
    [
        "*",
        "console.example.com",
        "ftp://console.example.com",
        "https://console.example.com/app",
        "https://console.example.com?x=1",
        "https://console.example.com#frag",
        "https://user@console.example.com",
        "https://",
    ],
)
def test_cors_origins_reject_wildcards_paths_and_malformed_values(origin: str) -> None:
    with pytest.raises(ValidationError):
        _base_settings(cors_origins=(origin,))


@pytest.mark.parametrize(
    "overrides",
    [
        {"session_ttl_hours": 0},
        {"session_ttl_hours": 721},
        {"login_rate_limit": 0},
        {"login_rate_window_seconds": 0},
        {"write_rate_limit": 0},
        {"write_rate_window_seconds": 0},
        {"default_retention_days": 0},
        {"audit_retention_days": 3651},
        {"max_concurrent_runs": 0},
        {"max_concurrent_runs": 1001},
    ],
)
def test_security_limits_reject_out_of_range_values(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        _base_settings(**overrides)


def test_oauth_configuration_rejects_partial_or_wrong_provider_settings() -> None:
    with pytest.raises(ValidationError):
        _base_settings(google_oauth_client_id="client-id")
    with pytest.raises(ValidationError):
        _base_settings(
            github_oauth_client_id="client-id",
            github_oauth_client_secret="secret",
            github_oauth_redirect_uri="https://console.example.com/v1/auth/oauth/google/callback",
        )
    with pytest.raises(ValidationError):
        _base_settings(
            google_oauth_client_id="client-id",
            google_oauth_client_secret="secret",
            google_oauth_redirect_uri=(
                "https://console.example.com:not-a-port/v1/auth/oauth/google/callback"
            ),
        )


def test_oauth_configuration_accepts_exact_https_callback_and_local_development() -> None:
    production = _base_settings(
        environment="production",
        google_oauth_client_id="client-id",
        google_oauth_client_secret="secret",
        google_oauth_redirect_uri="https://console.example.com/v1/auth/oauth/google/callback",
    )
    assert production.oauth_enabled("google")
    assert production.oauth_enabled("github") is False

    development = _base_settings(
        github_oauth_client_id="client-id",
        github_oauth_client_secret="secret",
        github_oauth_redirect_uri="http://localhost:8080/v1/auth/oauth/github/callback",
    )
    assert development.oauth_enabled("github")


@pytest.mark.parametrize(
    "redirect_uri",
    [
        "http://console.example.com/v1/auth/oauth/google/callback",
        "https://console.example.com/v1/auth/oauth/github/callback",
        "https://console.example.com/v1/auth/oauth/google/callback?next=/",
    ],
)
def test_oauth_redirect_uri_rejects_insecure_or_unexpected_callback(
    redirect_uri: str,
) -> None:
    with pytest.raises(ValidationError):
        _base_settings(
            environment="production",
            google_oauth_client_id="client-id",
            google_oauth_client_secret="secret",
            google_oauth_redirect_uri=redirect_uri,
        )
