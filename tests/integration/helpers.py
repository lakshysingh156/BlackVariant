"""Database helpers for integration tests."""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant.db import repositories, security_repositories
from blackvariant.db.session import create_engine, create_session_factory

REPO_ROOT = Path(__file__).resolve().parents[2]


def alembic_config(database_url: str) -> Config:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(REPO_ROOT / "migrations"))
    config.attributes["database_url"] = database_url
    return config


def upgrade_head(database_url: str) -> None:
    command.upgrade(alembic_config(database_url), "head")


def downgrade_base(database_url: str) -> None:
    command.downgrade(alembic_config(database_url), "base")


@dataclass(frozen=True)
class SeededProject:
    project_id: str
    key_id: str
    api_key: str


async def _with_session[T](database_url: str, fn: Callable[[AsyncSession], Awaitable[T]]) -> T:
    engine = create_engine(database_url)
    try:
        factory = create_session_factory(engine)
        async with factory() as session:
            return await fn(session)
    finally:
        await engine.dispose()


def seed_project(
    database_url: str, name: str, *, slug: str | None = None, key_name: str = "ci"
) -> SeededProject:
    async def run(session: AsyncSession) -> SeededProject:
        project = await repositories.create_project(session, name=name, slug=slug)
        key, plaintext = await repositories.create_api_key(
            session, project_id=project.id, name=key_name
        )
        return SeededProject(project_id=str(project.id), key_id=str(key.id), api_key=plaintext)

    return asyncio.run(_with_session(database_url, run))


def add_key(database_url: str, project_id: str, name: str = "extra") -> tuple[str, str]:
    async def run(session: AsyncSession) -> tuple[str, str]:
        key, plaintext = await repositories.create_api_key(
            session, project_id=uuid.UUID(project_id), name=name
        )
        return str(key.id), plaintext

    return asyncio.run(_with_session(database_url, run))


def seed_user(
    database_url: str,
    *,
    email: str,
    password: str = "correct horse battery staple",  # noqa: S107 - test fixture default
    name: str = "Test User",
) -> str:
    async def run(session: AsyncSession) -> str:
        user = await security_repositories.create_user(
            session, email=email, name=name, password=password
        )
        return str(user.id)

    return asyncio.run(_with_session(database_url, run))


def add_member(database_url: str, *, project_id: str, user_id: str, role: str) -> None:
    async def run(session: AsyncSession) -> None:
        await security_repositories.add_project_member(
            session,
            project_id=uuid.UUID(project_id),
            user_id=uuid.UUID(user_id),
            role=role,
        )

    asyncio.run(_with_session(database_url, run))


def truncate_all(database_url: str) -> None:
    async def run() -> None:
        engine = create_engine(database_url)
        try:
            async with engine.begin() as connection:
                await connection.execute(
                    text(
                        "TRUNCATE TABLE idempotency_keys, verdicts, steps, run_items, runs, "
                        "candidates, scenario_versions, scenarios, traces, provider_secrets, "
                        "audit_events, project_members, sessions, api_keys, projects, users "
                        "CASCADE"
                    )
                )
        finally:
            await engine.dispose()

    asyncio.run(run())
