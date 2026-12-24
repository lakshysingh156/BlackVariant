# Repeats, verdicts, run uploads and the console

Milestone 3 adds repeated baseline/candidate replay, statistical verdicts with
flaky quarantine, run upload and storage under `/v1/runs`, `bv compare`, and a
thin web console for listing runs and inspecting verdicts. Decisions are in
ADR 0008 and ADR 0009.

## Repeats and verdicts

`bv compare` (and `blackvariant.compare.compare_scenario`) replays the scenario
`N` times with the baseline agent and `N` times with the candidate agent
(default `N = 5`, range 1-20). Every repeat gets a fresh fake world from
`initial_state`, a new recorder and a clean conversation. Agent and fakes
callables are reused across repeats, so they must not keep mutable state
between calls.

Verdicts are computed from pass counts only (pass = `status == "ok"` and every
check passed):

| Quantity | Definition |
|---|---|
| `flakiness_score` | `round(4 * p_b * (1 - p_b), 4)` in `[0, 1]`; `0` when all baseline repeats agree, `1` at a 50/50 baseline |
| Stable baseline | `p_b` is `0` or `1`; `noise_margin = 0` |
| Mixed baseline | `noise_margin = z * sqrt(p_b(1-p_b)/n_b + p_c(1-p_c)/n_c)`, `z = 1.96` |
| `delta` | `p_c - p_b` |

| Baseline | Condition | Verdict | Blocks release |
|---|---|---|---|
| stable | `delta < 0` | `regression` | yes |
| stable | `delta > 0` | `improved` | no |
| stable | `delta == 0` | `pass` | no |
| mixed (flaky) | `delta < -noise_margin` | `regression` | yes |
| mixed (flaky) | `delta > noise_margin` | `improved` | no |
| mixed (flaky) | otherwise | `flaky` (quarantined) | no |

A run rolls up its scenario verdicts by severity:
`regression > flaky > improved > pass`. Only `regression` blocks a release.
Every verdict carries counts, pass rates, flakiness score, noise margin and a
human-readable `reason`.

## CLI: `bv compare`

```bash
uv run bv compare src/blackvariant/examples/refund_scenario.yaml \
  --baseline-agent blackvariant.examples.refund_agent:replay_entrypoint \
  --baseline-fakes blackvariant.examples.refund_fakes:make_fake_world \
  --candidate-agent blackvariant.examples.refund_agent:replay_entrypoint \
  --candidate-fakes blackvariant.examples.refund_fakes:make_fake_world \
  --repeats 5
```

Options:

- `--baseline-agent`, `--candidate-agent` (required), `--baseline-fakes`,
  `--candidate-fakes`: `package.module:function` entry points, same contracts
  as `bv replay`.
- `--repeats`: repeats per variant (default 5, 1-20).
- `--json`: print the full comparison (`scenario`, `verdict`, `blocks_release`,
  `quarantined`, `reason`, `stats`, per-repeat `baseline` and `candidate`), plus
  `uploaded_run` and `run_url` when uploaded.
- `--markdown PATH`, `--junit PATH` and `--csv PATH`: write Markdown, JUnit XML
  and CSV reports
  for the single scenario; `--web-url` (or `BV_WEB_URL`) sets the console base
  for the run permalink. Reports are still written if upload fails.
- Upload options (all require `--scenario-id`, `--api-url` and `--api-key`):
  `--scenario-id` (server scenario UUID), `--scenario-version` (defaults to the
  scenario's latest version), `--candidate-name` (default `local candidate`),
  `--candidate-description`, `--run-name` (defaults to the scenario name).
  `--api-url` and `--api-key` also read `BV_API_URL` / `BV_API_KEY`.

For multiple scenarios in one run, Markdown/JUnit/CSV/JSON suite reports and GitHub
PR comments, use `bv ci` and the GitHub Action; see
[docs/ci-and-reports.md](ci-and-reports.md).

Exit codes: `0` verdict is not a regression (and upload, when requested,
succeeded), `1` verdict is `regression` (the run is still uploaded first when
requested) or upload failed, `2` invalid input, config or entry points.
Without upload options the command touches no network or database.

## Run upload API

All routes require `Authorization: Bearer bv_...` and are scoped to the key's
project.

| Route | Behaviour |
|---|---|
| `POST /v1/runs` | Required `Idempotency-Key`. Validates the payload, resolves referenced scenarios in the caller's project, recomputes verdicts, stores the run. 201 on create; 200 + `Idempotent-Replayed: true` for the same key and body; 409 for the same key with a different body |
| `GET /v1/runs` | Keyset pagination (`limit` 1-100, `cursor`), optional `verdict` filter (`pass|regression|flaky|improved`), `order` `newest|oldest`; returns `items` + `next_cursor` |
| `GET /v1/runs/{id}` | Run summary plus `verdicts`; 404 `run-not-found` for missing or other-project runs |
| `GET /v1/runs/{id}/scenarios/{scenario_id}` | Stored comparison evidence for one scenario in the run: `{run, verdict, baseline, candidate}` with repeats ordered by `repeat_index`; 404 `run-not-found` or `scenario-comparison-not-found` (Milestone 4) |

### Request body (`schema_version: 1`)

```json
{
  "schema_version": 1,
  "name": "PR 42",
  "candidate": {
    "name": "prompt-v2",
    "description": "Tighter refund policy",
    "metadata": {}
  },
  "metadata": {},
  "scenarios": [
    {
      "scenario_id": "0190…",
      "scenario_version": 1,
      "baseline": [
        {
          "status": "ok",
          "passed": true,
          "final_answer": "Refunded $49.99 (USD) for order ORD-1001.",
          "steps": [],
          "checks": [{"index": 0, "type": "answer_matches", "passed": true, "detail": ""}],
          "flags": [],
          "error": null,
          "latency_ms": 3.2,
          "cost_usd": 0.0
        }
      ],
      "candidate": []
    }
  ]
}
```

`baseline` and `candidate` must each contain the same number of repeats
(1-20); every scenario in a run must use the same repeat count. `passed` must
equal `status == "ok" and all(checks passed)`. `error` is required for
`status: "error"` and absent for `status: "ok"`. Step and check indexes must be
contiguous from 0. `scenario_version` is optional and defaults to the scenario's
current `latest_version`. A run may contain at most 50 scenarios; duplicate
scenario ids are rejected. The server never accepts a client-computed verdict.

### Limits and errors

| Limit | Value |
|---|---|
| Max body | 2 MiB (`413 run-too-large`) |
| Max JSON depth | 32 (`422 run-too-deep`) |
| Scenarios per run | 50 |
| Repeats per variant | 1-20 |
| Checks per repeat | 100 |
| Flags per repeat | 200 |
| Steps per repeat | 200 (shared trace step schema) |
| Total step rows per run | 5,000 |
| Metadata keys | 50 (run and candidate) |
| Candidate description | 2,000 chars |
| Check detail / error | 2,000 chars |

Errors are RFC 7807 `application/problem+json`: `400 invalid-idempotency-key`,
`400 run-invalid-json`, `413 run-too-large`, `422 run-validation` (with
`errors`), `422 run-too-deep`, `422 run-scenario-not-found`,
`409 idempotency-conflict`, `401` for missing/invalid keys, `404 run-not-found`.

### Response shape

A run summary contains `id`, `project_id`, `name`, `verdict`,
`blocks_release`, `scenario_count`, `repeats`, `pass_count`,
`regression_count`, `flaky_count`, `improved_count`, `candidate` (`name`,
`description`, `metadata`), `metadata`, `created_at` and `updated_at`.
`GET /v1/runs/{id}` adds `verdicts`: one row per scenario with `id`, `run_id`,
`scenario_id`, `scenario_name`, `scenario_version`, `verdict`, `repeats`,
`baseline_passed`, `candidate_passed`, `baseline_pass_rate`,
`candidate_pass_rate`, `flakiness_score`, `noise_margin`, `reason` and
timestamps.

## Web console

Run the API locally and start the web dev server (it proxies `/v1` to
`http://127.0.0.1:8000`, override with `VITE_BV_PROXY_TARGET`):

```bash
cd web
npm run dev
```

Open `http://localhost:5173/` and sign in with an account. Accounts are
created with the admin CLI (`bv users create`, then `bv members add`), or in
one step with `bv demo seed --email owner@example.com` for the seeded sample
workspace. The console uses HttpOnly session cookies and a per-session CSRF
token; it no longer stores an API key in `sessionStorage`. The sidebar shows
the signed-in user and project switcher; Disconnect calls the logout endpoint,
revokes the session and clears cached queries. A 401 returns to the login
screen with an expiry notice. See
[docs/operations.md](operations.md) and ADR 0013.

- `/runs`: dense runs table with server-side verdict filter, newest/oldest
  sort, cursor pagination, designed loading, empty (with a ready-to-edit
  `bv compare` command) and error states, and a 401 state that returns to the
  login screen.
- `/runs/:runId`: run summary counts, verdict badge, release-block
  explanation, and a per-scenario verdict table with client-side verdict
  filtering, loading and 404 states. Each verdict row links to compare
  evidence.
- `/settings` (owner only): General (retention and purge), Spend (budgets,
  kill switch, concurrency), Members, Provider keys and Audit log. Viewers get
  a read-only console and a gate instead of owner data.
- `/__design`: the living design language sheet (unchanged).

Milestone 4 adds the scenario editor, compare screen and trend history:

- `POST /v1/scenarios/validate` returns 200 for YAML parse/validation outcomes
  with `valid`, `kind`, `errors` and a `summary`; it never stores or executes
  anything. See ADR 0010.
- `GET /v1/scenarios/{id}/trends` returns the scenario summary, lifetime
  `totals`, `total`, keyset-paginated `TrendPointOut` rows newest-first
  (`limit` 1-100, default 50, `cursor`) and `next_cursor`; 404
  `scenario-not-found`, 400 `invalid-cursor`.
- `GET /v1/trends` returns scenarios with at least one verdict ordered by
  `(latest_at, scenario_id)` newest-first, each with `totals`, `total`,
  `latest` and up to 20 `recent` points newest-first; 400 `invalid-cursor`.
- `/scenarios` lists scenarios (tag filter, sort, pagination) and links to
  `/scenarios/new` and `/scenarios/:id`.
- `/scenarios/new` and `/scenarios/:id` validate YAML live, create scenario
  version 1 or append immutable versions, and show version history.
- `/runs/:runId/scenarios/:scenarioId` shows verdict evidence: per-repeat
  selectors, final answers, checks, tool-call sequence diff, argument diffs
  and expandable replay steps.
- `/trends` and `/scenarios/:id/trends` show verdict history and counts with
  pagination and links to runs and compare evidence.

In `docker compose` the web image serves the built SPA from Caddy and proxies
`/v1/*` to the `api` service, so the same relative requests work at
`http://localhost:8080`.

## Not in Milestone 3

- No worker/arq queue, no response cache, no server-side pinned sampling
  parameters and no SSE progress. Verdict computation happens synchronously
  inside `POST /v1/runs`. Milestone 7 added upload-time per-run and monthly cost
  budgets, a kill switch and a Redis concurrency lease (using client-reported
  `cost_usd`; the server makes no provider calls); server-side timeouts are
  still absent. Client-side provider adapters expose `PinnedParams`.
- Run payloads (steps and checks) are stored inline as JSONB up to the 2 MiB
  request cap; S3/MinIO offloading for large objects is not wired yet.
- No server-side LLM provider execution, judge checks or LLM-simulated users.
  Client-side `blackvariant.providers` adapters exist for OpenAI, Anthropic and
  mock recording.
- No scenario compare screen, trends or scenario editor — landed in Milestone
  4, see ADR 0010.
- Session login, CSRF cookies, roles, rate limits, audit events, retention,
  provider-secret encryption and console Settings are Milestone 7, see
  [docs/operations.md](operations.md) and ADR 0013.
