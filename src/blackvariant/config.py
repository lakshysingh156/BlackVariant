"""Runtime configuration. Values come from the environment only (BV_* variables)."""

import base64
import binascii
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["debug", "info", "warning", "error"]
Environment = Literal["development", "test", "production"]


def decode_encryption_key(value: str) -> bytes:
    """Decode a base64 32-byte key. Raises ValueError when malformed."""
    candidate = value.strip()
    padded = candidate + "=" * (-len(candidate) % 4)
    try:
        raw = (
            base64.urlsafe_b64decode(padded)
            if ("-" in candidate or "_" in candidate)
            else (base64.b64decode(padded, validate=True))
        )
    except (binascii.Error, ValueError) as exc:
        raise ValueError("must be base64-encoded 32 bytes") from exc
    if len(raw) != 32:
        raise ValueError("must decode to exactly 32 bytes")
    return raw


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BV_", extra="ignore", frozen=True)

    environment: Environment = "development"
    log_level: LogLevel = "info"

    database_url: str = Field(min_length=1)
    redis_url: str = Field(min_length=1)
    web_dir: str | None = None

    # Security controls. Optional values fall back to safe defaults per environment.
    encryption_key: SecretStr | None = None
    cors_origins: tuple[str, ...] = ()
    trust_proxy_headers: bool = False
    cookie_secure: bool | None = None
    session_ttl_hours: int = Field(default=12, ge=1, le=720)
    login_rate_limit: int = Field(default=5, ge=1, le=1000)
    login_rate_window_seconds: int = Field(default=300, ge=1, le=86400)
    write_rate_limit: int = Field(default=120, ge=1, le=100000)
    write_rate_window_seconds: int = Field(default=60, ge=1, le=3600)
    default_retention_days: int = Field(default=30, ge=1, le=3650)
    audit_retention_days: int = Field(default=365, ge=1, le=3650)
    # 0 disables scheduled retention. When positive, the API runs one global
    # purge at startup and then every N seconds in-process.
    retention_interval_seconds: int = Field(default=0, ge=0, le=604800)
    max_concurrent_runs: int = Field(default=8, ge=1, le=1000)
    run_migrations_on_startup: bool = False
    google_oauth_client_id: str | None = None
    google_oauth_client_secret: SecretStr | None = None
    google_oauth_redirect_uri: str | None = None
    github_oauth_client_id: str | None = None
    github_oauth_client_secret: SecretStr | None = None
    github_oauth_redirect_uri: str | None = None
    allow_oauth_signup: bool = False

    @field_validator("database_url")
    @classmethod
    def _require_postgres_url(cls, value: str) -> str:
        if not value.startswith(("postgresql://", "postgres://")):
            raise ValueError("must be a postgresql:// URL")
        return value

    @field_validator("redis_url")
    @classmethod
    def _require_redis_url(cls, value: str) -> str:
        if not value.startswith(("redis://", "rediss://")):
            raise ValueError("must be a redis:// or rediss:// URL")
        return value

    @field_validator("encryption_key", mode="after")
    @classmethod
    def _validate_encryption_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None:
            decode_encryption_key(value.get_secret_value())
        return value

    @field_validator("cors_origins")
    @classmethod
    def _validate_cors_origins(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        validated: list[str] = []
        for origin in value:
            cleaned = origin.strip().rstrip("/")
            if cleaned == "*":
                raise ValueError("wildcard origins are not allowed with credentialed requests")
            if not cleaned.startswith(("http://", "https://")):
                raise ValueError(f"origin {origin!r} must start with http:// or https://")
            remainder = cleaned.split("://", 1)[1]
            if "/" in remainder or "?" in remainder or "#" in remainder or "@" in remainder:
                raise ValueError(f"origin {origin!r} must not contain a path, query or userinfo")
            if not remainder:
                raise ValueError(f"origin {origin!r} is missing a host")
            validated.append(cleaned)
        return tuple(dict.fromkeys(validated))

    @field_validator(
        "google_oauth_client_id",
        "google_oauth_redirect_uri",
        "github_oauth_client_id",
        "github_oauth_redirect_uri",
        mode="before",
    )
    @classmethod
    def _normalize_oauth_text(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("must be a string")
        cleaned = value.strip()
        if not cleaned:
            return None
        return cleaned

    @field_validator(
        "google_oauth_client_secret",
        "github_oauth_client_secret",
        mode="before",
    )
    @classmethod
    def _normalize_oauth_secret(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        if not isinstance(value, str):
            raise ValueError("must be a secret string")
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def _validate_oauth_settings(self) -> "Settings":
        for provider in ("google", "github"):
            client_id = getattr(self, f"{provider}_oauth_client_id")
            client_secret = getattr(self, f"{provider}_oauth_client_secret")
            redirect_uri = getattr(self, f"{provider}_oauth_redirect_uri")
            configured = (
                client_id is not None,
                client_secret is not None,
                redirect_uri is not None,
            )
            if any(configured) and not all(configured):
                raise ValueError(
                    f"{provider} OAuth requires a client id, client secret and redirect URI"
                )
            if not all(configured):
                continue
            parsed = urlsplit(redirect_uri)
            try:
                _ = parsed.port
            except ValueError as exc:
                raise ValueError(f"{provider} OAuth redirect URI has an invalid port") from exc
            local_http = self.environment != "production" and parsed.hostname in {
                "localhost",
                "127.0.0.1",
                "::1",
            }
            if parsed.scheme != "https" and not (parsed.scheme == "http" and local_http):
                raise ValueError(f"{provider} OAuth redirect URI must use HTTPS")
            if (
                parsed.hostname is None
                or parsed.username is not None
                or parsed.password is not None
                or parsed.query
                or parsed.fragment
                or any(char.isspace() or ord(char) < 32 for char in redirect_uri)
                or parsed.path != f"/v1/auth/oauth/{provider}/callback"
            ):
                raise ValueError(
                    f"{provider} OAuth redirect URI must target its exact callback path"
                )
        return self

    def oauth_enabled(self, provider: Literal["google", "github"]) -> bool:
        return bool(
            getattr(self, f"{provider}_oauth_client_id")
            and getattr(self, f"{provider}_oauth_client_secret")
            and getattr(self, f"{provider}_oauth_redirect_uri")
        )

    @property
    def secure_cookies(self) -> bool:
        return (
            self.environment == "production" if self.cookie_secure is None else self.cookie_secure
        )

    def encryption_key_bytes(self) -> bytes | None:
        if self.encryption_key is None:
            return None
        return decode_encryption_key(self.encryption_key.get_secret_value())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # every field is populated from BV_* env vars
