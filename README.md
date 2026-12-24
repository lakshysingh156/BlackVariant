<p align="center">
  <img src="docs/assets/banner.svg" alt="Blackvariant — know what your agent will break before you ship the change." width="100%">
</p>

<h3 align="center">Deterministic replay and regression testing for AI agents.</h3>
<p align="center">
  Replay real agent runs against prompt, model, or tool changes with stateful fake worlds and statistical verdicts — block regressions in CI with zero live side effects.
</p>

<p align="center">
  <a href="https://github.com/lakshysingh156/BlackVariant/actions/workflows/ci.yml"><img src="https://github.com/lakshysingh156/BlackVariant/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/React-19-087EA4?style=flat-square&logo=react&logoColor=white" alt="React 19">
  <img src="https://img.shields.io/badge/PostgreSQL-16-4169E1?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL 16">
</p>

<p align="center">
  <a href="docs/ARCHITECTURE.md">Architecture</a> ·
  <a href="docs/scenario-yaml.md">Scenario YAML</a> ·
  <a href="docs/runs-and-verdicts.md">Runs &amp; verdicts</a> ·
  <a href="docs/ci-and-reports.md">CI &amp; reports</a> ·
  <a href="docs/benchmark.md">Benchmark</a> ·
  <a href="docs/operations.md">Operations</a> ·
  <a href="docs/deploy-render.md">Deploy on Render</a> ·
  <a href="SECURITY.md">Security</a> ·
  <a href="docs/adr">ADRs</a>
</p>

## What Blackvariant does

**Regression testing for AI agents.** Replay real runs against a prompt, model
or tool change, with fake tools and statistical checks, and block the pull
request if behaviour breaks.

A one-line prompt edit can fix nineteen refund flows and quietly break the
twentieth. Blackvariant captures how your Python agent actually behaves,
replays those runs against the change with every tool replaced by a controlled
fake, and repeats each scenario enough times to separate a real regression from
noise.

You get a verdict per scenario — **pass**, **regression**, **flaky** or
**improved** — with the evidence behind it. Only a regression blocks the
release.

## How it works

1. **Record** — instrument your Python agent with the SDK (`@bv.tool`,
   `bv.model_call`). Traces are redacted, capped and validated on your machine.
2. **Codify** — turn a trace into a scenario YAML file: scripted user turns,
   initial fake-world state, tool read/write classes, recorded tool results and
   success checks.
3. **Replay** — `bv compare` runs the baseline and candidate against fresh fake
   worlds, N times each. Write tools can only resolve to fakes.
4. **Decide** — upload the run. The server recomputes every verdict from pass
   counts, stores the evidence, and the console turns it into a compare diff and
   scenario trends.
5. **Gate** — `bv ci` runs a whole scenario suite, uploads one combined run,
   writes Markdown and JUnit reports, posts or updates a pull-request comment and
   exits non-zero on a regression. The composite GitHub Action wraps the same
   command.

<p align="center">
  <img src="docs/assets/architecture.svg" alt="Architecture: agent replay runs locally or in CI and uploads traces, scenarios and run results over HTTPS to the FastAPI server, which stores them in PostgreSQL and serves the web console. The server never executes agent code." width="100%">
</p>

The server never executes agent code. Replay, entry points and tool calls stay
in your process or CI job; the server only accepts validated data and evidence.

## Quick start

Requirements: Docker. For local CLI or web development: Python 3.12 (managed
by uv) and Node 24.

### One-click cloud demo (free)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/lakshaysingh156/BlackVariant)

The button opens a Render Blueprint that provisions a real Docker web service
serving the console + API on one origin, a PostgreSQL 16 database and a Render
Key Value (Valkey/Redis-compatible) instance on free plans, runs migrations and
seeds the synthetic `demo` project. Open the deployed URL and browse that
project **without an account** — reads are public and read-only; the viewer
login (`demo@example.com` / `blackvariant-readonly-demo`) is available if you
want a signed-in session. Free-plan caveats (spin-down, 30-day database expiry,
in-memory Key Value) and private-owner instructions are in
[docs/deploy-render.md](docs/deploy-render.md).

### Local

```bash
git clone https://github.com/lakshysingh156/BlackVariant.git && cd BlackVariant
cp .env.example .env
docker compose up -d --build
```

The console is at **http://localhost:8080**, the API health probe at
**http://localhost:8000/healthz**. Compose runs PostgreSQL 16, Redis 8, MinIO,
the API (migrating on start) and the web build behind Caddy, and sets
`BV_PUBLIC_READ_PROJECT_SLUG=demo` so the seeded demo project is readable
without signing in.

Run the example comparison locally — no database, API key or network needed:

```bash
uv sync
uv run bv compare src/blackvariant/examples/refund_scenario.yaml \
  --baseline-agent blackvariant.examples.refund_agent:replay_entrypoint \
  --candidate-agent blackvariant.examples.refund_agent:replay_entrypoint \
  --baseline-fakes blackvariant.examples.refund_fakes:make_fake_world \
  --candidate-fakes blackvariant.examples.refund_fakes:make_fake_world \
  --repeats 5
```

`bv compare` prints a per-scenario verdict and exits `1` only on a regression
(`--json` for the full result). The console supports guest read-only browsing
for the configured public project and email-and-password login for everything
else; there is no public signup. Seed a synthetic demo owner, project,
scenarios and history through the real repositories, then open
http://localhost:8080 — visitors can read the `demo` project right away, or
sign in with the seeded account:

```bash
export BV_DATABASE_URL=postgresql://blackvariant:blackvariant@localhost:5432/blackvariant
uv run bv demo seed --email demo@example.com
# Prompts for a hidden password (12+ characters), or pass --password-stdin.
# Add --role viewer for a read-only demo account.

# Guest read-only check, no credentials:
curl -fsS http://localhost:8000/v1/auth/public
curl -fsS http://localhost:8000/v1/runs
```

For CI or API access, create a project and an API key and provide the key to
`bv ci` through `BV_API_KEY`:

```bash
uv run bv projects create "Demo"
uv run bv keys create <project-id> --name "ci"
```

Accounts, memberships and API keys are managed from the CLI; the console
provides owner settings, members, provider-key storage, spend controls,
retention and the audit log. See [docs/operations.md](docs/operations.md) for
production deploy, backups, restore and account administration.

Scenario creation is also available through the API (see
[docs/runs-and-verdicts.md](docs/runs-and-verdicts.md) for an upload example)
and directly in the web console under **Scenarios → New scenario**.

## What's working today

- **Provider adapters & SDK** — a strict trace schema v1 with size, depth, step
  and string limits; `Recorder`, `@bv.tool`, `bv.model_call`, and
  `blackvariant.providers` (`MockProviderAdapter`, `OpenAIAdapter`,
  `AnthropicAdapter` with pinned sampling parameters); secret redaction,
  truncation and sampling; idempotent trace and run uploaders. Two
  deterministic example agents (refund and calendar, each with stateful fake
  worlds and scenarios) exercise record → upload → read back and replay.
- **Scenarios as YAML** — a data-only schema with user turns, fake-world state,
  read/write tool classification, recorded calls and checks (`tool_called`,
  `tool_not_called`, `state_equals`, `max_steps`, `answer_matches`, local-only
  Python predicates). Safe YAML parsing (no anchors or aliases, core booleans,
  128 KiB / 20k-node / depth-32 limits) and immutable, versioned storage.
- **Simulated tools and safety guard** — stateful fake worlds, recorded-result
  replay with strict/exact/fuzzy matching, and `fail` / `flag` / `fallback`
  unmatched policies. Write or unclassified tools never reach a real
  implementation; the guard raises `RealSideEffectError` instead.
- **Repeated replay and statistical verdicts** — baseline and candidate each
  replay N times (default 5) against fresh fakes. Verdicts use baseline
  flakiness (`4·p·(1−p)`), a 95% noise margin for mixed baselines, and flaky
  quarantine. Only a regression blocks the release.
- **Runs API, CLI and console** — `bv init`, `bv doctor`, `bv replay` and
  `bv compare`; validated run uploads (`POST /v1/runs`) where the server
  recomputes verdicts, enforces limits and idempotency; project-scoped `/v1`
  API with cursor pagination and RFC 7807 errors. The React console features an
  `/overview` mission-control view, `⌘K` / `Ctrl+K` command palette, inline
  verdict distribution bars and pass-rate sparklines, session cookies, light
  and dark themes, and full keyboard navigation.
- **Scenario editor, comparison and trends** — `POST /v1/scenarios/validate`
  validates YAML live without saving or executing it. The console creates and
  versions scenarios from YAML, diffs baseline vs candidate tool calls and
  arguments with per-repeat evidence and expandable replay steps, and shows
  per-scenario and project-wide verdict history with pagination and verdict
  strips.
- **CI, reports and pull-request gating** — `bv ci` replays a suite of 1-50
  scenarios, uploads one combined validated run with a permalink, writes
  escaped Markdown and JUnit XML reports (`--markdown`, `--junit`, `--json` for
  both `bv ci` and `bv compare`), and creates or updates a marked GitHub PR
  comment. Regression exits `1`; flaky quarantine does not block; upload and
  comment failures are reported without hiding local reports. The composite
  `action.yml` passes inputs through the environment and runs the CLI from a uv
  project or `PATH`. See [docs/ci-and-reports.md](docs/ci-and-reports.md).
- **Planted-regression benchmark** — `bv benchmark` runs 240 deterministic
  scenario comparisons across the refund and calendar example agents: 120
  planted regressions and 120 harmless changes (12 distinct changes per kind
  per agent, 5 scenario variations each), with 3 baseline + 3 candidate replays
  per case on fresh fake worlds. It reports detection rate, false-alarm rate,
  scenarios per minute and real side effects. See the captured run and metric
  definitions in [docs/benchmark.md](docs/benchmark.md).
- **Accounts, security and operations** — argon2id user accounts with HttpOnly,
  SameSite session cookies and per-session CSRF tokens; project roles
  (`owner`, `member`, `viewer`) with viewer read-only UX; Redis-backed login
  and write rate limits plus run-concurrency leases; owner settings for kill
  switch, monthly/per-run cost budgets, concurrency caps and retention; AES-256-GCM
  encrypted provider credentials (write-only, project/provider-bound AAD);
  cursor-paginated audit log; retention purge command; backup/restore scripts
  with checksum and confirmation guards; production Compose with Caddy TLS, HSTS
  and console CSP; idempotent `bv demo seed` for the synthetic demo.
- **Public read-only guest access** — `BV_PUBLIC_READ_PROJECT_SLUG` designates
  one project that anonymous visitors can read without login or signup: runs,
  comparison evidence, CSV export, scenarios and trends. Writes, raw traces,
  API keys, project settings, members, provider keys and audit stay
  authenticated; guest reads are per-IP rate-limited and invalid credentials
  never downgrade (ADR 0014).
- **Platform and quality gates** — FastAPI, SQLAlchemy 2 async, Alembic
  (`0001`–`0004`), PostgreSQL 16, Redis 8, React 19 + Vite + strict TypeScript,
  TanStack Query, Radix and CSS variables. CI runs ruff, mypy, pytest with a
  combined 85% coverage gate, Vitest, Playwright, ESLint, Prettier, pip-audit,
  npm audit, gitleaks, CodeQL and Dependabot.

## Status

Milestones 0 (foundations), 1 (trace capture and ingest), 2 (scenarios,
simulated tools and local replay), 3 (repeats, verdicts, run uploads and the
runs console), 4 (scenario editor, compare evidence and trends), 5 (CI
command, reports, PR comments and GitHub Action), 6 (planted-regression
benchmark), 7 (security hardening, spend controls, retention, audit log,
backups, deploy configuration and synthetic demo seed) and 8 (final UI
accessibility polish, docs, one-click Render Blueprint, LICENSE and public
read-only guest access) are complete. The demo video script is deferred for
now.

| Milestone | Scope | Status |
|---|---|---|
| 0 | Repo structure, CI, linting, Docker Compose, design tokens and base components, SECURITY.md skeleton, ADR template | Done |
| 1 | Trace schema, SDK recorder, refund agent, upload API with auth | Done |
| 2 | Scenarios, YAML checks, simulated tools, matching interface, local replay runner | Done |
| 3 | Repeats, verdicts, flaky detection, result upload, runs list and detail UI | Done |
| 4 | Scenario editor, compare screen, trend history and comparison/trends APIs | Done |
| 5 | CLI polish, GitHub Action, PR comments, Markdown, JUnit, CSV and JSON reports | Done |
| 6 | Planted-regression benchmark | Done |
| 7 | Security hardening, spend controls, retention, audit log, backups, deploy, live demo | Done (deployable stack and demo seed; no public demo host provisioned from this repo) |
| 8 | Final UI polish, accessibility audit, docs, one-click Render Blueprint, LICENSE, public read-only guest access | Done (demo video deferred) |

## Benchmark

Run the full planted-regression benchmark locally with one command:

```bash
uv run bv benchmark
```

One captured run on 2026-12-24 (headline fields; throughput varies with the
machine):

```text
"metrics": {
  "detection_rate": 1.0,
  "false_alarm_rate": 0.0,
  "scenarios_per_minute": 16228.48,
  "real_side_effects": 0
},
"counts": {
  "scenarios": 240,
  "planted_regressions": 120,
  "harmless_changes": 120,
  "detected_regressions": 120,
  "harmless_flagged_regression": 0,
  "replay_executions": 1440,
  "elapsed_seconds": 0.887
}
```

That is 120/120 planted regressions detected and 0/120 harmless changes
flagged across 240 generated scenario comparisons (120 refund, 120 calendar),
with 0 real side effects. The agents and models are deterministic scripted
examples, so the numbers measure Blackvariant's replay, check and verdict
pipeline rather than real LLM behaviour; see
[docs/benchmark.md](docs/benchmark.md) for the change catalogue, metric
definitions and honest limits.

## Honest limitations

- Live replay in `bv compare` / `bv ci` is designed around deterministic
  entrypoints and stateful fake worlds; `blackvariant.providers` provides
  `MockProviderAdapter`, `OpenAIAdapter`, and `AnthropicAdapter` for agent
  instrumentation, while server-side execution, response caching, and SSE
  progress remain intentionally out of scope (ADR 0002). Verdicts are computed
  synchronously in `POST /v1/runs`. Spend budgets and concurrency caps apply to
  the replay cost reported in uploaded runs, not provider invoices.
- The console uses HttpOnly session cookies and CSRF headers; no credential or
  CSRF token is kept in browser storage (only the active project id is stored
  in `localStorage`). Accounts, password resets and memberships are managed with
  the CLI; there is no public signup or self-service password reset. Anonymous
  visitors can read runs, scenarios, comparisons, exports and trends for the
  single project named by `BV_PUBLIC_READ_PROJECT_SLUG` (off by default; Compose
  and Render set it to `demo`). Raw traces, API keys, settings, members,
  provider secrets, audit and every write remain behind authentication, and
  guest reads are rate-limited per IP in Redis (failing closed). The console CSP
  allows inline styles for the CSS-variable/Radix runtime, while scripts
  remain same-origin only.
- Traces and run payloads are stored inline in PostgreSQL. S3/MinIO offloading
  for objects over 256 KiB is not wired yet; oversize payloads are rejected.
  Comparison evidence is returned inline for one scenario in one run.
- The scenario editor has no YAML autocomplete or syntax highlighting; it
  validates with the same parser as the save path. Trends are computed on read
  from stored verdicts; data older than the retention window is deleted only
  when `bv retention purge` runs (or an owner triggers a purge in Settings).
  The benchmark is synthetic and local: it covers two deterministic scripted
  example agents, not real LLM providers, model non-determinism or production
  latency, and its 100% detection means the generated scenario checks cover the
  planted faults.
- Markdown, JUnit XML, JSON, CSV and PR comments are available from CI; the run
  detail page and `GET /v1/runs/{id}/export.csv` also export stored runs as CSV.
  The composite GitHub Action is verified by manifest tests and local CLI/uv
  execution; it has not yet been observed on a GitHub-hosted runner or
  commenting on a live pull request. `bv ci` posts comments through the GitHub
  REST API and does not create Checks API annotations or upload artifacts
  itself.
- Redis powers login and write rate limits and run-concurrency leases (failing
  closed if unavailable); MinIO is still not on the active request path. The
  production Compose stack and CSP are validated by config/tests; back up/restore
  scripts are tested for syntax and safety guards, not against a live production
  database. The Render Blueprint and its Docker image are schema-validated and
  smoke-tested locally against Postgres and Key Value-style Redis, but a live
  Render service has not been provisioned from this workspace (clicking Deploy
  to Render requires your Render account). Render's free Postgres expires 30
  days after creation and free Key Value is in-memory; see
  [docs/deploy-render.md](docs/deploy-render.md).
- The demo video script is deferred for now; everything else in Milestone 8
  (accessibility polish, docs, Render Blueprint and `LICENSE`) is included.

## Documentation

- [Architecture](docs/ARCHITECTURE.md) — system design, request path, storage and
  exact current scope.
- [Scenario YAML](docs/scenario-yaml.md) — DSL, checks, matching rules and
  replay contracts.
- [Runs and verdicts](docs/runs-and-verdicts.md) — repeat semantics, verdict
  formulas, run payload and API limits.
- [CI and reports](docs/ci-and-reports.md) — `bv ci`, Markdown/JUnit/CSV/JSON
  reports, GitHub PR comments and the composite Action.
- [Benchmark](docs/benchmark.md) — generated regression and harmless-change
  cases, one-command metrics and captured results.
- [Operations](docs/operations.md) — production deploy, first account, demo
  seed, public read-only access, backups, restore, retention, spend controls
  and audit log.
- [Deploy on Render](docs/deploy-render.md) — one-click free Blueprint,
  no-account read-only demo, viewer login, free-tier caveats and local image
  reproduction.
- [Security](SECURITY.md) — threat model and the real status of each control.
- [ADRs](docs/adr) — decisions behind the single package, local replay, design
  system, schemas, idempotency, simulation, verdicts, security controls and
  public read-only access (ADR 0001–0014).
- [Web design contract](web/DESIGN.md) — tokens, primitives and rules; the
  living sheet is at `/__design`.

## Verification

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run pytest                 # unit tests
uv run pytest -m integration  # testcontainers Postgres 16 + Redis 8
make test-cov                 # unit + integration, combined 85% gate

cd web
npm run lint && npm run format:check && npm run typecheck
npm run test && npm run build && npm run test:e2e
```

## License

Apache-2.0; see [LICENSE](LICENSE).
