import asyncio

import pytest
from fastapi import FastAPI

import blackvariant.api.app as app_module


def test_startup_migrations_retry_and_seed_only_after_migration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[list[str], bytes | None]] = []
    results = iter([False, True, True])

    async def run_command(command: list[str], *, stdin: bytes | None = None) -> bool:
        calls.append((command, stdin))
        return next(results)

    async def no_wait(_delay: float) -> None:
        return None

    monkeypatch.setattr(app_module, "_run_startup_command", run_command)
    monkeypatch.setattr(app_module, "_STARTUP_MIGRATION_ATTEMPTS", 2)
    monkeypatch.setattr(app_module, "_STARTUP_MIGRATION_RETRY_SECONDS", 0)
    monkeypatch.setattr(asyncio, "sleep", no_wait)
    monkeypatch.setenv("BV_DEMO_PASSWORD", "a private bootstrap password")
    monkeypatch.setenv("BV_DEMO_EMAIL", "owner@example.com")
    monkeypatch.setenv("BV_DEMO_ROLE", "owner")
    app = FastAPI()
    app.state.startup_ready = False

    asyncio.run(app_module._run_startup_migrations(app))

    assert app.state.startup_ready is True
    assert calls == [
        (["alembic", "upgrade", "head"], None),
        (["alembic", "upgrade", "head"], None),
        (
            [
                "bv",
                "demo",
                "seed",
                "--email",
                "owner@example.com",
                "--slug",
                "blackvariant",
                "--role",
                "owner",
                "--password-stdin",
            ],
            b"a private bootstrap password",
        ),
    ]


def test_failed_startup_migrations_keep_service_unready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fail_command(_command: list[str], *, stdin: bytes | None = None) -> bool:
        return False

    async def no_wait(_delay: float) -> None:
        return None

    monkeypatch.setattr(app_module, "_run_startup_command", fail_command)
    monkeypatch.setattr(app_module, "_STARTUP_MIGRATION_ATTEMPTS", 2)
    monkeypatch.setattr(app_module, "_STARTUP_MIGRATION_RETRY_SECONDS", 0)
    monkeypatch.setattr(asyncio, "sleep", no_wait)
    monkeypatch.delenv("BV_DEMO_PASSWORD", raising=False)
    app = FastAPI()
    app.state.startup_ready = False

    asyncio.run(app_module._run_startup_migrations(app))

    assert app.state.startup_ready is False
