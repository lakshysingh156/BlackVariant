# BlackVariant

**Regression testing for AI agents.** Replay real runs against a prompt, model
or tool change, with fake tools and statistical checks, and block the pull
request if behaviour breaks.

Know what your agent will break before you ship the change.

## Status

Milestone 0 (foundations) is complete. Nothing beyond foundations is built
yet; every later milestone is listed below and marked when it lands.

| Milestone | Scope | Status |
|---|---|---|
| 0 | Repo structure, CI, linting, Docker Compose, design tokens and base components, SECURITY.md skeleton, ADR template | Done |
| 1 | Trace schema, SDK recorder, refund agent, upload API with auth | Not started |
| 2 | Scenarios, YAML checks, simulated tools, matching interface, local replay runner | Not started |
| 3 | Repeats, verdicts, flaky detection, result upload, runs list and detail UI | Not started |
| 4 | Scenario compare, trends, scenario editor | Not started |
| 5 | CLI polish, GitHub Action, PR comments, JUnit and markdown reports | Not started |
| 6 | Planted-regression benchmark | Not started |
| 7 | Security hardening, spend controls, retention, audit log, backups, deploy, live demo | Not started |
| 8 | Final UI polish, accessibility audit, docs, demo video script, LICENSE | Not started |

What exists today:

- FastAPI backend with environment-only settings, structured JSON logs with
  redaction, request ids, security headers, RFC 7807 errors, and `/healthz` +
  `/readyz` probes against real Postgres and Redis.
- Unit tests and a testcontainers integration test against Postgres 16 and
  Redis 8.
- Web workspace (React, Vite, TypeScript strict) with a dark-first design
  token system, Radix-based primitives, and a living design sheet at `/`
  (also `/__design`). The public landing page and app shell come later.
- Docker Compose stack: Postgres, Redis, MinIO, API and web (Caddy).
- CI: lint, format, types, unit, integration, build, e2e, pip-audit,
  npm audit, gitleaks, CodeQL, Dependabot.

Known gaps and deviations are tracked in [SECURITY.md](SECURITY.md) and
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), and in the ADRs under
[docs/adr](docs/adr).

## Quick start

Requirements: Python 3.12 (uv manages it), Node 24, Docker.

```bash
# Backend
uv sync
cp .env.example .env
uv run uvicorn blackvariant.api.app:create_app --factory --port 8000

# Web
cd web && npm ci && npm run dev
```

Or run everything in containers:

```bash
docker compose up -d --build
# API: http://localhost:8000/healthz
# Web: http://localhost:8080
```

## Verification commands

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest                 # unit tests (excludes integration)
uv run pytest -m integration  # testcontainers Postgres 16 + Redis 8

cd web
npm run lint
npm run format:check
npm run typecheck
npm run test
npm run build
npm run test:e2e
```

## Repository layout

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Design

The web UI follows the contract in [web/DESIGN.md](web/DESIGN.md), paired with
the living sheet at `/__design`. Tokens, contrast checks and a CSS guard test
all live in `web/src/styles/`.

## Security

See [SECURITY.md](SECURITY.md) for the threat model and the honest status of
each control.

## License

Apache-2.0, added in Milestone 8.
