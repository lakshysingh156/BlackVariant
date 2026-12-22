"""Runtime configuration. Values come from the environment only (BV_* variables)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["debug", "info", "warning", "error"]
Environment = Literal["development", "test", "production"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BV_", extra="ignore", frozen=True)

    environment: Environment = "development"
    log_level: LogLevel = "info"

    database_url: str = Field(min_length=1)
    redis_url: str = Field(min_length=1)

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


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # every field is populated from BV_* env vars
