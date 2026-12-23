# Architecture

Status: Milestone 2. This document describes what exists in the repository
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
  cli.py             Typer CLI (`bv projects|keys ...`, `bv replay`)
  api/
    app.py           create_app factory, middleware stack, routers, engine lifespan
    deps.py          session dependency, Bearer API key auth (project-scoped)
    cursor.py        opaque keyset pagination cursor
    middleware.py    request id, access log, security headers, error capture
    errors.py        RFC 7807 problem+json error handlers
    health.py        /healthz and /readyz probes
    v1/              /v1 traces, api-keys and scenarios routers and schemas
  db/
    base.py          DeclarativeBase, naming conventions, timestamp mixin
    models.py        Project, ApiKey, Trace, IdempotencyKey, Scenario, ScenarioVersion
    session.py       async engine/session factory, URL normalisation
    repositories.py  project-scoped queries; idempotent traces; scenario versions
  schemas/
    trace.py         trace schema v1, limits, parse_trace()
    scenario.py      scenario schema v1, checks, recorded calls, limits
  scenarios/
    yaml_io.py       safe YAML parser/canonical dumper (no aliases, core booleans)
    builder.py       scenario draft from a trace
  sim/
    matching.py      strict/exact/fuzzy recorded-call matching
    simulator.py     ToolSimulator, handler map, side-effect guard, flags
    fakes.py         StatefulFake base class
    state.py         dotted state paths and JSON equality/containment
    checks.py        YAML check evaluation and local Python predicates
  replay/
    runner.py        local run_scenario(), entry point loading, ReplayResult
  sdk/
    recorder.py      Recorder, @bv.tool, model_call, redaction, sampling
    uploader.py      upload_trace() with idempotency keys
  examples/
    refund_agent.py  scripted refund agent with fake get_order/refund_order
    refund_fakes.py  RefundWorldFake stateful fake world
    refund_scenario*.yaml  example scenarios
migrations/          Alembic environment and versions (0001_initial, 0002_scenarios)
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

## Scenarios, simulation and local replay (Milestone 2)

The DSL, limits, matching rules and CLI output formats are documented in
[docs/scenario-yaml.md](scenario-yaml.md); decisions are in ADR 0006 and
ADR 0007.

### Scenario document and checks

`schemas/scenario.py` defines scenario v1 as data only: `name`, `description`,
`tags`, `user_turns`, `initial_state`, `tools` (`read`/`write`),
`simulation` (`strategy`, `unmatched`), `recorded_calls` and discriminated
`checks`. `scenarios/yaml_io.py` parses untrusted YAML with a `SafeLoader`
subclass that rejects anchors/aliases, replaces YAML 1.1 boolean/timestamp
resolvers with core-schema rules, caps input at 128 KiB and 20,000 nodes, and
enforces JSON depth 32 before strict Pydantic validation. Stored versions keep
canonical YAML (`dump_scenario_yaml`).

`scenarios/builder.py::scenario_from_trace` derives a draft from a trace: user
messages of the latest model call become `user_turns`, every tool step becomes
a `recorded_calls` entry, and observed tools default to `write` with optional
overrides.

`sim/checks.py` evaluates checks in order: `tool_called` (optional `args` with
`partial` or `exact` mode), `tool_not_called`, `state_equals` (dotted path into
the world state), `max_steps` (all replay steps), `answer_matches` (`re.search`)
and `python` (`package.module:function`). Python predicates are resolved only
by the local runner; the API validates the string format and never imports or
executes it.

### Simulated tools and safety guard

`sim/simulator.py::ToolSimulator` resolves calls in order: stateful fake,
recorded call matching (`sim/matching.py::match_tool_call`, strategies
`strict|exact|fuzzy`, first match wins and is consumed once), then the
unmatched policy. `fail` raises `UnmatchedToolCallError` and marks the run
fatal even if the agent catches it; `flag` records a flag and returns a
synthetic error result; `fallback` behaves like `flag` for `read` tools and
raises `RealSideEffectError` for `write` or unclassified tools. The simulator
holds no real tools and `ToolHandlerMap` routes every non-empty tool name to it,
so a real implementation is unreachable by construction. `sim/fakes.py::
StatefulFake` deep-copies `initial_state` into `self.state` and exposes
`tools()` to fake handlers; each replay gets a fresh instance.

### Local replay runner and CLI

`replay/runner.py::run_scenario` runs entirely in the local process: it records
steps through the SDK `Recorder`, drives the agent through each scripted user
turn, passes the simulated handler map, requires a string answer, captures
fatal simulator errors, computes the final world state and evaluates checks.
The agent contract is `agent(messages, *, tools) -> str`; fakes factories take
`initial_state` and return a `StatefulFake`. Entry points are loaded locally
from `package.module:function`; setup failures raise `ReplayConfigError`.

`bv replay <scenario.yaml> --agent ... [--fakes ...] [--json]` wraps the
runner without needing a database or API key. Exit codes: 0 pass, 1 failed
check or runtime error, 2 invalid scenario, entry point or fakes setup. The
result object contains `scenario`, `passed`, `status`, `error`,
`final_answer`, `steps`, `checks`, `flags` and `world_state`.

### Scenario API and storage

| Route | Behaviour |
|---|---|
| `POST /v1/scenarios` | Validate YAML and create scenario version 1 (201) |
| `POST /v1/scenarios/from-trace` | Build a scenario draft from a project trace (404 `trace-not-found`, 422 `scenario-build-failed`, 201) |
| `GET /v1/scenarios` | Keyset pagination (`limit`, `cursor`), `tag` filter, `order` `newest|oldest`; returns `items` + `next_cursor` |
| `GET /v1/scenarios/{id}` | Scenario summary plus its latest version (canonical YAML + parsed payload) |
| `POST /v1/scenarios/{id}/versions` | Append an immutable version (201); failed validation leaves `latest_version` untouched |
| `GET /v1/scenarios/{id}/versions` | Version metadata list (version, schema_version, source_trace_id, created_at) |
| `GET /v1/scenarios/{id}/versions/{version}` | One immutable version with YAML and payload |

Validation failures map to RFC 7807 problems: 413 `scenario-too-large`, 400
`scenario-invalid-yaml`, 422 `scenario-too-deep`, `scenario-validation` (with
per-field `errors`) and `scenario-build-failed`; missing rows map to 404
`scenario-not-found` / `scenario-version-not-found`. Migration `0002_scenarios`
adds `scenarios` (summary + `latest_version`) and insert-only
`scenario_versions` with unique `(scenario_id, version)`, FKs and check
constraints; `source_trace_id` is `ON DELETE SET NULL`. Every repository query
takes the authenticated `project_id`; integration tests cover cross-project
isolation and auth.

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

Everything beyond Milestone 2: repeats, verdicts, flaky detection and result
upload (M3), compare and trends and scenario editor (M4), CLI polish and GitHub
Action (M5), benchmark (M6), session auth, roles, provider key encryption,
spend controls, rate limits, retention, audit log, backups (M7), final a11y and
docs (M8). Runs list/detail UI is part of M3.
Also not implemented: LLM provider adapters, response caching, judge checks and
LLM-simulated users (later/v1.5), and S3 offloading of traces over 256 KiB
(oversize traces are rejected, ADR 0004). `src/blackvariant/compare/verdict.py`
is intentionally left for the project owner to implement in M3. Each item will
be documented here when it lands.
