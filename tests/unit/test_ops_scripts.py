"""Backup and restore script guards (syntax, header, checksum, non-interactive refusal)."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BACKUP = ROOT / "scripts" / "backup-postgres.sh"
RESTORE = ROOT / "scripts" / "restore-postgres.sh"
RENDER_START = ROOT / "scripts" / "render-start.sh"


def _find_usable_bash() -> str | None:
    candidates: list[str] = []
    if os.name == "nt":
        for git_bash in (
            r"C:\Program Files\Git\bin\bash.exe",
            r"C:\Program Files\Git\usr\bin\bash.exe",
            r"C:\Program Files (x86)\Git\bin\bash.exe",
        ):
            if Path(git_bash).is_file():
                candidates.append(git_bash)
    which_bash = shutil.which("bash")
    if which_bash and which_bash not in candidates:
        candidates.append(which_bash)

    for candidate in candidates:
        try:
            probe = subprocess.run(
                [candidate, "-c", "exit 0"],
                capture_output=True,
                check=False,
            )
        except OSError:
            continue
        if probe.returncode == 0:
            return candidate
    return None


BASH = _find_usable_bash()
pytestmark = pytest.mark.skipif(
    BASH is None, reason="usable bash is required to test shell scripts"
)


def _bash() -> str:
    assert BASH is not None
    return BASH


def _run(
    args: list[str],
    *,
    env: dict[str, str] | None = None,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [_bash(), *args],
        capture_output=True,
        text=True,
        input=input_text,
        env=env,
        check=False,
    )


def test_scripts_are_executable_and_parse() -> None:
    for script in (BACKUP, RESTORE, RENDER_START):
        if os.name != "nt":
            mode = script.stat().st_mode
            assert mode & stat.S_IXUSR, f"{script.name} should be executable"
        parsed = _run(["-n", str(script)])
        assert parsed.returncode == 0, parsed.stderr


def test_backup_requires_a_database_url_in_local_mode() -> None:
    env = {k: v for k, v in os.environ.items() if k not in {"BV_DATABASE_URL", "DATABASE_URL"}}
    env["BV_BACKUP_MODE"] = "local"
    result = _run([str(BACKUP)], env=env)
    assert result.returncode == 2
    assert "BV_DATABASE_URL" in result.stderr


def test_restore_rejects_non_pgdmp_files(tmp_path: Path) -> None:
    fake = tmp_path / "not-a-dump.dump"
    fake.write_text("hello world", encoding="utf-8")
    result = _run([str(RESTORE), str(fake), "--yes"])
    assert result.returncode == 2
    assert "missing PGDMP header" in result.stderr


def test_restore_rejects_checksum_mismatch_before_connecting(tmp_path: Path) -> None:
    fake = tmp_path / "tampered.dump"
    fake.write_bytes(b"PGDMP" + b"not really a dump")
    (tmp_path / "tampered.dump.sha256").write_text("0" * 64 + "  tampered.dump\n", encoding="utf-8")
    env = dict(os.environ)
    env["BV_BACKUP_MODE"] = "local"
    env["BV_DATABASE_URL"] = "postgresql://user:pass@127.0.0.1:1/never"
    result = _run([str(RESTORE), str(fake), "--yes"], env=env)
    assert result.returncode == 2
    assert "checksum mismatch" in result.stderr


def test_restore_requires_confirmation_when_not_interactive(tmp_path: Path) -> None:
    fake = tmp_path / "valid-header.dump"
    fake.write_bytes(b"PGDMP" + b"unverified body")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    pg_restore = bin_dir / "pg_restore"
    pg_restore.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    pg_restore.chmod(0o755)
    env = dict(os.environ)
    env["BV_BACKUP_MODE"] = "local"
    env["BV_DATABASE_URL"] = "postgresql://user:pass@127.0.0.1:1/never"
    env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    result = _run([str(RESTORE), str(fake)], env=env, input_text="")
    assert result.returncode == 2
    assert "refusing to restore non-interactively without --yes" in result.stderr
