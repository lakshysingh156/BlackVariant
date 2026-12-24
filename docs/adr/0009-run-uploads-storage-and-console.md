# ADR 0009: Run uploads, run storage and the web console

- Status: accepted (console API-key connection model superseded by ADR 0013)
- Date: 2026-12-23

## Context

Milestone 3 needs to upload repeated baseline/candidate results, persist them
under a project, expose them to a thin console (runs list and run detail), and
keep the server from executing any agent code or trusting client-computed
results. The spec also forbids new dependencies without approval.

## Decision

- **Wire schema** (`schemas/run.py`, `schema_version: 1`): `RunCreate` is
  strict (`extra="forbid"`) and untrusted. `parse_run` enforces a 2 MiB body
  cap (also checked against `Content-Length` for an early 413), valid JSON,
  JSON depth 32, then Pydantic validation. Limits: 50 scenarios per run,
  1-20 repeats per variant, 100 checks, 200 flags, 200 steps per repeat, 5,000
  total step rows, 50 metadata keys, 2,000-char candidate description, 2,000-char
  error/check detail. Step payloads reuse the trace schema `Step` definitions.
  Validation enforces status/error consistency, contiguous step and check
  indexes, equal baseline/candidate repeats, a single repeat count across the
  run, unique scenario ids, and
  `passed == (status == "ok" and all(checks passed))`.
- **Storage** (migration `0003_runs`, reversible, constraint-tested):
  `candidates` (project-scoped name/description/JSONB metadata), `runs`
  (project, candidate, name, aggregate verdict/counts, scenario_count, repeats,
  JSONB metadata), `run_items` (scenario, scenario_version, scenario_name
  snapshot, per-variant pass counts, stored stats/verdict), `steps` (repeat
  index, variant, step index, JSONB step payload) and `verdicts` (per scenario
  verdict, counts, rates, flakiness score, noise margin, reason). FKs,
  check constraints on counts/verdicts, and indexes for project-scoped listing
  are in the database. `idempotency_keys` gains a nullable `run_id` FK
  (`ON DELETE SET NULL`).
- **API** (`api/v1/runs.py`):
  - `POST /v1/runs` requires `Idempotency-Key`
    (`[A-Za-z0-9._:-]{1,128}`) alongside the Bearer key. The body is hashed;
    same project + key + body returns 200 with `Idempotent-Replayed: true`,
    same key with another body returns 409. Keys are scoped per project.
    Missing scenario references or wrong-project references return 422
    `run-scenario-not-found` without creating rows. A scenario may omit
    `scenario_version` to use its current `latest_version`.
  - `GET /v1/runs` lists runs with keyset pagination (`limit`, `cursor`),
    `verdict` filter and `newest|oldest` ordering. `GET /v1/runs/{id}` returns
    the run with all verdict rows. Responses include `blocks_release =
    (verdict == "regression")`, candidate info, counts and timestamps.
  - The client never sends a run verdict; the server computes scenario
    verdicts and the aggregate verdict.
- **CLI** (`bv compare`): replays baseline and candidate `--repeats` times
  locally, prints a human summary or `--json`, and optionally uploads a single
  scenario result with `--scenario-id --api-url --api-key` (also
  `BV_API_URL`/`BV_API_KEY`), `--scenario-version`, `--candidate-name`,
  `--candidate-description` and `--run-name`. Upload uses a fresh UUIDv7
  idempotency key. Exit codes: 0 pass, 1 regression blocks release (and upload
  failures), 2 invalid input/config. Local replay remains free of database and
  network access unless upload is requested.
- **Web console** (`web/`): React 19 + Vite + TypeScript strict. Routes `/runs`
  (list) and `/runs/:runId` (detail) are lazy-loaded under an app shell;
  `/__design` keeps the living design sheet. Same-origin relative `/v1`
  requests (`VITE_BV_API_URL` can override for deployments); the Vite dev
  server proxies `/v1` to `127.0.0.1:8000` (`VITE_BV_PROXY_TARGET` overrides),
  and the Caddy image proxies `/v1/*` to `api:8000` while serving the SPA.
  - **Connection model (explicit M3 limitation):** the user pastes a project
    API key; it is verified with `GET /v1/runs?limit=1`, kept in
    `sessionStorage` under `bv-api-key` for the tab, and cleared on Disconnect.
    It is not written to `localStorage`, cookies or URLs. M7 replaces this with
    HttpOnly session cookies and login; until then any XSS on the origin could
    read the key, which is one reason the CSS guard and text-only rendering
    rules are enforced.
  - Runs list: server-side verdict filter and sort, cursor pagination appending
    pages, loading skeletons, designed empty (including a CLI hint) and error
    states (RFC 7807 detail, request id, retry, 401 disconnect), keyboard-
    accessible filter buttons and Radix sort menu, table layout.
  - Run detail: summary counts, semantic verdict badge, release-block
    explanation, per-scenario verdict table with client-side verdict filtering,
    loading/error/404 states. Verdicts are displayed as text via React, never
    as HTML.
  - No new web dependencies were added: TanStack Query for server state, React
    Router, existing Radix primitives, CSS Modules over `tokens.css`.

## Consequences

- Run payloads are stored inline as JSONB; objects over 256 KiB are not yet
  offloaded to S3/MinIO, and the 2 MiB cap bounds a single run. Offloading and
  large-run limits are later work.
- Verdict computation is synchronous in the API request; there is no worker or
  arq queue, response cache, budget, timeout, concurrency cap or SSE progress
  yet. Those belong to later milestones and are listed in ARCHITECTURE.md.
- The UI requires a running API with at least one scenario to produce runs;
  otherwise it shows the designed empty state with the exact CLI command.
- API key creation remains CLI-only until session auth and roles (M7).
