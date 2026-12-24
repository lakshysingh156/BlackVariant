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
  <img src="https://img.shields.io/badge/License-Apache_2.0-5865E8?style=flat-square" alt="Apache-2.0 License">
</p>

<p align="center">
  <a href="#quick-start">Quick Start</a> ·
  <a href="#how-it-works">How It Works</a> ·
  <a href="#cli-reference">CLI</a> ·
  <a href="#provider-adapters--sdk">SDK &amp; Providers</a> ·
  <a href="#benchmark">Benchmark</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a> ·
  <a href="docs/deploy-render.md">Deploy</a> ·
  <a href="SECURITY.md">Security</a>
</p>

---

## Why Blackvariant

A one-line prompt edit can fix nineteen refund flows and quietly break the twentieth. Blackvariant captures how your Python agent actually behaves, replays those runs against a proposed change with every tool replaced by a controlled fake, and repeats each scenario enough times to separate a real regression from noise.

| Capability | What it gives you |
| :--- | :--- |
| **Deterministic Replay** | Replay baseline vs. candidate against fresh stateful fake worlds (`StatefulFake`). Write or unclassified tools raise `RealSideEffectError` — zero live mutations. |
| **Statistical Verdicts** | Each scenario is repeated N times (default `5`) and classified as `pass`, `regression`, `flaky`, or `improved` using baseline flakiness (`4·p·(1−p)`) and a 95% noise margin. Only regressions block CI. |
| **Web Console (`⌘K`)** | `/overview` mission control with SVG trace-replay matrix, `Ctrl+K` / `⌘K` command palette, side-by-side step & tool-call diffs, inline verdict distribution bars, and pass-rate sparklines. |
| **Provider Adapters & SDK** | `@bv.tool`, `bv.model_call`, and `blackvariant.providers` (`MockProviderAdapter`, `OpenAIAdapter`, `AnthropicAdapter`) with pinned sampling parameters and automatic secret redaction. |
| **CI & PR Gating** | `bv ci` runs up to 50 scenarios, uploads one combined run, writes Markdown / JUnit XML / CSV / JSON reports, and upserts a GitHub PR comment via `action.yml`. |
| **Production Security** | Argon2id accounts, HttpOnly SameSite cookie sessions + CSRF tokens, RBAC (`owner`/`member`/`viewer`), Redis rate-limits & concurrency leases, AES-256-GCM provider secrets, and guest read-only preview. |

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
  <img src="docs/assets/architecture.svg" alt="Architecture: agent replay runs locally or in CI and uploads traces, scenarios and run results over HTTPS to the FastAPI server, which stores them in PostgreSQL and serves the web console. The server never executes agent code." width="100%">
</p>

> [!IMPORTANT]
> **Zero server-side agent execution:** Replay, entry points, and tool calls stay in your local process or CI runner. The FastAPI server only validates and stores trace/run evidence.

---

## Quick start

### 1. One-click cloud demo (free)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/lakshysingh156/BlackVariant)

Provisions a Docker web service (console + API on one origin), PostgreSQL 16, and Render Key Value, runs Alembic migrations, and seeds the synthetic `demo` project with **public read-only guest access** (no account required) plus viewer login (`demo@example.com` / `blackvariant-readonly-demo`). See [docs/deploy-render.md](docs/deploy-render.md) for free-tier caveats.

### 2. Local Docker stack

```bash
git clone https://github.com/lakshysingh156/BlackVariant.git && cd BlackVariant
cp .env.example .env
docker compose up -d --build
```

- **Console:** http://localhost:8080 (opens `/runs` in guest preview for the `demo` project; press `Ctrl+K` / `⌘K` to jump to `/overview`, `/scenarios`, or `/trends`)
- **API Health:** http://localhost:8000/healthz

### 3. Local CLI comparison (no database or network needed)

```bash
uv sync
uv run bv compare src/blackvariant/examples/refund_scenario.yaml \
  --baseline-agent blackvariant.examples.refund_agent:replay_entrypoint \
  --candidate-agent blackvariant.examples.refund_agent:replay_entrypoint \
  --baseline-fakes blackvariant.examples.refund_fakes:make_fake_world \
  --candidate-fakes blackvariant.examples.refund_fakes:make_fake_world \
  --repeats 5
```

Seed the local demo project and inspect guest read-only endpoints:

```bash
export BV_DATABASE_URL=postgresql://blackvariant:blackvariant@localhost:5432/blackvariant
uv run bv demo seed --email demo@example.com
curl -fsS http://localhost:8000/v1/auth/public
curl -fsS http://localhost:8000/v1/runs
```

---

## Provider adapters & SDK

Instrument your Python agent with `Recorder` and `blackvariant.providers`:

```python
from blackvariant.providers import MockProviderAdapter, PinnedParams, invoke_recorded
from blackvariant.sdk import Recorder

adapter = MockProviderAdapter()  # or OpenAIAdapter() / AnthropicAdapter()
rec = Recorder(agent_name="refund-agent", agent_version="1.0.0")

with rec.record(name="refund-ord-1001") as run:
    reply = invoke_recorded(
        adapter,
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": "Refund order ORD-1001"}],
        params=PinnedParams(temperature=0.0, seed=42, max_tokens=512),
    )

result = rec.finish(run)
```

---

## CLI reference

| Command | Purpose |
| :--- | :--- |
| `bv init` | Scaffold a starter `scenarios/starter_scenario.yaml` and `.github/workflows/blackvariant.yml` |
| `bv doctor` | Check Python runtime, `BV_DATABASE_URL` / `BV_API_KEY`, and `/healthz` + `/readyz` probes |
| `bv replay <scenario.yaml>` | Replay a single scenario locally against a fake world |
| `bv compare <scenario.yaml>` | Compare baseline vs. candidate across N repeats; exits `1` only on regression |
| `bv ci <scenarios/>` | Run a suite (1–50 scenarios), upload combined run, write Markdown/JUnit/CSV/JSON, comment on PR |
| `bv benchmark` | Run the 240-case planted-regression benchmark locally |
| `bv demo seed` | Idempotently seed the synthetic `demo` project, scenarios, traces, and 6 runs |
| `bv projects` / `bv keys` / `bv users` / `bv members` | Administer projects, API keys, user accounts, and RBAC roles |
| `bv retention purge` | Delete runs and traces older than each project's retention window |

---

## Benchmark

Run the full planted-regression benchmark locally:

```bash
uv run bv benchmark
```

| Metric | Result (240 cases · 1,440 replays) |
| :--- | :--- |
| **Regression detection rate** | `100.0%` (120 / 120 planted regressions caught) |
| **False-alarm rate** | `0.0%` (0 / 120 harmless changes flagged) |
| **Real side effects** | `0` |
| **Throughput** | ~16,000–20,000 scenarios/min (scripted deterministic agents) |

> [!NOTE]
> The benchmark evaluates Blackvariant's replay, check, and verdict pipeline using two deterministic scripted example agents (refund & calendar), not live LLM non-determinism. See [docs/benchmark.md](docs/benchmark.md) for methodology and case definitions.

---

## Honest scope & limitations

- **Replay execution:** `bv compare` and `bv ci` are designed for deterministic entrypoints and stateful fake worlds; `blackvariant.providers` provides `MockProviderAdapter`, `OpenAIAdapter`, and `AnthropicAdapter` for agent instrumentation, while server-side execution, response caching, and SSE progress are intentionally out of scope ([ADR 0002](docs/adr/0002-server-never-executes-agent-code.md)).
- **Storage & payloads:** Traces (256 KiB cap) and run payloads are stored inline in PostgreSQL; S3/MinIO offloading is not wired on the active request path yet.
- **Auth & access:** Console accounts and memberships are managed via the CLI and owner Settings (no public signup). Anonymous guest read-only access applies only to `BV_PUBLIC_READ_PROJECT_SLUG`.
- **Editor & trends:** The YAML scenario editor validates live via `POST /v1/scenarios/validate` without syntax highlighting/autocomplete.

---

## Documentation & verification

| Guide | Topic |
| :--- | :--- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System design, request path, storage, and module layout |
| [docs/scenario-yaml.md](docs/scenario-yaml.md) | Scenario YAML DSL, checks, matching rules, and replay contracts |
| [docs/runs-and-verdicts.md](docs/runs-and-verdicts.md) | Repeat semantics, verdict formulas, and API limits |
| [docs/ci-and-reports.md](docs/ci-and-reports.md) | `bv ci`, Markdown/JUnit/CSV/JSON reports, and GitHub Action |
| [docs/operations.md](docs/operations.md) | Production Compose, backups, restore, retention, and audit log |
| [docs/deploy-render.md](docs/deploy-render.md) | One-click Render Blueprint and free-plan caveats |
| [web/DESIGN.md](web/DESIGN.md) | Design tokens, WCAG AA contrast gates, and canonical primitives (`/__design`) |
| [SECURITY.md](SECURITY.md) | Threat model and security controls |

```bash
# Backend checks
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest

# Frontend checks
cd web && npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build
```

Licensed under [Apache-2.0](LICENSE).
