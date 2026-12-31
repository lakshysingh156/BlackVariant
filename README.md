<p align="center">
  <img src="docs/assets/banner.svg" alt="Blackvariant - ship agent changes with evidence" width="100%">
</p>

<p align="center">
  <strong>Regression testing for AI agents.</strong><br>
  Replay real behavior against prompt, model, and tool changes in controlled fake worlds.<br>
  Catch meaningful regressions before they reach production.
</p>

<p align="center">
  <a href="https://blackvariant.onrender.com"><img src="https://img.shields.io/badge/Hosted%20app-blackvariant.onrender.com-16181d?style=flat-square" alt="Hosted app"></a>
  <a href="https://github.com/lakshysingh156/BlackVariant/actions/workflows/ci.yml"><img src="https://github.com/lakshysingh156/BlackVariant/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache_2.0-5865E8?style=flat-square" alt="Apache-2.0 License"></a>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/React-19-087EA4?style=flat-square&logo=react&logoColor=white" alt="React 19">
  <img src="https://img.shields.io/badge/PostgreSQL-16-4169E1?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL 16">
  <img src="https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white" alt="Docker Compose">
</p>

<p align="center">
  <a href="https://blackvariant.onrender.com"><b>Hosted app</b></a> ·
  <a href="#product-tour"><b>Product Tour</b></a> ·
  <a href="#features"><b>Features</b></a> ·
  <a href="#quick-start"><b>Quick Start</b></a> ·
  <a href="#cli-reference"><b>CLI</b></a> ·
  <a href="#add-a-ci-gate"><b>CI</b></a> ·
  <a href="#benchmark"><b>Benchmark</b></a> ·
  <a href="#security"><b>Security</b></a> ·
  <a href="docs/ARCHITECTURE.md"><b>Architecture</b></a> ·
  <a href="docs/deploy-render.md"><b>Deploy</b></a>
</p>

---

## Why Blackvariant

A prompt edit can fix one workflow and quietly break another. Unit tests and code review alone cannot show whether your agent still behaves correctly across real conversations and tool calls.

Blackvariant records agent behavior, replays versioned scenarios against a candidate change with controlled fake tools, and repeats each scenario to distinguish a meaningful regression from run-to-run noise. The result is an inspectable verdict: `pass`, `regression`, `flaky`, or `improved`.

- **No live side effects.** Write-classified tools must resolve to a fake. If a real implementation is reachable, replay raises `RealSideEffectError` and fails the run.
- **Repeated, comparable runs.** Each scenario runs multiple times (default `5`) and uses a noise margin to quarantine flaky baselines instead of treating them as regressions.
- **No server-side agent execution.** Replay runs in your process or CI runner; Blackvariant stores and analyses the evidence. The server never imports or executes your agent code.

---

## Product tour

- **Overview:** recent release signal, run activity, scenario health, and a copy-ready CLI command.
- **Runs:** filter and sort uploaded runs, inspect scenario-level verdicts, and compare baseline and candidate traces.
- **Scenarios and trends:** edit versioned YAML scenarios, review pass-rate history, and investigate flaky behavior.
- **Workspace settings:** manage access, API keys, retention, spend controls, and audit history.

### Secure console access

The product homepage is public. Project data requires an authenticated account with project access. Google and GitHub sign-in are optional and appear only when configured by the deployment operator. OAuth signup is separately controlled by `BV_ALLOW_OAUTH_SIGNUP`.

---

## Features

| Capability | What it gives you |
| :--- | :--- |
| **Capture once** | `@bv.tool`, `bv.model_call` and `Recorder` record OpenAI-style messages, tool calls, arguments, results, usage and duration. Secrets are redacted before upload. |
| **Versioned YAML scenarios** | Scenarios are immutable, versioned documents with a check DSL for tool sequence, arguments, world state, final answer, step budgets and more. Validated live via `POST /v1/scenarios/validate`. |
| **Stateful fake worlds** | `StatefulFake` replaces read and write tools with a per-replay state machine. The recorder and replay runner share one trace schema, so local replays and uploaded runs exercise the same path. |
| **Statistical verdicts** | Scenarios repeat `1-20` times. Blackvariant computes baseline flakiness (`4·p·(1−p)`), a 95% noise margin and a verdict of `pass`, `regression`, `flaky` or `improved`. Only `regression` blocks. |
| **Release-confidence console** | `/overview` live release signal, `Ctrl+K` / `⌘K` command palette, run history, per-scenario compare diffs, verdict distribution bars, pass-rate sparklines, scenario editor and trends - dark and light themes with WCAG AA tokens. |
| **GitHub-native CI gate** | `bv ci` replays up to 50 scenarios, uploads one combined run, writes Markdown, JUnit XML, CSV and JSON reports, and upserts a PR comment through the composite GitHub Action. |
| **Provider adapters & SDK** | `blackvariant.providers` includes mock, OpenAI, and Anthropic adapters. `PinnedParams` controls temperature and token limits; the OpenAI adapter also sends a seed when set. Calls stay in your process, and the server never calls a model provider. |
| **Production controls** | Argon2id accounts, HttpOnly SameSite cookie sessions + CSRF tokens, RBAC (`owner` / `member` / `viewer`), API keys hashed and revocable, Redis rate limits and concurrency leases, spend budgets and kill switch, AES-256-GCM provider secrets, retention purge and audit trail. |
| **Planted-regression benchmark** | A re-runnable benchmark covers 240 planted changes across two deterministic example agents. The latest local run detected all planted regressions, raised no false alarms, and caused no real side effects. |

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
> **Zero server-side agent execution.** Replay, entry points, tool calls and provider adapters stay in your local process or CI runner. The FastAPI server only validates, stores and serves trace, scenario and run evidence - see [ADR 0002](docs/adr/0002-server-never-executes-agent-code.md).

---

## Quick start

Requirements for a local replay: Python 3.12 and [uv](https://docs.astral.sh/uv/). No database, Redis, or network access is needed for the comparison.

```bash
git clone https://github.com/lakshysingh156/BlackVariant.git
cd BlackVariant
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

### Run the console and API locally

Requires Docker Compose. Copy the development environment file:

```bash
cp .env.example .env
docker compose up -d --build
```

On Windows PowerShell, use `Copy-Item .env.example .env` for the first command.

- **Console:** http://localhost:8080 (sign-in required for project data)
- **API health:** http://localhost:8000/healthz
- **API docs:** http://localhost:8000/v1/docs

Seed an example workspace into the Compose database. The command prompts for the account password:

```bash
BV_DATABASE_URL=postgresql://blackvariant:blackvariant@localhost:5432/blackvariant \
uv run bv demo seed --email owner@example.com --slug blackvariant
curl -fsS http://localhost:8000/v1/auth/providers
```

In Windows PowerShell:

```powershell
$env:BV_DATABASE_URL = "postgresql://blackvariant:blackvariant@localhost:5432/blackvariant"
uv run bv demo seed --email owner@example.com --slug blackvariant
curl.exe -fsS http://localhost:8000/v1/auth/providers
```

### Add a CI gate

Add a workflow using the composite action; it replays the suite, uploads one run, writes reports and updates the pull request cleanly:

```yaml
name: Blackvariant
on: pull_request

permissions:
  contents: read
  pull-requests: write

jobs:
  replay:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: astral-sh/setup-uv@v7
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

### Hosted console

The optional hosted app is at **[blackvariant.onrender.com](https://blackvariant.onrender.com)**. It runs on Render's free tier and may take time to wake or be unavailable. Google and GitHub sign-in require provider credentials configured by the deployment operator. See [docs/deploy-render.md](docs/deploy-render.md) for the deployment details and limits.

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
| `bv ci <scenarios/>` | Run a suite (1-50 scenarios), upload one combined run, write Markdown/JUnit/CSV/JSON, comment on PR |
| `bv benchmark` | Run the 240-case planted-regression benchmark |
| `bv demo seed` | Create or top up a sample workspace with 4 scenarios, 2 traces and 6 runs |
| `bv projects` / `bv keys` / `bv users` / `bv members` | Administer projects, API keys, user accounts and RBAC roles |
| `bv retention purge` | Delete runs, traces, idempotency keys, audit events and sessions older than retention windows |

---

## REST API

The console and API share one origin. The OpenAPI schema is served at `/v1/openapi.json` with interactive docs at `/v1/docs`.

| Endpoint | Description |
| :--- | :--- |
| `GET /healthz` · `GET /readyz` | Liveness and PostgreSQL + Redis readiness |
| `POST /v1/auth/login` · `POST /v1/auth/logout` | Cookie session sign-in / sign-out with CSRF protection |
| `GET /v1/auth/me` · `GET /v1/auth/providers` | Current session and configured external sign-in providers |
| `GET /v1/auth/oauth/{provider}/authorize` · `/callback` | State- and PKCE-protected Google/GitHub authorization-code flow |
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

> [!NOTE]
> Latest local run: 240 comparisons, 1,440 replay executions, 100% detection, 0% false alarms, and 0 real side effects. Runtime varies by machine. The benchmark evaluates replay, checks, and verdicts with deterministic example agents, not live LLM non-determinism. See [docs/benchmark.md](docs/benchmark.md) for methodology, case definitions, and limitations.

---

## Security

Blackvariant treats traces and scenario YAML as untrusted input and assumes replay runs where live side effects matter.

| Layer | Controls |
| :--- | :--- |
| **Replay isolation** | Write tools must resolve to fakes; reaching a real implementation raises `RealSideEffectError` and fails the run. Tests fail if replay makes an outbound network call or DNS lookup. |
| **Accounts & sessions** | Argon2id password hashing, HttpOnly SameSite cookie sessions, CSRF tokens on session-authenticated writes, Redis login throttling, and PKCE-protected OAuth that links a verified provider identity to an existing account. |
| **Authorization** | Project-scoped RBAC (`viewer` < `member` < `owner`); all project data requires a valid session or API key and the appropriate role. API keys are shown once, stored hashed, revocable and track last use. |
| **Secrets** | Provider secrets encrypted with AES-256-GCM using `BV_ENCRYPTION_KEY`; structured logs and traces pass through redaction so secrets never land in logs or stored payloads. |
| **Abuse & spend** | Per-IP and per-session rate limits, bounded request bodies, concurrency leases, configurable per-run and monthly cost budgets and a project kill switch. |
| **Untrusted content** | Pydantic validation at every boundary, JSON depth and size limits, no `eval`/`exec`/`pickle`, HTML-escaped console rendering, spreadsheets protected from CSV formula injection, PR comments and reports escape untrusted text. |
| **Supply chain** | Lockfiles, Dependabot, `pip-audit`, `npm audit`, gitleaks and CodeQL workflows. |

The full threat model and test mapping live in [SECURITY.md](SECURITY.md).

---

## Deploy & self-host

### One-click Render deployment

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/lakshysingh156/BlackVariant)

`render.yaml` provisions a free Docker web service (built from `deploy/Dockerfile.render`), PostgreSQL 16, and Render Key Value in one region. On boot it runs Alembic migrations and serves the console and API on one HTTPS origin with security headers and CSP. Demo seeding is opt-in; all project data requires sign-in.

The live instance is at **[blackvariant.onrender.com](https://blackvariant.onrender.com)**. See [docs/deploy-render.md](docs/deploy-render.md) for the architecture of the deployment, credentials and free-tier caveats.

### Production Compose

For a durable self-hosted deployment, use the hardened Compose topology in [docs/operations.md](docs/operations.md): Caddy with automatic HTTPS, private API and data services, PostgreSQL backups and restore scripts, retention purge and audit operations.

---

## Configuration

Every setting is read from the environment. Copy [.env.example](.env.example) for local development; [deploy/env.production.example](deploy/env.production.example) documents the production template.

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `BV_ENVIRONMENT` | `development` | `development`, `test` or `production` |
| `BV_DATABASE_URL` | - | PostgreSQL connection URL (required server-side) |
| `BV_REDIS_URL` | - | Redis / Valkey connection URL for rate limits and leases |
| `BV_ENCRYPTION_KEY` | - | Base64 32-byte key for AES-256-GCM provider-secret encryption (required in production) |
| `BV_COOKIE_SECURE` | `false` | Require HTTPS for session cookies (set `true` behind TLS) |
| `BV_TRUST_PROXY_HEADERS` | `false` | Trust `X-Forwarded-*` and `X-Real-IP` from the bundled proxy |
| `BV_CORS_ORIGINS` | empty | Comma-separated allowed origins when console and API are on different hosts |
| `BV_SESSION_TTL_HOURS` | `12` | Console session lifetime |
| `BV_MAX_CONCURRENT_RUNS` | `8` | Per-project concurrent run-upload lease limit |
| `BV_DEFAULT_RETENTION_DAYS` | `30` | Default run/trace retention window |
| `BV_AUDIT_RETENTION_DAYS` | `365` | Audit-event retention window |
| `BV_RETENTION_INTERVAL_SECONDS` | `0` | Optional in-process scheduled retention; 0 disables, production templates enable it |
| `BV_ALLOW_OAUTH_SIGNUP` | `false` | Allow a verified OAuth identity to create a private owner workspace |
| `BV_GOOGLE_OAUTH_*` / `BV_GITHUB_OAUTH_*` | unset | Provider client ID, secret, and exact callback URL; configure all three values to enable a provider |
| `BV_API_URL` / `BV_API_KEY` | unset | CLI upload target and project key (or pass `--api-url` / `--api-key`) |

Google/GitHub OAuth is optional. Configure a client ID, secret and exact
callback URL for each provider (`BV_GOOGLE_OAUTH_*` and
`BV_GITHUB_OAUTH_*`). The callback paths are
`/v1/auth/oauth/google/callback` and `/v1/auth/oauth/github/callback`.
Incomplete provider configuration or a callback URL that does not match the
provider is rejected at startup. See [docs/operations.md](docs/operations.md).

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
├── web/              React 19 + Vite + TypeScript console (TanStack Query, Radix UI, CSS modules)
├── deploy/           Dockerfiles, Caddy configs, production Compose template
├── migrations/       Alembic migrations 0001-0005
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
| [docs/operations.md](docs/operations.md) | Production Compose, OAuth setup, backups, restore, retention and audit log |
| [docs/deploy-render.md](docs/deploy-render.md) | Render Blueprint, environment, verification and free-tier caveats |
| [web/DESIGN.md](web/DESIGN.md) | Design tokens, WCAG AA contrast gates and canonical primitives (`/__design`) |
| [SECURITY.md](SECURITY.md) | Threat model, controls, security test map and disclosure policy |
| [docs/adr/](docs/adr/) | Architecture Decision Records 0001-0014 |

---

## Verify locally

```bash
# Backend: lint, format, types, and unit/property tests
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest

# Integration tests require Docker and use isolated PostgreSQL and Redis containers.
uv run pytest -m integration

# Frontend checks
cd web
npm ci
npm run lint
npm run format:check
npm run typecheck
npm test
npm run build

# Browser tests; install Chromium once if Playwright asks for it.
npx playwright install chromium
npm run test:e2e
```

Live deployment checks:

```bash
curl -fsS https://blackvariant.onrender.com/healthz
curl -fsS https://blackvariant.onrender.com/readyz
curl -fsS https://blackvariant.onrender.com/v1/auth/providers
```

---

## Contributing

Contributions are welcome - bug reports, feature requests and pull requests. Start with an existing issue or open one using the [issue templates](.github/ISSUE_TEMPLATE/), and follow the [pull request template](.github/PULL_REQUEST_TEMPLATE.md). Keep changes focused, add tests, and make the backend and frontend checks above pass before opening a PR.

For security issues, do not open a public issue; follow the disclosure process in [SECURITY.md](SECURITY.md).

---

## Scope & limitations

- **Replay execution:** `bv compare` and `bv ci` are designed for deterministic entry points and stateful fake worlds. `blackvariant.providers` adapters run client-side for instrumentation; server-side execution, provider calls, response caching and SSE progress are intentionally out of scope ([ADR 0002](docs/adr/0002-server-never-executes-agent-code.md)).
- **Storage & payloads:** Traces (256 KiB cap) and run payloads are stored inline in PostgreSQL; S3/MinIO offloading is not wired on the active request path yet.
- **Auth & access:** Password accounts and memberships are owner-managed. When enabled by the deployment, Google/GitHub OAuth supports sign-in and signup using verified provider email, and provisions each new user with a private owner workspace. Provider credentials must be configured by the operator.
- **Hosted free tier:** The Render deployment uses free plans and is not a production SLA. The uptime workflow may reduce cold starts, but free PostgreSQL still expires after 30 days. See [docs/deploy-render.md](docs/deploy-render.md).
- **Scenario editor:** The YAML editor validates live via `POST /v1/scenarios/validate`; it currently does not provide syntax highlighting or autocomplete.

---

## License

Licensed under [Apache-2.0](LICENSE).
