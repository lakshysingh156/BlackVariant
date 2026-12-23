# BlackVariant

**Regression testing for AI agents.** Replay real runs against a prompt, model
or tool change, with fake tools and statistical checks, and block the pull
request if behaviour breaks.

Know what your agent will break before you ship the change.

## Status

Milestones 0 (foundations), 1 (trace capture and ingest), 2 (scenarios,
simulated tools and local replay) and 3 (repeats, verdicts, run uploads and the
runs console) are complete. Every later milestone is listed below and marked
when it lands.

| Milestone | Scope | Status |
|---|---|---|
| 0 | Repo structure, CI, linting, Docker Compose, design tokens and base components, SECURITY.md skeleton, ADR template | Done |
| 1 | Trace schema, SDK recorder, refund agent, upload API with auth | Done |
| 2 | Scenarios, YAML checks, simulated tools, matching interface, local replay runner | Done |
| 3 | Repeats, verdicts, flaky detection, result upload, runs list and detail UI | Done |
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
  secret redaction at finalize, string truncation, sampling, and uploaders with
  idempotency keys (`upload_trace`, `upload_run`).
- **Example refund agent** (`blackvariant.examples.refund_agent`) with fake
  `get_order` / `refund_order` tools and a deterministic scripted model, runnable
  as a module and covered end to end (record → upload → read back).
- **Scenarios and YAML checks** (`blackvariant.schemas.scenario`,
  `blackvariant.scenarios`): strict data-only scenario schema v1 with scripted
  user turns, initial fake-world state, tool classification, simulation
  settings, recorded calls and checks (`tool_called`, `tool_not_called`,
  `state_equals`, `max_steps`, `answer_matches`, local-only `python`
  predicates). Safe YAML parsing (no anchors/aliases, core booleans, 128 KiB /
  20k-node / depth-32 limits) and scenario drafts built from traces.
- **Simulated tools** (`blackvariant.sim`): stateful fake worlds
  (`StatefulFake`), recorded-result replay with `strict` / `exact` / `fuzzy`
  argument matching (first matching call wins, consumed once), unmatched-call
  policies `fail` / `flag` / `fallback`, and the side-effect guard: write or
  unclassified tools never fall back to a real implementation
  (`RealSideEffectError`). See [docs/scenario-yaml.md](docs/scenario-yaml.md).
- **Local replay runner** (`blackvariant.replay`, `bv replay`): executes an
  agent entry point against simulated tools in the local process, records
  steps, evaluates YAML checks and supports a stateful fake-world factory.
  Ships with two example scenarios and `refund_fakes.py`. The server never
  executes agent code or scenario content.
- **Repeats and statistical verdicts** (`blackvariant.compare`): baseline and
  candidate agents each replay N times (default 5, 1-20) with fresh fakes per
  repeat. Verdicts are `pass` / `regression` / `flaky` / `improved` with a
  baseline flakiness score, a 95% noise margin for flaky baselines, quarantine
  for flaky scenarios, and only `regression` blocking a release. Run severity
  order is `regression > flaky > improved > pass`.
- **Run uploads** (`bv compare --scenario-id ...`): `bv compare` prints a human
  summary or `--json`, exits 1 on regression, and can upload a validated run to
  the API. The server recomputes verdicts, never trusts client verdicts, and
  enforces idempotency. See
  [docs/runs-and-verdicts.md](docs/runs-and-verdicts.md).
- **API** under `/v1`: `POST /v1/traces` (Bearer API key, required
  `Idempotency-Key`, RFC 7807 errors, 256 KiB cap), `GET /v1/traces` (cursor
  pagination, filters, ordering), `GET /v1/traces/{id}`, `GET /v1/api-keys`,
  `DELETE /v1/api-keys/{id}`, scenario routes `POST /v1/scenarios`,
  `POST /v1/scenarios/from-trace`, `GET /v1/scenarios` (cursor, tag filter,
  ordering), `GET /v1/scenarios/{id}`, `POST /v1/scenarios/{id}/versions`,
  `GET /v1/scenarios/{id}/versions`,
  `GET /v1/scenarios/{id}/versions/{version}`, and run routes `POST /v1/runs`
  (required `Idempotency-Key`, 2 MiB cap, strict schema), `GET /v1/runs`
  (cursor, verdict filter, ordering) and `GET /v1/runs/{id}`. Every query is
  project-scoped.
- **Storage**: PostgreSQL 16 via SQLAlchemy 2 async + Alembic
  (`0001_initial`, `0002_scenarios`, `0003_runs`), UUIDv7 ids, project-scoped
  repositories. Scenarios have immutable insert-only versions with canonical
  YAML and JSONB payload. Runs store candidate, per-scenario verdicts, run
  items and steps (JSONB) with DB constraints. The API container runs
  `alembic upgrade head` before starting.
- **CLI** (`bv`): `bv projects create|list`, `bv keys create|list|revoke`
  (API key plaintext is shown once), `bv replay` (human summary or `--json`;
  exits 0 pass, 1 check/runtime failure, 2 invalid input or config) and
  `bv compare` (repeats, verdict, optional upload; exits 0 pass/improved/flaky,
  1 regression or upload failure, 2 invalid input/config). Key creation is
  CLI-only in this milestone.
- **Web console** (React 19, Vite, TypeScript strict, React Router, TanStack
  Query, Radix, CSS Modules): connect a project API key, browse runs at `/runs`
  with server-side verdict filter, sort and cursor pagination, and inspect a
  run at `/runs/{runId}` with summary counts, release-block explanation and a
  filterable verdict table. Every screen has designed loading, empty and error
  states; light and dark themes; keyboard-accessible controls. The API key is
  kept in `sessionStorage` for the tab only (documented M3 limitation until M7
  session cookies). The living design sheet is at `/__design`.
- FastAPI backend with environment-only settings, structured JSON logs with
  redaction, request ids, security headers, RFC 7807 errors, and `/healthz` +
  `/readyz` probes against real Postgres and Redis.
- Unit, property-based (Hypothesis) and integration tests (testcontainers
  Postgres 16 + Redis 8) with a combined coverage gate of 85%, plus Vitest
  component tests and Playwright e2e.
- Docker Compose stack: Postgres, Redis, MinIO, API and web (Caddy proxies
  `/v1/*` to the API and serves the SPA).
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
# Web console: http://localhost:8080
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

### Replay a scenario locally (Milestone 2)

`bv replay` runs in the local process and does not need a database or API key.
The full DSL and contracts are in [docs/scenario-yaml.md](docs/scenario-yaml.md).

```bash
# Recorded-result replay only (no fake world needed).
uv run bv replay src/blackvariant/examples/refund_scenario_already_refunded.yaml \
  --agent blackvariant.examples.refund_agent:replay_entrypoint

# Stateful fake world: refund mutates the fake order store so state_equals passes.
uv run bv replay src/blackvariant/examples/refund_scenario.yaml \
  --agent blackvariant.examples.refund_agent:replay_entrypoint \
  --fakes blackvariant.examples.refund_fakes:make_fake_world
```

Both commands exit 0 and print `PASS` with five passing checks; add `--json`
for the full result object.

### Compare, upload a run and open the console (Milestone 3)

Repeats, verdicts, upload fields and API limits are documented in
[docs/runs-and-verdicts.md](docs/runs-and-verdicts.md).

```bash
# 0. Prereqs from the trace section above: API running, $BV_API_KEY exported.
# 1. Create the example scenario and capture its id. The API accepts the YAML
#    inside JSON: {"yaml": "<scenario text>"}.
SCENARIO_ID=$(
  uv run python -c 'import json, pathlib; print(json.dumps({"yaml": pathlib.Path("src/blackvariant/examples/refund_scenario.yaml").read_text()}))' \
  | curl -sS -X POST http://localhost:8000/v1/scenarios \
      -H "Authorization: Bearer $BV_API_KEY" \
      -H "Content-Type: application/json" \
      --data-binary @- \
  | uv run python -c 'import json, sys; print(json.load(sys.stdin)["id"])'
)
echo "$SCENARIO_ID"

# 2. Replay baseline and candidate 5 times, print the verdict and upload the run.
uv run bv compare src/blackvariant/examples/refund_scenario.yaml \
  --baseline-agent blackvariant.examples.refund_agent:replay_entrypoint \
  --baseline-fakes blackvariant.examples.refund_fakes:make_fake_world \
  --candidate-agent blackvariant.examples.refund_agent:replay_entrypoint \
  --candidate-fakes blackvariant.examples.refund_fakes:make_fake_world \
  --repeats 5 \
  --scenario-id "$SCENARIO_ID" \
  --candidate-name "prompt-v2" \
  --api-url http://localhost:8000 \
  --api-key "$BV_API_KEY"
```

The run is stored and its verdicts are recomputed by the server. Start the web
console with `cd web && npm run dev` and open `http://localhost:5173/`, or use
the Compose web service at `http://localhost:8080`; paste the project API key
to connect. The Vite dev server proxies `/v1` to `127.0.0.1:8000`. Scenario
creation is HTTP-only in this milestone; the scenario editor and compare screen
arrive in Milestone 4.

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
