# Architecture

Status: Milestone 0. This document describes what exists in the repository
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
  api/
    app.py           create_app factory, middleware stack, routers
    middleware.py    request id, access log, security headers, error capture
    errors.py        RFC 7807 problem+json error handlers
    health.py        /healthz and /readyz probes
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
  Dockerfile.api     multi-stage Python image, non-root uid 10001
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
published on Docker Hub), the API on :8000 and the web build on :8080.

## Not implemented yet

Everything beyond Milestone 0: trace schema and upload API (M1), scenarios and
simulator (M2), repeats and verdicts (M3), compare and trends (M4), CLI and
GitHub Action (M5), benchmark (M6), auth, provider key storage, spend controls
(M7), final a11y and docs (M8). Each will be documented here when it lands.
