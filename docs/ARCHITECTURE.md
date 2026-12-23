# Architecture

Status: Milestone 1. This document describes what exists in the repository
today and marks where later milestones plug in. Nothing here claims behaviour
that is not implemented and tested.

## System in one paragraph

Blackvariant is regression testing for AI agents. The server stores traces,
scenarios, runs and verdicts; it calls the configured LLM provider through one
interface with fake tools to replay a scenario; it compares the replayed
behaviour to the recorded baseline and produces a verdict. The server never
executes user agent code (ADR 0002).

## Repository layout

```
src/blackvariant/
  config.py          pydantic-settings Settings (BV_* env vars, frozen)
  logging.py         structlog JSON pipeline with request context and redaction
  redaction.py       secret/URL redaction processor and helpers
  ids.py             UUIDv7 generator (RFC 9562, monotonic sequence)
  cli.py             Typer CLI (`bv projects ...`, `bv keys ...`)
  api/
    app.py           create_app factory, middleware stack, routers, engine lifespan
    deps.py          session dependency, Bearer API key auth (project-scoped)
    cursor.py        opaque keyset pagination cursor
    middleware.py    request id, access log, security headers, error capture
    errors.py        RFC 7807 problem+json error handlers
    health.py        /healthz and /readyz probes
    v1/              /v1/traces and /v1/api-keys routers and response schemas
  db/
    base.py          DeclarativeBase, naming conventions, timestamp mixin
    models.py        Project, ApiKey, Trace, IdempotencyKey
    session.py       async engine/session factory, URL normalisation
    repositories.py  project-scoped queries; idempotent trace storage
  schemas/
    trace.py         trace schema v1, limits, parse_trace()
  security/
    keys.py          API key generation and SHA-256 hashing
  sdk/
    recorder.py      Recorder, @bv.tool, model_call, redaction, sampling
    uploader.py      upload_trace() with idempotency keys
  examples/
    refund_agent.py  scripted refund agent with fake get_order/refund_order
migrations/          Alembic environment and versions (0001_initial)
tests/
  unit/              pure tests, run by default
  integration/       testcontainers Postgres 16 + Redis 8, run with -m integration
web/
  src/styles/        tokens.css (design tokens), base.css, contrast + guard tests
  src/design/        design system primitives (Radix + CSS Modules)
  src/pages/         DesignLanguage.tsx, the living design sheet
  src/lib/           cx, theme controller
  e2e/               Playwright smoke tests
deploy/
  Dockerfile.api     multi-stage Python image, non-root uid 10001, migrates on start
  Dockerfile.web     Vite build served by Caddy 2.11, non-root uid 10001
  Caddyfile          static serving, SPA fallback, baseline headers
docker-compose.yml   postgres, redis, minio, api, web for local development
docs/adr/            architecture decision records
```

## Backend request path

1. `RequestContextMiddleware` (pure ASGI) assigns or accepts `X-Request-ID`
   (validated `[A-Za-z0-9._-]{1,64}`), binds it to structlog context, starts a
   monotonic timer and wraps the response.
2. Every response receives `X-Request-ID` and baseline security headers:
   `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
   `Referrer-Policy: no-referrer`.
3. The access log line `request.completed` is emitted on every request with
   method, path, status, duration_ms and request_id. Headers and bodies are
   never logged.
4. Unhandled exceptions are logged as `request.unhandled_exception` with stack
   trace and converted to an RFC 7807 `application/problem+json` 500 response
   without leaking internals, unless the response had already started.
5. Handled errors (HTTP exceptions, validation errors) are converted to
   `application/problem+json` with a stable `type` and `request_id`.

### Configuration

`Settings` reads `BV_*` environment variables only, is frozen, and validates
database and Redis URL schemes. No secrets are read from code or defaults.

### Logging and redaction

structlog emits JSON lines. `logging.py` adds a redaction processor that masks
secrets in log event values before serialisation. Raw trace content and
scenario payloads must never be logged; later milestones feed only ids and
sizes to the logger.

### Health probes

- `GET /healthz` returns `{"status": "ok"}` with 200. No dependency calls.
- `GET /readyz` checks Postgres (asyncpg connect + `SELECT 1`) and Redis
  (ping) with a 2s timeout each. It returns 200 `ready` or 503 `not_ready`
  with per-check `ok`, `latency_ms` and `error`. Error details are reduced to
  the exception class name.

## Trace capture and ingest (Milestone 1)

### Trace schema

`schemas/trace.py` is the single definition of a trace, shared by the SDK,
the API and storage (ADR 0004). A trace has `schema_version: 1`, agent info,
timestamps, status, optional tags/metadata, `final_answer`, and an ordered list
of steps discriminated by `type`:

- `model_call`: provider, model, params, OpenAI-style `messages`, assistant
  `response`, optional `usage` (tokens, cost), latency.
- `tool_call`: `tool_call_id`, name, arguments, result, `ok|error` status,
  error message, duration.

`parse_trace(raw)` enforces the 256 KiB byte cap, valid JSON, a maximum nesting
depth of 32 (iterative walk), then strict Pydantic validation (`extra="forbid"`).
Failures map to typed problem responses (413, 400 or 422).

### SDK

`blackvariant.sdk` runs inside the user's process:

- `Recorder(agent_name, ...).record(name)` sets a `ContextVar` active run;
  `@bv.tool` and `bv.model_call` append steps when a sampled run is active
  and are transparent otherwise. Recorder failures never raise into the agent.
- `finish(run)` redacts credentials (`redaction.redact_value` with key-name
  rules and credential regexes), truncates strings over 65,536 characters,
  validates, and returns `TraceResult(sampled, trace, skipped_reason,
  idempotency_key)`. Traces over the byte cap are skipped by default
  (`on_oversize="skip"`) or raise `TraceTooLargeError` (`"error"`).
- `upload_trace(base_url, api_key, result)` POSTs the trace with the
  idempotency key and raises `UploadError` carrying the RFC 7807 problem.

The example agent (`examples/refund_agent.py`) uses a deterministic scripted
model with OpenAI-style tool calls and fake `get_order` / `refund_order`
tools, so it runs without network or API keys.

### API

All `/v1` routes require `Authorization: Bearer bv_...` and are scoped to the
project that owns the key.

| Route | Behaviour |
|---|---|
| `POST /v1/traces` | Required `Idempotency-Key`; 201 on create, 200 + `Idempotent-Replayed: true` on replay, 409 on key reuse with a different body |
| `GET /v1/traces` | Keyset pagination (`limit`, `cursor`), filters `agent`, `status`, order `newest|oldest`; returns `items` + `next_cursor` |
| `GET /v1/traces/{id}` | Full stored trace payload or 404 `trace-not-found` |
| `GET /v1/api-keys` | Key metadata only (id, project, name, 12-char prefix, timestamps) |
| `DELETE /v1/api-keys/{id}` | Revokes a key in the caller's project |

Errors are `application/problem+json` with `urn:blackvariant:problem:*` types,
per-field `errors` for validation failures, and the request id.

### Storage and auth

SQLAlchemy 2 async with asyncpg. Tables `projects`, `api_keys`, `traces` and
`idempotency_keys` (migration `0001_initial`), with check constraints, FKs and
a unique `(project_id, key)` for idempotency (ADR 0005). The trace's derived
columns (`agent_name`, `step_count`, `final_answer`, ...) come from one place,
`repositories._trace_columns`. Repositories always take `project_id`, and the
integration tests prove tenant A cannot read tenant B's trace.

API keys are SHA-256 hashed at rest, shown once, revocable, and update
`last_used_at` on use. Key creation is CLI-only in M1
(`bv projects create`, `bv keys create`); the CLI reads `BV_DATABASE_URL`.

## Web application

React 19 + Vite + TypeScript strict, React Router for routes (lazy loaded),
TanStack Query for server state. Styling is CSS Modules over CSS variables in
`src/styles/tokens.css`; design decisions and component rules live in
`web/DESIGN.md`.

In Milestone 0 `/` and `/__design` both render the living design sheet. The
public landing page and signed-in app shell replace `/` in later milestones.

## Local runtime

`docker-compose.yml` runs postgres:16.16-alpine, redis:8.8-alpine, MinIO
(pinned Bitnami archive build; the official minio/minio image is no longer
published on Docker Hub), the API on :8000 and the web build on :8080. The API
container runs `alembic upgrade head` before starting uvicorn.

## Not implemented yet

Everything beyond Milestone 1: scenarios and simulator (M2), repeats and
verdicts (M3), compare and trends (M4), CLI polish and GitHub Action (M5),
benchmark (M6), session auth, roles, provider key storage, spend controls,
rate limits, retention (M7), final a11y and docs (M8). S3 offloading of traces
over 256 KiB is also not implemented; oversize traces are rejected (ADR 0004).
Each will be documented here when it lands.
