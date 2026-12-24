<p align="center">
  <img src="docs/assets/banner.svg" alt="Blackvariant — know what your agent will break before you ship the change" width="100%">
</p>

<h3 align="center">Know what your agent will break before you ship the change.</h3>

<p align="center">
  <strong>Deterministic replay and regression testing for AI agents.</strong><br>
  Replay real agent runs against a prompt, model, or tool change in stateful fake worlds —<br>
  then block CI only when a statistical verdict says behaviour truly regressed.
</p>

<p align="center">
  <a href="https://blackvariant.onrender.com"><img src="https://img.shields.io/badge/Live%20Console-blackvariant.onrender.com-16a34a?style=flat-square" alt="Live Console"></a>
  <a href="https://github.com/lakshysingh156/BlackVariant/actions/workflows/ci.yml"><img src="https://github.com/lakshysingh156/BlackVariant/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache_2.0-5865E8?style=flat-square" alt="Apache-2.0 License"></a>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/React-19-087EA4?style=flat-square&logo=react&logoColor=white" alt="React 19">
  <img src="https://img.shields.io/badge/PostgreSQL-16-4169E1?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL 16">
  <img src="https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white" alt="Docker Compose">
</p>

<p align="center">
  <a href="https://blackvariant.onrender.com"><b>Live Console</b></a> ·
  <a href="#product-tour"><b>Product Tour</b></a> ·
  <a href="#features"><b>Features</b></a> ·
  <a href="#quick-start"><b>Quick Start</b></a> ·
  <a href="#cli-reference"><b>CLI</b></a> ·
  <a href="#ci--github-action"><b>CI</b></a> ·
  <a href="#benchmark"><b>Benchmark</b></a> ·
  <a href="#security"><b>Security</b></a> ·
  <a href="docs/ARCHITECTURE.md"><b>Architecture</b></a> ·
  <a href="docs/deploy-render.md"><b>Deploy</b></a>
</p>

<p align="center">
  <a href="https://blackvariant.onrender.com">
    <img src="docs/assets/console-overview.png" alt="Blackvariant console overview: replay matrix, recent runs, scenario health and CLI quickstart" width="100%">
  </a>
</p>

---

## Why Blackvariant

A one-line prompt edit can fix nineteen refund flows and quietly break the twentieth. Pull-request review and a handful of unit tests cannot tell you whether your agent's real behaviour survived the change.

Blackvariant captures how your Python agent actually behaves, replays those runs against a proposed change with every tool replaced by a controlled fake, and repeats each scenario enough times to separate a real regression from noise. The result is a defensible verdict — `pass`, `regression`, `flaky`, or `improved` — that can block a pull request before a bad change reaches production.

- **No live side effects.** Write-classified tools must resolve to a fake. If a real implementation is reachable, replay raises `RealSideEffectError` and fails the run.
- **No vibes-based testing.** Each scenario runs N times (default `5`) and compares baseline pass rate against a 95% noise margin, so flaky baselines are quarantined instead of crying wolf.
- **No server-side agent execution.** Replay runs in your process or CI runner; Blackvariant stores and analyses the evidence. The server never imports or executes your agent code.

---

## Product tour

### Mission control

The `/overview` console gives an engineering team one screen for release confidence: the trace-replay matrix, latest runs, scenario health with pass-rate sparklines, verdict distribution, and copy-ready CLI quickstart. Press `Ctrl+K` / `⌘K` anywhere for the command palette.

### Replay diffs that explain the verdict

Every run opens into per-scenario verdicts. Open a scenario to see baseline vs. candidate steps side by side, JSON diffs, and the exact tool-call sequence that changed.

<table>
  <tr>
    <td width="50%"><img src="docs/assets/console-runs.png" alt="Runs list with verdicts, candidate labels and filters" width="100%"></td>
    <td width="50%"><img src="docs/assets/console-compare.png" alt="Scenario comparison with step and tool-call diffs" width="100%"></td>
  </tr>
  <tr>
    <td><b>Run history</b><br>Filter by verdict, scan pass-rate trends and open any permalinked run.</td>
    <td><b>Replay evidence</b><br>Side-by-side step diffs, tool-call diffs and the verdict reason, not just a red X.</td>
  </tr>
</table>

### Public read-only by default

The hosted console opens in a read-only workspace preview with no account required. Visitors can read runs, scenario verdicts, compare evidence, trends and CSV exports. Writes, API keys, raw traces, project settings, members, provider secrets and the audit log always require authentication and the right role.

---

## Features

| Capability | What it gives you |
| :--- | :--- |
| **Capture once** | `@bv.tool`, `bv.model_call` and `Recorder` record OpenAI-style messages, tool calls, arguments, results, usage and duration. Secrets are redacted before upload. |
| **Versioned YAML scenarios** | Scenarios are immutable, versioned documents with a check DSL for tool sequence, arguments, world state, final answer, step budgets and more. Validated live via `POST /v1/scenarios/validate`. |
| **Stateful fake worlds** | `StatefulFake` replaces read and write tools with a per-replay state machine. The recorder and replay runner share one trace schema, so local replays and uploaded runs exercise the same path. |
| **Statistical verdicts** | Scenarios repeat `1–20` times. Blackvariant computes baseline flakiness (`4·p·(1−p)`), a 95% noise margin and a verdict of `pass`, `regression`, `flaky` or `improved`. Only `regression` blocks. |
| **Mission-control console** | `/overview` replay matrix, `Ctrl+K` / `⌘K` command palette, run history, per-scenario compare diffs, verdict distribution bars, pass-rate sparklines, scenario editor and trends — dark and light themes with WCAG AA tokens. |
| **GitHub-native CI gate** | `bv ci` replays up to 50 scenarios, uploads one combined run, writes Markdown, JUnit XML, CSV and JSON reports, and upserts a PR comment through the composite GitHub Action. |
| **Provider adapters & SDK** | `blackvariant.providers` ships `MockProviderAdapter`, `OpenAIAdapter` and `AnthropicAdapter` with pinned sampling parameters (`temperature=0`, `seed=42`, bounded `max_tokens`). Calls happen in your process; the server never calls a model provider. |
| **Production controls** | Argon2id accounts, HttpOnly SameSite cookie sessions + CSRF tokens, RBAC (`owner` / `member` / `viewer`), API keys hashed and revocable, Redis rate limits and concurrency leases, spend budgets and kill switch, AES-256-GCM provider secrets, retention purge and audit trail. |
| **Planted-regression benchmark** | A re-runnable 240-case benchmark measures regression detection, false alarms and throughput across two deterministic example agents. Latest captured run: **100% detection, 0% false alarms, 0 real side effects**. |

---

## How it works

```text
  1. Record          2. Codify           3. Replay             4. Decide            5. Gate
  ─────────          ─────────           ─────────             ─────────            ───────
  @bv.tool    ───▶   scenario.yaml  ───▶ bv compare     ───▶   POST /v1/runs  ───▶  bv ci / PR
  model_call         checks + fakes      N repeats each        verdict + diff       blocks on
  redacted           versioned DSL       0 side effects        trend history        regression
```

<p align="center">
  <img src="docs/assets/architecture.svg" alt="Architecture: replay runs locally or in CI and uploads traces, scenarios and run results over HTTPS to the FastAPI server, which stores them in PostgreSQL and serves the web console. The server never executes agent code." width="100%">
</p>

> [!IMPORTANT]
> **Zero server-side agent execution.** Replay, entry points, tool calls and provider adapters stay in your local process or CI runner. The FastAPI server only validates, stores and serves trace, scenario and run evidence — see [ADR 0002](docs/adr/0002-server-never-executes-agent-code.md).

---

## Quick start

### 1. Open the hosted console

**[blackvariant.onrender.com](https://blackvariant.onrender.com)** runs the full product — React console, FastAPI backend, PostgreSQL 16 and Render Key Value on one origin.

- Anonymous visitors get **read-only access** to the public workspace. No signup or login is needed to explore runs, compare evidence, trends and exports.
- Optional viewer sign-in for the same read-only surface:

| Field | Value |
| :--- | :--- |
| Email | `viewer@blackvariant.dev` |
| Password | `blackvariant-readonly` |
| Role | `viewer` |

The instance is on Render's free tier, so it cold-starts after 15 minutes of inactivity. See [docs/deploy-render.md](docs/deploy-render.md) for limits and for deploying your own instance.

### 2. Run a replay locally

No database, Redis or network needed for local comparison:

```bash
git clone https://github.com/lakshysingh156/BlackVariant.git && cd BlackVariant
uv sync

uv run bv compare src/blackvariant/examples/refund_scenario.yaml \
  --baseline-agent blackvariant.examples.refund_agent:replay_entrypoint \
  --candidate-agent blackvariant.examples.refund_agent:replay_entrypoint \
  --baseline-fakes blackvariant.examples.refund_fakes:make_fake_world \
  --candidate-fakes blackvariant.examples.refund_fakes:make_fake_world \
  --repeats 5
```

Scaffold a starter scenario and CI workflow in your own repository, then check your environment:

```bash
uv run bv init
uv run bv doctor
```

`bv compare` exits `0` unless a scenario verdict is `regression` (`1`). `flaky` is quarantined and never blocks.

### 3. Run the full stack with Docker Compose

```bash
cp .env.example .env
docker compose up -d --build
```

- **Console:** http://localhost:8080 (opens the read-only preview for the public workspace slug in `.env`)
- **API health:** http://localhost:8000/healthz
- **API docs:** http://localhost:8000/v1/docs

Seed an example workspace into the Compose database (prompts for a password):

```bash
export BV_DATABASE_URL=postgresql://blackvariant:blackvariant@localhost:5432/blackvariant
uv run bv demo seed --email owner@example.com --slug blackvariant
curl -fsS http://localhost:8000/v1/auth/public
```

### 4. Put the gate in CI

Add a workflow using the composite action; it replays the suite, uploads one run, writes reports and updates the pull request:

```yaml
name: Blackvariant
on: pull_request

jobs:
  replay:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - run: uv sync --frozen
      - uses: lakshysingh156/BlackVariant@main
        with:
          api-url: ${{ vars.BLACKVARIANT_API_URL }}
          api-key: ${{ secrets.BLACKVARIANT_API_KEY }}
          scenarios: |
            scenarios/refund.yaml=<scenario-uuid>
          baseline-agent: my_agent.entrypoints:baseline
          candidate-agent: my_agent.entrypoints:candidate
          baseline-fakes: my_agent.fakes:baseline_world
          candidate-fakes: my_agent.fakes:candidate_world
          repeats: "5"
          run-name: "PR ${{ github.event.pull_request.number }}"
```

See [docs/ci-and-reports.md](docs/ci-and-reports.md) for scenario spec rules, report formats, exit codes and PR comment behaviour.

---

## Instrument your agent

Record a real run in your own Python process. Tool calls are captured with `@bv.tool`; model calls go through `bv.model_call` directly or through a provider adapter with pinned sampling parameters.

```python
import blackvariant.sdk as bv
from blackvariant.providers import MockProviderAdapter, PinnedParams, invoke_recorded
from blackvariant.sdk import Recorder

adapter = MockProviderAdapter()  # or OpenAIAdapter() / AnthropicAdapter()


@bv.tool
def get_order(order_id: str) -> dict:
    return orders.lookup(order_id)


rec = Recorder(agent_name="refund-agent", agent_version="1.0.0")
with rec.record(name="refund-ord-1001") as run:
    reply = invoke_recorded(
        adapter,
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": "Refund order ORD-1001"}],
        params=PinnedParams(temperature=0.0, seed=42, max_tokens=512),
    )

result = rec.finish(run)  # validated, redacted trace ready to upload
```

| Adapter | Endpoint | Credentials |
| :--- | :--- | :--- |
| `MockProviderAdapter` | Deterministic scripted responses, zero network | None |
| `OpenAIAdapter` | `POST {base_url}/chat/completions` | `OPENAI_API_KEY` |
| `AnthropicAdapter` | `POST {base_url}/messages` | `ANTHROPIC_API_KEY` |

Adapters run only inside your process and record through the SDK. Provider keys are read from your local environment; the Blackvariant server makes no provider calls.

---

## CLI reference

| Command | Purpose |
| :--- | :--- |
| `bv init` | Scaffold a starter `scenarios/starter_scenario.yaml` and `.github/workflows/blackvariant.yml` |
| `bv doctor` | Check Python runtime, `BV_DATABASE_URL` / `BV_API_KEY`, and optional `/healthz` + `/readyz` probes |
| `bv replay <scenario.yaml>` | Replay a single scenario locally against a fake world |
| `bv compare <scenario.yaml>` | Compare baseline vs. candidate across N repeats; exits `1` only on regression |
| `bv ci <scenarios/>` | Run a suite (1–50 scenarios), upload one combined run, write Markdown/JUnit/CSV/JSON, comment on PR |
| `bv benchmark` | Run the 240-case planted-regression benchmark |
| `bv demo seed` | Create or top up the public workspace with 4 scenarios, 2 traces and 6 runs |
| `bv projects` / `bv keys` / `bv users` / `bv members` | Administer projects, API keys, user accounts and RBAC roles |
| `bv retention purge` | Delete runs, traces, idempotency keys, audit events and sessions older than retention windows |

---

## REST API

The console and API share one origin. The OpenAPI schema is served at `/v1/openapi.json` with interactive docs at `/v1/docs`.

| Endpoint | Description |
| :--- | :--- |
| `GET /healthz` · `GET /readyz` | Liveness and PostgreSQL + Redis readiness |
| `POST /v1/auth/login` · `POST /v1/auth/logout` | Cookie session sign-in / sign-out with CSRF protection |
| `GET /v1/auth/me` · `GET /v1/auth/public` | Current session and public read-only workspace configuration |
| `POST /v1/traces` · `GET /v1/traces` | Upload and read validated, redacted traces |
| `POST /v1/scenarios` · `POST /v1/scenarios/validate` | Create versioned scenarios and validate YAML before saving |
| `POST /v1/runs` · `GET /v1/runs` · `GET /v1/runs/{run_id}` | Upload a run, list history with cursor pagination, read verdicts |
| `GET /v1/runs/{run_id}/export.csv` | Export stored verdicts as spreadsheet-safe CSV |
| `GET /v1/trends` | Scenario pass-rate and flakiness trends |
| `/v1/projects/*` | Settings, members, API keys, provider secrets, spend controls, audit log |

Errors use a consistent Problem Details shape with a `type`, `title`, `status`, `detail` and request id. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full request path, storage model and data limits.

---

## Benchmark

Run the full benchmark yourself:

```bash
uv run bv benchmark
```

| Metric | Result (240 cases · 1,440 replays) |
| :--- | :--- |
| **Regression detection rate** | `100.0%` (120 / 120 planted regressions caught) |
| **False-alarm rate** | `0.0%` (0 / 120 harmless changes flagged) |
| **Real side effects** | `0` |
| **Throughput** | `17,968.64` scenarios/min (`0.801 s` wall time) |

> [!NOTE]
> Captured from `bv benchmark` on 2026-12-24 (throughput varies by machine). The benchmark evaluates Blackvariant's replay, check and verdict pipeline using deterministic scripted example agents, not live LLM non-determinism. See [docs/benchmark.md](docs/benchmark.md) for methodology, case definitions and honest limits.

---

## Security

Blackvariant treats traces and scenario YAML as untrusted input and assumes replay runs where live side effects matter.

| Layer | Controls |
| :--- | :--- |
| **Replay isolation** | Write tools must resolve to fakes; reaching a real implementation raises `RealSideEffectError` and fails the run. Tests fail if replay makes an outbound network call or DNS lookup. |
| **Accounts & sessions** | Argon2id password hashing, HttpOnly SameSite cookie sessions, CSRF tokens on session-authenticated writes, login throttling in Redis, no public signup. |
| **Authorization** | Project-scoped RBAC (`viewer` < `member` < `owner`); API keys are shown once, stored hashed, revocable and track last use. Public read-only access is limited to one configured project slug and never exposes writes, keys or raw traces. |
| **Secrets** | Provider secrets encrypted with AES-256-GCM using `BV_ENCRYPTION_KEY`; structured logs and traces pass through redaction so secrets never land in logs or stored payloads. |
| **Abuse & spend** | Per-IP and per-session rate limits, bounded request bodies, concurrency leases, configurable per-run and monthly cost budgets and a project kill switch. |
| **Untrusted content** | Pydantic validation at every boundary, JSON depth and size limits, no `eval`/`exec`/`pickle`, HTML-escaped console rendering, spreadsheets protected from CSV formula injection, PR comments and reports escape untrusted text. |
| **Supply chain** | Lockfiles, Dependabot, `pip-audit`, `npm audit`, gitleaks and CodeQL workflows. |

The full threat model and test mapping live in [SECURITY.md](SECURITY.md).

---

## Deploy & self-host

### One-click Render deployment

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/lakshysingh156/BlackVariant)

`render.yaml` provisions a free Docker web service (built from `deploy/Dockerfile.render`), PostgreSQL 16, and Render Key Value in one region. On boot it runs Alembic migrations, seeds the public workspace by default, and serves the console and API on one HTTPS origin with security headers and CSP.

The live instance is at **[blackvariant.onrender.com](https://blackvariant.onrender.com)**. See [docs/deploy-render.md](docs/deploy-render.md) for the architecture of the deployment, credentials and free-tier caveats.

### Production Compose

For a durable self-hosted deployment, use the hardened Compose topology in [docs/operations.md](docs/operations.md): Caddy with automatic HTTPS, private API and data services, PostgreSQL backups and restore scripts, retention purge and audit operations.

---

## Configuration

Every setting is read from the environment. Copy [.env.example](.env.example) for local development; [deploy/env.production.example](deploy/env.production.example) documents the production template.

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `BV_ENVIRONMENT` | `development` | `development`, `test` or `production` |
| `BV_DATABASE_URL` | — | PostgreSQL connection URL (required server-side) |
| `BV_REDIS_URL` | — | Redis / Valkey connection URL for rate limits and leases |
| `BV_ENCRYPTION_KEY` | — | Base64 32-byte key for AES-256-GCM provider-secret encryption (required in production) |
| `BV_PUBLIC_READ_PROJECT_SLUG` | unset | Project slug that anonymous visitors may read; leave unset to require auth for every read |
| `BV_PUBLIC_READ_RATE_LIMIT` | `300` | Requests per window per IP for anonymous reads |
| `BV_PUBLIC_READ_RATE_WINDOW_SECONDS` | `60` | Window length for anonymous read limits |
| `BV_COOKIE_SECURE` | `false` | Require HTTPS for session cookies (set `true` behind TLS) |
| `BV_TRUST_PROXY_HEADERS` | `false` | Trust `X-Forwarded-*` and `X-Real-IP` from the bundled proxy |
| `BV_CORS_ORIGINS` | empty | Comma-separated allowed origins when console and API are on different hosts |
| `BV_SESSION_TTL_HOURS` | `12` | Console session lifetime |
| `BV_MAX_CONCURRENT_RUNS` | `8` | Per-project concurrent run-upload lease limit |
| `BV_DEFAULT_RETENTION_DAYS` | `30` | Default run/trace retention window |
| `BV_AUDIT_RETENTION_DAYS` | `365` | Audit-event retention window |
| `BV_RETENTION_INTERVAL_SECONDS` | `0` | Optional in-process scheduled retention; 0 disables, production templates enable it |
| `BV_API_URL` / `BV_API_KEY` | unset | CLI upload target and project key (or pass `--api-url` / `--api-key`) |
| `BV_DEMO_EMAIL` / `BV_DEMO_PASSWORD` / `BV_DEMO_ROLE` | unset | Optional Render bootstrap that seeds the workspace login on container start |

Client-side provider adapters read `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` from your local environment.

---

## Repository layout

```text
BlackVariant/
├── src/blackvariant/
│   ├── api/          FastAPI app, auth, middleware, v1 routes for traces/scenarios/runs/trends/keys/projects
│   ├── sdk/          Recorder, @bv.tool, bv.model_call, trace uploader
│   ├── providers/    Mock, OpenAI and Anthropic adapter implementations
│   ├── replay/       Deterministic scenario replay runner and fake-world isolation
│   ├── sim/          StatefulFake and simulated tool state machines
│   ├── compare/      Repeat statistics, flakiness, noise margin and verdict logic
│   ├── scenarios/    Scenario YAML DSL parsing, validation and check evaluation
│   ├── schemas/      Pydantic v2 trace, run and API schemas with limits
│   ├── db/           SQLAlchemy 2 models, repositories and security repositories
│   ├── security/     Argon2id, sessions, CSRF, API keys, AES-GCM secrets, rate limits
│   ├── reporting/    Markdown, JUnit XML, CSV and JSON report writers
│   ├── benchmark/    240-case planted-regression benchmark and dataset builder
│   ├── examples/     Refund and calendar example agents, fakes and scenarios
│   ├── cli.py        Typer CLI (init, doctor, compare, ci, benchmark, admin, retention)
│   └── demo.py       Public workspace seeding
├── web/              React 19 + Vite + TypeScript console (TanStack Query/Table, Radix, CSS variables)
├── deploy/           Dockerfiles, Caddy configs, production Compose template
├── migrations/       Alembic migrations 0001–0004
├── scripts/          Render start script, PostgreSQL backup and restore scripts
├── tests/            Unit, property-based (Hypothesis) and testcontainers integration suites
├── docs/             Architecture, scenario DSL, verdicts, CI, operations, ADRs and assets
├── action.yml        Composite GitHub Action for the CI regression gate
└── render.yaml       Render Blueprint (web service, PostgreSQL 16, Key Value)
```

---

## Documentation

| Guide | Topic |
| :--- | :--- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System design, request path, storage, module layout and extension points |
| [docs/scenario-yaml.md](docs/scenario-yaml.md) | Scenario YAML DSL, checks, matching rules and replay contracts |
| [docs/runs-and-verdicts.md](docs/runs-and-verdicts.md) | Repeat semantics, verdict formulas, flakiness and API limits |
| [docs/ci-and-reports.md](docs/ci-and-reports.md) | `bv ci`, Markdown/JUnit/CSV/JSON reports and GitHub PR comments |
| [docs/benchmark.md](docs/benchmark.md) | Benchmark methodology, planted regression catalogue and captured results |
| [docs/operations.md](docs/operations.md) | Production Compose, backups, restore, retention, audit log and public read access |
| [docs/deploy-render.md](docs/deploy-render.md) | Render Blueprint, environment, verification and free-tier caveats |
| [web/DESIGN.md](web/DESIGN.md) | Design tokens, WCAG AA contrast gates and canonical primitives (`/__design`) |
| [SECURITY.md](SECURITY.md) | Threat model, controls, security test map and disclosure policy |
| [docs/adr/](docs/adr/) | Architecture Decision Records 0001–0014 |

---

## Verify everything locally

```bash
# Backend: lint, format, types, unit + property tests
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest

# Integration tests (Docker required; spins up PostgreSQL 16 and Redis via testcontainers)
uv run pytest -m integration

# Frontend: lint, format, types, unit tests, production build
cd web && npm ci && npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build
```

Live deployment checks:

```bash
curl -fsS https://blackvariant.onrender.com/healthz
curl -fsS https://blackvariant.onrender.com/readyz
curl -fsS https://blackvariant.onrender.com/v1/auth/public
curl -fsS https://blackvariant.onrender.com/v1/runs?limit=5
```

---

## Contributing

Contributions are welcome — bug reports, feature requests and pull requests. Start with an existing issue or open one using the [issue templates](.github/ISSUE_TEMPLATE/), and follow the [pull request template](.github/PULL_REQUEST_TEMPLATE.md). Keep changes focused, add tests, and make the backend and frontend checks above pass before opening a PR.

For security issues, do not open a public issue; follow the disclosure process in [SECURITY.md](SECURITY.md).

---

## Scope & limitations

- **Replay execution:** `bv compare` and `bv ci` are designed for deterministic entry points and stateful fake worlds. `blackvariant.providers` adapters run client-side for instrumentation; server-side execution, provider calls, response caching and SSE progress are intentionally out of scope ([ADR 0002](docs/adr/0002-server-never-executes-agent-code.md)).
- **Storage & payloads:** Traces (256 KiB cap) and run payloads are stored inline in PostgreSQL; S3/MinIO offloading is not wired on the active request path yet.
- **Auth & access:** Console accounts and memberships are managed via the CLI and owner Settings (no public signup). Anonymous read-only access applies only to `BV_PUBLIC_READ_PROJECT_SLUG`.
- **Hosted free tier:** The live Render instance runs on free plans and is not a durable production SLA. A scheduled uptime check pings it to reduce cold starts, but free PostgreSQL still expires 30 days after creation. See [docs/deploy-render.md](docs/deploy-render.md).
- **Scenario editor:** The YAML editor validates live via `POST /v1/scenarios/validate`; syntax highlighting and autocomplete are not implemented yet.

---

## License

Licensed under [Apache-2.0](LICENSE).
