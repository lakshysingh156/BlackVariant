# BlackVariant

**Regression testing for AI agents.** Replay real runs against a prompt, model
or tool change, with fake tools and statistical checks, and block the pull
request if behaviour breaks.

Know what your agent will break before you ship the change.

## Status

Milestones 0 (foundations) and 1 (trace capture and ingest) are complete.
Every later milestone is listed below and marked when it lands.

| Milestone | Scope | Status |
|---|---|---|
| 0 | Repo structure, CI, linting, Docker Compose, design tokens and base components, SECURITY.md skeleton, ADR template | Done |
| 1 | Trace schema, SDK recorder, refund agent, upload API with auth | Done |
| 2 | Scenarios, YAML checks, simulated tools, matching interface, local replay runner | Not started |
| 3 | Repeats, verdicts, flaky detection, result upload, runs list and detail UI | Not started |
| 4 | Scenario compare, trends, scenario editor | Not started |
| 5 | CLI polish, GitHub Action, PR comments, JUnit and markdown reports | Not started |
| 6 | Planted-regression benchmark | Not started |
| 7 | Security hardening, spend controls, retention, audit log, backups, deploy, live demo | Not started |
| 8 | Final UI polish, accessibility audit, docs, demo video script, LICENSE | Not started |

What exists today:

- **Trace schema v1** (Pydantic v2 strict, discriminated `model_call` /
  `tool_call` steps) with size, JSON depth, step and string limits; one
  definition shared by SDK, API and storage (`src/blackvariant/schemas/trace.py`).
- **Python SDK** (`blackvariant.sdk`): `Recorder`, `@bv.tool`, `bv.model_call`,
  secret redaction at finalize, string truncation, sampling, and an uploader
  with idempotency keys (`upload_trace`).
- **Example refund agent** (`blackvariant.examples.refund_agent`) with fake
  `get_order` / `refund_order` tools and a deterministic scripted model, runnable
  as a module and covered end to end (record → upload → read back).
- **API** under `/v1`: `POST /v1/traces` (Bearer API key, required
  `Idempotency-Key`, RFC 7807 errors, 256 KiB cap), `GET /v1/traces` (cursor
  pagination, filters, ordering), `GET /v1/traces/{id}`, `GET /v1/api-keys`,
  `DELETE /v1/api-keys/{id}`. Every query is project-scoped.
- **Storage**: PostgreSQL 16 via SQLAlchemy 2 async + Alembic (`0001_initial`),
  UUIDv7 ids, project-scoped repositories. The API container runs
  `alembic upgrade head` before starting.
- **CLI** (`bv`): `bv projects create|list`, `bv keys create|list|revoke`
  (API key plaintext is shown once). Key creation is CLI-only in this milestone.
- FastAPI backend with environment-only settings, structured JSON logs with
  redaction, request ids, security headers, RFC 7807 errors, and `/healthz` +
  `/readyz` probes against real Postgres and Redis.
- Unit, property-based (Hypothesis) and integration tests (testcontainers
  Postgres 16 + Redis 8) with a combined coverage gate of 85%.
- Web workspace (React, Vite, TypeScript strict) with a dark-first design
  token system, Radix-based primitives, and a living design sheet at `/`
  (also `/__design`). The public landing page and app shell come later.
- Docker Compose stack: Postgres, Redis, MinIO, API and web (Caddy).
- CI: lint, format, types, unit + integration tests with combined coverage,
  build, e2e, pip-audit, npm audit, gitleaks, CodeQL, Dependabot.

Known gaps and deviations are tracked in [SECURITY.md](SECURITY.md) and
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), and in the ADRs under
[docs/adr](docs/adr).

## Quick start

Requirements: Python 3.12 (uv manages it), Node 24, Docker.

```bash
# Backend
uv sync
cp .env.example .env
uv run alembic upgrade head
uv run uvicorn blackvariant.api.app:create_app --factory --port 8000
```

Or run everything in containers (the API container migrates on startup):

```bash
docker compose up -d --build
# API: http://localhost:8000/healthz
# Web: http://localhost:8080
```

### Record and upload a trace (Milestone 1)

With Postgres reachable and the schema migrated (set `BV_DATABASE_URL`):

```bash
# 1. Create a project and an API key (the key is printed once).
uv run bv projects create "Demo"
uv run bv keys create <project-id> --name "laptop"

# 2. Run the example refund agent locally, record a trace and upload it.
export BV_API_URL=http://localhost:8000
export BV_API_KEY=bv_...
uv run python -m blackvariant.examples.refund_agent
```

The example prints the agent answer and trace size. It uploads only when both
`BV_API_URL` and `BV_API_KEY` are set; without them it just records locally.
`GET /v1/traces` with the same key lists what was stored.

## Verification commands

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest                 # unit tests (excludes integration)
uv run pytest -m integration  # testcontainers Postgres 16 + Redis 8
make test-cov                 # unit + integration with combined 85% coverage gate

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
