# Architecture

Status: Milestone 8 plus client-side provider adapters and console/CLI
enhancements. This document describes what exists in the repository today and
marks where later work plugs in. Nothing here claims behaviour that is not
implemented and tested.

## System in one paragraph

Blackvariant is regression testing for AI agents. The server stores traces,
scenarios, runs and verdicts. Agent replay runs in the user's own process
(`bv replay` / `bv compare` / the Python SDK) against simulated tools and fake
worlds; there is no server-side agent execution (ADR 0002). For a comparison,
the CLI replays a baseline and a candidate N times each, computes a local
preview verdict and can upload the per-repeat results to the API. `bv ci` runs
a suite of scenarios, uploads one combined run, writes Markdown/JUnit/JSON
reports and can upsert a GitHub PR comment. A local planted-regression
benchmark (`bv benchmark`) replays generated scenarios against the two
example agents to measure detection, false alarms, throughput and real side
effects. The server validates the untrusted
run payload, recomputes the statistical verdict per scenario and for the run,
stores everything project-scoped, and the web console reads it over REST. The
console signs in with cookie sessions and project roles; owners manage members,
spend controls, provider secrets, retention and audit history. Client-side
provider adapters (`blackvariant.providers`) support recording OpenAI,
Anthropic and deterministic mock model calls in the user's process; replay
stays deterministic against recorded calls and stateful fakes, and the server
makes no provider calls.

## Repository layout

```
src/blackvariant/
  config.py          pydantic-settings Settings (BV_* env vars, frozen)
  logging.py         structlog JSON pipeline with request context and redaction
  redaction.py       secret/URL redaction processor and helpers
  ids.py             UUIDv7 generator (RFC 9562, monotonic sequence)
  cli.py             Typer CLI (`bv init`, `bv doctor`, `bv users|members|projects|keys ...`,
                     `bv replay`, `bv compare`, `bv ci`, `bv benchmark`,
                     `bv retention purge`, `bv demo seed`)
  demo.py            deterministic public workspace seed (project, owner,
                     scenarios, traces, 6 runs)
  api/
    app.py           create_app factory, middleware stack, routers, engine lifespan
    deps.py          session dependency, Bearer API key or cookie-session auth,
                     CSRF checks, role guards, trusted client IP
    audit.py         request-scoped audit-event helper
    cursor.py        opaque keyset pagination cursor
    middleware.py    request id, access log, security headers/CSP, body cap, error capture
    errors.py        RFC 7807 problem+json error handlers
    health.py        /healthz and /readyz probes
    v1/              /v1 auth, project, traces, api-keys, scenarios, runs and trends
                     routers + schemas
  db/
    base.py          DeclarativeBase, naming conventions, timestamp mixin
    models.py        Project, ApiKey, Trace, IdempotencyKey, Scenario,
                     ScenarioVersion, Candidate, Run, RunItem, RunStep, Verdict,
                     User, ProjectMember, UserSession, AuditEvent, ProviderSecret
    session.py       async engine/session factory, URL normalisation
    repositories.py  project-scoped queries; idempotent traces/runs; verdicts;
                     spend/kill-switch/concurrency policy; retention selection
    security_repositories.py  accounts, sessions, memberships, audit events,
                     provider secrets, retention purge
  security/
    keys.py          API key generation/hashing/prefix
    passwords.py     argon2id hashing, timing-parity dummy verification
    sessions.py      session/CSRF token generation, hash/constant-time compare
    rate_limit.py    Redis fixed-window limiter and lease-based concurrency limiter
    secrets.py       AES-256-GCM SecretBox with project/provider AAD
  schemas/
    trace.py         trace schema v1, limits, parse_trace()
    scenario.py      scenario schema v1, checks, recorded calls, limits
    run.py           run upload schema v1, limits, parse_run()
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
  compare/
    verdict.py       flakiness score, verdict decision, run aggregation
    repeats.py       repeat runner, ScenarioComparisonResult, run payload builder
  reporting/
    suite.py         SuiteReport aggregation, report context, combined run payload
    markdown.py      escaped Markdown report renderer
    junit.py         JUnit XML report renderer; suite properties
    csv.py           CSV report rows with formula-injection neutralization
    github.py        GitHub REST PR comment validation and marker-based upsert
  benchmark/
    policies.py      deterministic refund/calendar candidate policies with one
                     planted fault or harmless switch
    scenarios.py     generated benchmark scenarios and 240 cases
    runner.py        run_benchmark() metrics from real compare_scenario runs
  sdk/
    recorder.py      Recorder, @bv.tool, model_call, redaction, sampling
    uploader.py      upload_trace() and upload_run() with idempotency keys
  providers/
    base.py          ProviderAdapter protocol, PinnedParams, ProviderError,
                     invoke_recorded() bridging adapters to bv.model_call
    http.py          OpenAIAdapter and AnthropicAdapter over httpx
    mock.py          MockProviderAdapter for zero-network tests and demos
  examples/
    refund_agent.py  scripted refund agent with fake get_order/refund_order
    refund_fakes.py  RefundWorldFake stateful fake world
    refund_scenario*.yaml  example scenarios
    calendar_agent.py  scripted calendar agent with fake get_availability/book_meeting
    calendar_fakes.py  CalendarWorldFake stateful fake world
    calendar_scenario*.yaml  example scenarios
migrations/          Alembic environment and versions
                     (0001_initial, 0002_scenarios, 0003_runs, 0004_security_controls)
tests/
  unit/              pure tests, run by default
  integration/       testcontainers Postgres 16 + Redis 8, run with -m integration
web/
  src/styles/        tokens.css (design tokens), base.css, console.module.css,
                     contrast + guard tests
  src/design/        design system primitives (Radix + CSS Modules)
  src/api/           typed fetch client, auth/project/run/scenario/trend endpoints
  src/lib/           cx, theme, session auth context, formatting, verdicts, diffing
  src/components/    AppShell, LoginScreen, CommandPalette, TrendSparkline,
                     VerdictDistributionBar, VerdictBadge, VerdictStrip, ...
  src/pages/         OverviewPage, RunsPage, RunDetailPage, ScenariosPage,
                     ScenarioEditorPage, ComparePage, TrendsPage,
                     ScenarioTrendsPage, SettingsPage, DesignLanguage
  src/test/          Vitest setup and console fixtures
  e2e/               Playwright smoke, auth, runs, settings and scenario/compare/trend flows
deploy/
  Dockerfile.api     multi-stage Python image, non-root uid 10001, migrates on start
  Dockerfile.web     Vite build served by Caddy 2.11, non-root uid 10001
  Caddyfile          SPA static serving, /v1 proxy to api:8000, baseline headers, console CSP
  Caddyfile.prod     TLS Caddy config with HSTS, console CSP and /v1 proxy
  compose.production.yml  postgres, redis, api, web production stack (only web publishes ports)
  env.production.example  documented production environment template
scripts/
  backup-postgres.sh  custom-format pg_dump + SHA-256 sidecar (local or Compose mode)
  restore-postgres.sh checksum/header guards, confirmation, pg_restore
action.yml           composite GitHub Action wrapping `bv ci` (env-only inputs)
docker-compose.yml   postgres, redis, minio, api, web for local development
docs/adr/            architecture decision records
docs/ci-and-reports.md  `bv ci`, reports, PR comments and Action reference
docs/operations.md   deployment, accounts, backups, retention and security operations
```

## Backend request path

1. `RequestContextMiddleware` (pure ASGI) assigns or accepts `X-Request-ID`
   (validated `[A-Za-z0-9._-]{1,64}`), binds it to structlog context, starts a
   monotonic timer and wraps the response.
2. Every response receives `X-Request-ID`, baseline security headers
   (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
   `Referrer-Policy: no-referrer`, `Permissions-Policy`), a CSP (`default-src
   'none'` for API routes, a relaxed docs CSP for `/v1/docs`), and
   `Cache-Control: no-store` for `/v1/*`.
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
database and Redis URL schemes, the base64 AES key length, and the exact-origin
CORS allowlist (no wildcard, path or userinfo). No secrets are read from code
or defaults. Security controls are configured through `BV_ENCRYPTION_KEY`,
`BV_CORS_ORIGINS`, `BV_TRUST_PROXY_HEADERS`, `BV_COOKIE_SECURE`,
`BV_SESSION_TTL_HOURS`, login/write rate limits, `BV_DEFAULT_RETENTION_DAYS`,
`BV_AUDIT_RETENTION_DAYS` and `BV_MAX_CONCURRENT_RUNS`.

### Logging and redaction

structlog emits JSON lines. `logging.py` adds a redaction processor that masks
secrets in log event values before serialisation. Raw trace content, scenario
payloads and run payloads are never logged; handlers feed only ids and sizes to
the logger.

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
Failures map to typed problem responses (413, 400, 422).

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
- `upload_trace(base_url, api_key, result)` and `upload_run(base_url, api_key,
  payload, idempotency_key=...)` POST JSON with a Bearer key and raise
  `UploadError` carrying the RFC 7807 problem.

The example agent (`examples/refund_agent.py`) uses a deterministic scripted
model with OpenAI-style tool calls and fake `get_order` / `refund_order`
tools, so it runs without network or API keys.

### API

All `/v1` routes require either `Authorization: Bearer bv_...` (API key,
project fixed by the key, member role) or a valid browser session cookie.
Cookie-authenticated unsafe methods additionally require `X-CSRF-Token`;
cookie sessions resolve their project from `X-BV-Project-ID` and the user's
membership role. Every route query is scoped to the resolved project.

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
`last_used_at` on use. Key creation is CLI-only (`bv projects create`,
`bv keys create`); the CLI reads `BV_DATABASE_URL`. Milestone 7 adds
CLI-managed user accounts and owner invitations via memberships, plus session
login for the console.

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
| `POST /v1/scenarios` | Validate YAML (`{"yaml": "..."}`) and create scenario version 1 (201) |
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

## Repeats, verdicts and runs (Milestone 3)

Contracts, limits and the wire format are documented in
[docs/runs-and-verdicts.md](runs-and-verdicts.md); decisions are in ADR 0008
and ADR 0009.

### Repeats and statistical verdict

`compare/repeats.py::run_repeats` replays one agent N times (default 5, 1-20).
Each repeat gets a fresh fake world from `initial_state`, a new recorder and a
clean conversation; agent and fakes callables are reused and must be
stateless. Each `RepeatRecord` carries the replay result, wall-clock
`latency_ms`, and `cost_usd` summed from optional `usage.cost_usd` values on
model-call steps. `compare_scenario` runs baseline and candidate, then calls
`compare/verdict.py::decide_verdict`.

`verdict.py` is pure and I/O-free:

- `flakiness_score = round(4 * p_b * (1 - p_b), 4)` in `[0, 1]` from baseline
  pass rate.
- Stable baseline (`p_b` in `{0, 1}`): `noise_margin = 0`; lower candidate
  pass rate is `regression`, higher is `improved`, equal is `pass`.
- Mixed (flaky) baseline: `noise_margin = z * sqrt(p_b(1-p_b)/n_b +
  p_c(1-p_c)/n_c)` with `z = 1.96` default. Delta below `-margin` is
  `regression`, above `+margin` is `improved`, otherwise `flaky` (quarantined).
- Only `regression` sets `blocks_release`. Run aggregation severity:
  `regression > flaky > improved > pass`; empty input raises `ValueError`.

Each `VerdictResult` includes counts, pass rates, score, margin and a readable
reason. Unit and Hypothesis property tests cover the boundaries and invariants.

### `bv compare` and upload

`bv compare <scenario.yaml>` takes `--baseline-agent` and `--candidate-agent`
(required), optional `--baseline-fakes`/`--candidate-fakes`, `--repeats`,
`--json`, and upload options `--scenario-id`, `--scenario-version`,
`--candidate-name`, `--candidate-description`, `--run-name`, `--api-url`
(`BV_API_URL`) and `--api-key` (`BV_API_KEY`). It prints a summary (or JSON),
optional uploaded run info, and exits 0 for non-regressions, 1 for regression
or upload failure, 2 for invalid input/config. `ScenarioComparisonResult.
to_run_payload` builds the run payload; `RunCreate` validates it before send;
`upload_run` POSTs with a fresh UUIDv7 `Idempotency-Key`. Local replay needs no
network or database; upload happens only with `--scenario-id`.

### Run upload schema

`schemas/run.py` defines strict v1 models (`extra="forbid"`). `parse_run`
enforces the 2 MiB byte cap, JSON parse, JSON depth 32, then validation:
50 scenarios max, 1-20 repeats, equal baseline/candidate repeats and one
repeat count across the run, unique scenario ids, 100 checks, 200 flags, 200
steps per repeat, 5,000 total steps, 50 metadata keys, bounded strings, step
and check indexes contiguous from 0, status/error consistency, and
`passed == (status == "ok" and all(checks passed))`. Step payloads reuse
`schemas/trace.py::Step`. The client never sends a verdict; the server
recomputes it.

### Runs API and storage

| Route | Behaviour |
|---|---|
| `POST /v1/runs` | Required `Idempotency-Key` (`[A-Za-z0-9._:-]{1,128}`), Bearer key, JSON body. 413 `run-too-large`, 400 `run-invalid-json` / `invalid-idempotency-key`, 422 `run-validation` / `run-too-deep` / `run-scenario-not-found`, 409 `idempotency-conflict`. Creates run (201) or replays 200 + `Idempotent-Replayed: true` for the same project/key/body |
| `GET /v1/runs` | Keyset pagination (`limit` 1-100, `cursor`), optional `verdict` filter, `order` `newest|oldest`; returns `items` + `next_cursor` |
| `GET /v1/runs/{id}` | Run summary plus per-scenario `verdicts`; 404 `run-not-found` when missing or owned by another project |

`repositories.store_run_idempotent` resolves scenario references inside the
caller's project (`scenario_version` defaults to `latest_version`) before
creating rows, computes each scenario verdict with `decide_from_counts` from
uploaded pass counts, aggregates the run verdict, and stores candidate, run,
run items, verdicts and step rows in one transaction. `idempotency_keys`
records the request hash and `run_id`. Migration `0003_runs` (reversible,
constraint-tested) adds `candidates`, `runs`, `run_items`, `steps`, `verdicts`
and `idempotency_keys.run_id` (`ON DELETE SET NULL`), with FKs, check
constraints and project-scoped indexes. Responses include
`blocks_release = (verdict == "regression")`. Every query takes the
authenticated `project_id`; integration tests cover idempotent replay,
conflict, missing/cross-project scenarios, cross-project run isolation and
route auth.

### Web console and same-origin API

React 19 + Vite + TypeScript strict, React Router (lazy routes), TanStack Query
for server state. Styling is CSS Modules over CSS variables in
`src/styles/tokens.css`; design decisions and component rules live in
`web/DESIGN.md`.

- Routes in Milestone 3: `/` redirects to `/runs`, `/runs` is the runs list,
  `/runs/:runId` is the detail view, `/__design` is the living design sheet.
  Milestone 4 adds the scenario, compare and trend routes listed below.
- `src/api/client.ts` uses relative `/v1` requests (`VITE_BV_API_URL` can
  override for a split deployment), sends the active project id and the CSRF
  token on unsafe requests (session cookies travel automatically), parses RFC
  7807 problems into `ApiError` with field errors and request id, and maps
  network or unreadable responses to clear messages.
- `src/lib/auth.tsx` bootstraps the current session from `GET /v1/auth/me`
  using the HttpOnly `bv_session` cookie, keeps the CSRF token in memory for
  the tab, and sends `X-CSRF-Token` on unsafe requests through the API client.
  The active project is selected in memory from `GET /v1/auth/me`
  (`active_project_id`, or the first membership); project selection is not
  written to `localStorage` or `sessionStorage`. Session and CSRF tokens never
  go to browser storage. The sidebar masks nothing secret (there is no
  key to mask), shows the signed-in user and project switcher, and Disconnect
  calls `POST /v1/auth/logout` and clears the query cache. A 401 clears local
  session state and returns to the login screen with an expiry notice. The
  owner settings screen lives at `/settings` (General, Spend, Members,
  Provider keys, Audit log) and viewers get a read-only gate.
- `/runs` uses `useInfiniteQuery` with cursor pagination, server-side verdict
  filter and sort menu, a dense table, and designed loading, empty (with a
  ready-to-edit `bv compare` example), error (request id + retry) and 401
  (back to login) states.
- `/runs/:runId` shows counts, verdict badge, release-block explanation and a
  scenario verdict table with client-side verdict filtering, loading and 404
  states.

## Scenario validation, comparison evidence and trends (Milestone 4)

Decisions are in ADR 0010. No new tables or migrations were required.

### Validation API

`POST /v1/scenarios/validate` accepts `{"yaml": "..."}` (1..131,072 chars at
the schema bound, strict model) and runs the same `parse_scenario_yaml` path as creation: safe
YAML loader with no anchors/aliases, core booleans, 128 KiB / 20k-node /
depth-32 caps and the strict scenario schema. It always returns HTTP 200 for
parse/validation outcomes with `valid`, `kind`
(`ok|too_large|invalid_yaml|too_deep|validation`), `message`, per-field
`errors` (`location`, `message`, `type`) and, when valid, a `summary` of name,
description, tags, user turns, checks, recorded calls and read/write tools.
Nothing is stored or executed; Python predicate checks are only checked as
strings.

### Comparison evidence API

`GET /v1/runs/{run_id}/scenarios/{scenario_id}` returns `{run, verdict,
baseline, candidate}`. The run is resolved inside the authenticated project
(`404 run-not-found`); the verdict row must exist for the scenario in that run
(`404 scenario-comparison-not-found`). `baseline` and `candidate` are the
stored run items ordered by `repeat_index` with status, passed, error, final
answer, step/check counts, cost, latency, checks, flags and replay steps. This
is the evidence behind the compare screen.

### Trends API

| Route | Behaviour |
|---|---|
| `GET /v1/scenarios/{id}/trends` | Scenario summary, lifetime `totals` and `total`, and keyset-paginated `TrendPointOut` rows newest-first by `(created_at, verdict_id)`; `limit` 1-100 (default 50), `cursor`; 404 `scenario-not-found`; 400 `invalid-cursor` |
| `GET /v1/trends` | Scenarios with at least one verdict ordered by `(latest_at, scenario_id)` newest-first; each item has `latest_at`, lifetime `total`/`totals`, `latest` point and up to 20 recent points newest-first; same pagination and 400 `invalid-cursor` |

Trend points carry verdict id, run id/name, candidate name, scenario
id/name/version, verdict, `blocks_release`, `quarantined`, repeats, pass counts
and rates, flakiness score, noise margin, reason and created time. Both queries
join through runs and filter by the authenticated `project_id`; scenarios with
no verdicts are excluded from the project list. Trends are read-only
projections computed from existing verdict/run rows.

### Web console

- Routes: `/` redirects to `/runs`; `/runs`; `/runs/:runId`;
  `/runs/:runId/scenarios/:scenarioId` (compare evidence); `/scenarios`;
  `/scenarios/new`; `/scenarios/:scenarioId` (editor); `/scenarios/:scenarioId/trends`;
  `/trends`; `/settings` (owner controls); `/__design` (design sheet). All
  routes are lazy-loaded under the same shell. Authentication is the Milestone
  7 cookie session (`LoginScreen`, `AuthProvider`); the M3/M4 `sessionStorage`
  API-key connection model is superseded.
- `/scenarios` lists scenarios with server-side tag filter and sort, cursor
  pagination, truncated tag lists, links to editor and trends, and designed
  loading/empty/error/401 states. Next-page failures keep the loaded rows and
  show an inline retry row instead of replacing the table.
- The shell provides a hidden-until-focused "Skip to content" link, moves focus
  to `<main>` on route changes, and respects the shared focus-ring and reduced
  motion rules.
- The editor is one page for `/scenarios/new` and `/scenarios/:scenarioId`:
  monospace YAML textarea with UTF-8 byte counter (131,072-byte cap matching
  the parser), 400 ms debounced validation against
  `POST /v1/scenarios/validate`, live validation card (per-field errors or
  summary), create / save-new-version actions (Ctrl/Cmd+S, invalid or oversized
  YAML disables saving, dirty edits prompt before unload and before in-app
  navigation with stay/discard), and immutable version history updated in place.
  The UI never executes YAML content.
- `/runs/:runId/scenarios/:scenarioId` shows the verdict summary and
  release-block line, independent baseline/candidate repeat selectors
  (defaulting to a passing baseline and failing candidate when available),
  per-variant stat cards and final answers, a checks table, a tool-call
  sequence diff aligned by longest common subsequence (`src/lib/diff.ts`),
  recursive argument diffs for matched calls (`diffJson`), and expandable
  replay steps whose payload is pretty-printed lazily on expand.
- `/trends` and `/scenarios/:scenarioId/trends` show totals, a DOM/CSS verdict
  strip drawn oldest to newest with an accessible label, paginated history
  tables, and links to the scenario, run and compare evidence. The table
  primitives handle horizontal overflow inside their own scroll container at
  tablet and mobile widths.
- No new web dependencies were added. The `web/src/api` layer adds typed
  scenario, validation, comparison and trend calls; pure diff/JSON helpers have
  unit tests; component tests cover loading, empty, error, pagination and 404
  states; Playwright covers the full create → version → trends → compare flow
  plus tablet (820 px) and mobile (390 px) overflow checks.
- The Vite dev server proxies `/v1` to `http://127.0.0.1:8000`
  (`VITE_BV_PROXY_TARGET` overrides). The production Caddy image serves the SPA
  from `/srv` and proxies `/v1/*` to `api:8000`, adding the same baseline
  security headers.

## CI suite, reports, PR comments and Action (Milestone 5)

Reference and usage are in [docs/ci-and-reports.md](ci-and-reports.md);
decisions are in ADR 0011. No server endpoint, table or migration changed.

- **`bv ci`**: accepts 1-50 scenario specs (`PATH` or
  `PATH=SCENARIO_UUID[@VERSION]`), requires all-upload or all-local specs and
  rejects duplicate ids before replay. It loads scenarios and local entry
  points once, runs `compare_scenario` per scenario (default 5 repeats, 1-20)
  and builds one `SuiteReport`. In upload mode it assembles one combined
  `RunCreate` payload (`reporting/suite.py::build_run_payload`), validates it
  locally and POSTs once to `/v1/runs` with a fresh UUIDv7 idempotency key.
  Upload failure still writes reports, prints the problem and exits `1`;
  regression exits `1`; invalid input/entry points exit `2`; PR comment failure
  warns on stderr and does not change the exit code.
- **Report projection**: `SuiteReport` aggregates per-scenario verdicts with
  the existing severity order and exposes counts, JSON dict, Markdown and
  JUnit renderings. `reporting/markdown.py` whitespace-collapses and escapes
  untrusted HTML/Markdown syntax and embeds only clean `http(s)` URLs.
  `reporting/junit.py` maps regression to `<failure>`, flaky to `<skipped>`,
  pass/improved to `<system-out>`, records verdict/candidate/run/upload
  properties and replaces XML-invalid control characters with U+FFFD.
  `bv compare` gained `--markdown`, `--junit` and `--web-url` and writes
  reports even when upload fails; its existing stdout/JSON behavior is
  preserved.
- **PR comment upsert** (`reporting/github.py`): posts the Markdown report with
  the hidden `<!-- blackvariant:pr-comment -->` marker through the GitHub REST
  API. It paginates comments, updates only a marked comment by the configured
  author login (default `github-actions[bot]`), ignores spoofed markers by
  other users, falls back from PATCH 403/404 to POST, validates repository/PR
  settings before replay, requires HTTPS for the API URL except loopback, and
  never puts the token in errors or logs. Comment failures are reported as a
  warning and in JSON output.
- **GitHub Action** (`action.yml`): one composite Bash step receives inputs via
  environment variables (including `BV_API_KEY` and `GITHUB_TOKEN`), resolves
  the CLI via `uv run --locked --with <action path> bv`, `uv run --with ...`,
  project `uv run bv`, or `bv` on `PATH`, passes scenario lines after `--`, and
  enables PR commenting only when toggle, PR number, token and repository are
  available. Manifest unit tests assert no direct `${{ inputs.* }}`
  interpolation, no API key in argv, and the expected inputs/outputs.
- **Verification**: unit tests cover suite aggregation, Markdown escaping,
  JUnit mapping, GitHub comment pagination/ownership/fallback/error handling
  and every `bv ci`/`bv compare` branch; an integration test drives `bv ci`
  with two uploaded scenarios through `CliRunner`, sends the generated payload
  to the real FastAPI app and PostgreSQL, and reads the stored run back. The
  composite Action is covered by manifest tests and local `uv --with` CLI
  execution; a GitHub-hosted Action run and live PR comment are still TODO to
  observe.

## Planted-regression benchmark (Milestone 6)

Reference, change catalogue and captured output are in
[docs/benchmark.md](benchmark.md); the decision is in ADR 0012. No server
endpoint, table or migration changed.

- **Second example agent**: `examples/calendar_agent.py` is a deterministic
  scripted agent with `get_availability` (read) and `book_meeting` (write),
  a scripted calendar model and `calendar_fakes.py::CalendarWorldFake`.
  `calendar_scenario.yaml` and `calendar_scenario_no_slots.yaml` replay the
  happy path and the fully booked day. Both example agents expose
  `real_side_effect_count()`, incremented only by their real write tools.
- **Cases**: `benchmark/scenarios.py::build_cases()` deterministically
  generates 240 `ScenarioDocument` cases: 120 planted regressions (12 changes x
  5 scenarios per agent) and 120 harmless changes (12 x 5 per agent). Refund
  cases vary order id, amount and prior refund; calendar cases vary dates,
  attendees, booked-slot patterns and include fully booked days. Checks cover
  tool calls, state, max steps 9 and answer prefixes; free-text refund reason
  and trailing sentence wording are deliberately not over-constrained.
- **Candidates**: `benchmark/policies.py` has a refund and calendar policy
  speaking the same OpenAI-style message contract and calling only the replay
  runner's simulated `tools` mapping. `fault` names plant regressions (wrong
  amount, skipped lookup/refund, double refund, wrong slot/attendee/day,
  no-slots booking, wrong final answer, etc.); `harmless` names change model
  labels/params, call ids, key order, free-text wording, duplicate reads, a
  planning step, answer suffix, message JSON formatting or scan order.
- **Runner**: `benchmark/runner.py::run_benchmark()` calls the real
  `compare_scenario` with each example's fake world and 3 repeats per side,
  aborts on any failing baseline repeat, computes detection and false-alarm
  rates from actual verdicts, throughput as scenario comparisons per minute of
  replay wall time and `real_side_effects` from the example agents' counter
  deltas. `bv benchmark` (also `python -m blackvariant.benchmark`,
  `make benchmark`) prints the JSON report; `--output` writes it.
- **Measured run on 2026-12-24** (throughput varies by machine): 240 scenarios,
  120/120 planted regressions detected, 0/120 harmless changes flagged, 1,440
  replay executions in 0.887 s (16,228.48 scenario comparisons/min), 0 real
  side effects. Unit tests assert dataset counts and these deterministic
  outcomes, plus a baseline-failure abort path. Limits: deterministic scripted
  agents, not real LLM providers; 100% detection reflects checks covering the
  planted faults.

## Security, accounts and operations (Milestone 7)

Decisions are in ADR 0013; deployment and operator procedures are in
[docs/operations.md](operations.md). Migration `0004_security_controls` adds
`users`, `project_members`, `sessions`, `audit_events`, `provider_secrets` and
project control columns (`kill_switch`, budget/retention/concurrency values).

- **Routes added:** `/v1/auth/login`, `/v1/auth/me`, `/v1/auth/logout`;
  `/v1/project/settings`, `/v1/project/retention/purge`, `/v1/project/members`
  (+ `/{user_id}`), `/v1/project/provider-secrets` (+ `/{provider}`),
  `/v1/project/audit`.
- **Authentication:** argon2id password hashing with timing-parity dummy
  verification; session tokens and CSRF tokens generated with `secrets`, with
  only the session token SHA-256 stored; cookie is HttpOnly, SameSite=Lax,
  Secure in production, with configurable TTL; logout revokes the row. API
  keys remain CLI-created for CI and authenticate as member. See `api/deps.py`.
- **Authorization:** viewer < member < owner; project selected from
  `X-BV-Project-ID` or a single membership; owner-only settings, membership,
  secret, purge and audit endpoints. Member/owner writes require the role
  threshold; all authenticated unsafe requests pass the per-project Redis
  write limit. Read routes for runs, scenario metadata and trends use
  `require_reader`, which also admits an anonymous guest for the single public
  project configured by `BV_PUBLIC_READ_PROJECT_SLUG` (ADR 0014); writes and
  sensitive reads never use it.
- **Rate limits/concurrency:** Redis Lua fixed-window limiter for login (IP +
  hashed email) and writes, plus ZSET lease limiter per project around
  `POST /v1/runs`; both fail closed with 503 and return 429 with `Retry-After`
  when exhausted. `X-Real-IP` is trusted only behind `BV_TRUST_PROXY_HEADERS`;
  Caddy overwrites it.
- **Spend/kill switch:** `POST /v1/runs` resolves the project row, applies
  idempotent replay first, then checks kill switch (403 `kill-switch-enabled`),
  per-run cost (402 `per_run_budget`), month-to-date cost (402
  `monthly_budget`) and concurrency lease (429 `run-concurrency-limit`).
  Cost is computed from run item `cost_usd`, which is client-reported by the
  local replay/providers process; the server executes no provider calls itself.
- **Provider secrets:** AES-256-GCM `SecretBox` with 32-byte env key, random
  12-byte nonce per write and AAD binding project + provider; only metadata is
  returned; missing key yields 503 `encryption-not-configured`.
- **Audit and retention:** project audit rows written in the same transaction
  as `trace.uploaded`, `scenario.created`, `scenario.version_added`,
  `run.uploaded`, `api_key.revoked`, project/member/settings/provider-secret
  actions and `retention.purged`; global `auth.login`/`auth.logout`. Retention
  purge deletes expired traces, runs, idempotency keys and (globally) dead
  sessions/old audit events while keeping scenarios and secrets. Triggered by
  the CLI, the owner endpoint, or the optional in-process scheduler
  (`BV_RETENTION_INTERVAL_SECONDS`, disabled at 0 and enabled in the production
  and Render templates).
- **Frontend:** `LoginScreen`, `AuthProvider`, session/CSRF wiring in the API
  client, project switcher, viewer read-only states and `SettingsPage` with
  Radix tabs/dialogs. Mocked Playwright flows cover login/logout, owner
  settings mutations with CSRF/project headers, mobile layout and the viewer
  gate.
- **Operations:** `deploy/compose.production.yml`, `deploy/Caddyfile.prod`,
  `deploy/env.production.example`, `deploy/Dockerfile.render`, `render.yaml`,
  `scripts/render-start.sh`, `scripts/backup-postgres.sh` and
  `scripts/restore-postgres.sh`; `bv demo seed` (with `--role viewer` for the
  public read-only workspace) for deterministic sample data. Compose/scripts
  are config/guard tested; the Render image and Blueprint are schema-validated
  and smoke-tested locally, and the Blueprint is deployed at
  https://blackvariant.onrender.com (see docs/deploy-render.md).

## Public read-only guest access (Milestone 8)

Decisions are in ADR 0014. Milestone 8 adds an opt-in anonymous reader for one
project without changing the database schema or migration history.

- **Configuration:** `BV_PUBLIC_READ_PROJECT_SLUG` (default `None`, disabled;
  normalized and validated as 3-60 lowercase letters, digits or hyphens),
  `BV_PUBLIC_READ_RATE_LIMIT` (default 300) and
  `BV_PUBLIC_READ_RATE_WINDOW_SECONDS` (default 60). Local Compose sets the
  slug to `blackvariant`; `render.yaml` uses `blackvariant`; production
  templates leave it off.
- **Dependency chain:** `require_reader` in `api/deps.py` delegates to the
  normal strict `_authenticate` path whenever an `Authorization` header or
  `bv_session` cookie is present. Only a request with neither may resolve
  `resolve_public_read_project(session, settings)` and receive a guest
  `AuthContext` (role `viewer`, `actor_type="guest"`, zero actor id) for that
  project. Invalid credentials never downgrade to guest.
- **Public routes:** runs list/detail/scenario comparison/CSV export, scenario
  list/detail/versions/version detail and project/scenario trends. Everything
  else, including raw traces, API keys, project settings, members, provider
  secrets, audit log and all writes, stays on `require_viewer` /
  `require_member` / `require_owner`.
- **Project scoping and limits:** a guest `X-BV-Project-ID` must match the
  public project (400 `invalid-project-id` for malformed, 403
  `project-access-denied` for another project). Guest reads consume a
  per-IP Redis fixed-window limit that fails closed with 503. Unknown or
  disabled public slugs leave guest reads at 401.
- **Discovery and console:** `GET /v1/auth/public` returns
  `{enabled, project, role}` with project id, name, slug and `viewer` role (or
  `enabled=false, project=null`). On anonymous boot the console fetches it and
  enters a read-only preview shell when enabled; the login screen offers
  "Browse <project> read-only" and sign-out returns to the preview.
- **Deployment:** `scripts/render-start.sh` passes
  `--slug "$BV_PUBLIC_READ_PROJECT_SLUG"` so the seeded public workspace matches
  the public slug; both the local Compose API and the Render Blueprint set it
  to `blackvariant`. `render-start.sh` defaults Uvicorn to port 10000 when
  `PORT` is not injected.

## Local runtime

`docker-compose.yml` runs postgres:16.16-alpine, redis:8.8-alpine, MinIO
(pinned Bitnami archive build; the official minio/minio image is no longer
published on Docker Hub), the API on :8000 and the web build on :8080. The API
container runs `alembic upgrade head` before starting and sets
`BV_PUBLIC_READ_PROJECT_SLUG=blackvariant` so the seeded workspace is readable
without an account (the Render Blueprint uses the same slug). The web container's Caddy config proxies `/v1/*` to
`api:8000`, so the console uses same-origin requests at
`http://localhost:8080`.

For production, `deploy/compose.production.yml` runs postgres, redis, api and
web with only Caddy publishing 80/443; `deploy/Caddyfile.prod` terminates TLS
and adds HSTS. The API runs read-only with all capabilities dropped. Secrets
and operator steps are documented in [docs/operations.md](operations.md).

For the hosted deployment, `render.yaml` builds `deploy/Dockerfile.render`
(Node-built console in `/app/web` plus the API image) and provisions Render
Postgres 16 and Key Value. `scripts/render-start.sh` runs migrations, seeds the
public workspace at the configured slug when `BV_DEMO_PASSWORD` is set, and
starts Uvicorn on port 10000 (or `$PORT`). `render.yaml` sets
`BV_PUBLIC_READ_PROJECT_SLUG=blackvariant`, so that workspace is readable
without signing in at https://blackvariant.onrender.com. With `BV_WEB_DIR` set,
`blackvariant.api.web` serves the built SPA on the same origin as `/v1` with
the console CSP; see [docs/deploy-render.md](deploy-render.md).

## Client-side provider adapters, CLI and console polish

After Milestone 8 the product added client-side instrumentation and console
workflow features without moving execution onto the server:

- **`blackvariant.providers`** — `ProviderAdapter` protocol, pinned
  `PinnedParams` (`temperature=0.0`, `seed=42`, `max_tokens=1024`,
  `timeout_seconds=30.0`), `invoke_recorded()` wrapping `bv.model_call`,
  zero-network `MockProviderAdapter`, and httpx-based `OpenAIAdapter`
  (`/chat/completions`, `OPENAI_API_KEY`) and `AnthropicAdapter` (`/messages`,
  `ANTHROPIC_API_KEY`). Errors raise `ProviderError`; unit tests use an
  `httpx.MockTransport` so the suite makes no outbound calls.
- **CLI** — `bv init` scaffolds a starter scenario and GitHub workflow without
  overwriting files by default; `bv doctor` checks Python version, database and
  API-key configuration and optional `/healthz` + `/readyz` probes with JSON
  output.
- **Console** — `/overview` mission-control page with an SVG replay matrix,
  recent runs, scenario health sparklines and verdict distribution bars;
  `Ctrl+K` / `⌘K` command palette; shared `TrendSparkline` and
  `VerdictDistributionBar` components; expanded runs and compare views.
- **Seeded workspace** — `bv demo seed` creates 6 runs across four scenarios
  and two traces, presented as the public workspace with product copy instead
  of "demo" labels.

## Not implemented yet

Milestone 8 is complete except the demo video script, which is deferred. The
Render Blueprint is live at https://blackvariant.onrender.com on Render's free
plans; see [docs/deploy-render.md](deploy-render.md) for free-tier caveats.

Also not implemented yet:

- The composite GitHub Action has not been exercised on a GitHub-hosted runner
  or against a live pull request; its manifest and local CLI invocation are
  tested. It does not create Checks API annotations or upload artifacts itself.
- Self-service signup, password-reset email, invitation email, SSO/MFA, a
  session-management UI and encryption-key rotation/re-encryption. Users/members
  are managed by CLI or owner endpoints. Retention purge runs via the CLI, the
  owner endpoint, or the optional single-process scheduler enabled by
  `BV_RETENTION_INTERVAL_SECONDS` in the production and Render templates; there
  is no separate worker-based scheduler or queue.
- Backup/restore scripts are guard-tested; a live dump-and-restore drill against
  a production database has not been run here. The self-hosted production
  Compose config is validated, not deployed publicly; the Render Blueprint is
  the hosted deployment.
- Server-side worker/arq jobs, SSE run progress, response caching keyed by
  provider/model/params/messages, server-side run timeouts and real provider
  spend metering. Verdict computation runs synchronously in `POST /v1/runs`;
  budgets and concurrency guard uploads using client-reported cost. Pinned
  sampling parameters exist in the client-side `PinnedParams` adapter config.
- Server-side LLM provider execution, optional LLM judge checks and
  LLM-simulated users (later/v1.5). Client-side `blackvariant.providers`
  adapters exist for OpenAI, Anthropic and mock recording, but the server makes
  no model calls, provider secrets are stored but unused server-side, and
  replay is deterministic against fakes and recorded calls.
- S3/MinIO offloading of objects over 256 KiB; traces and run payloads are
  stored inline (oversize traces are rejected, ADR 0004; runs are capped at
  2 MiB, ADR 0009). Comparison evidence is returned inline for one scenario in
  one run.
- There is no `bv scenarios` CLI; scenario creation and versioning happen
  through the console editor or the HTTP API. The editor does not provide YAML
  completion or syntax highlighting, and trends reflect stored rows after any
  retention purge has removed old runs.
