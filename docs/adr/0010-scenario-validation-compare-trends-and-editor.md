# ADR 0010: Scenario validation, comparison evidence, trends and the scenario editor

- Status: accepted (console API-key connection model superseded by ADR 0013)
- Date: 2026-12-23

## Context

Milestone 3 stored runs, verdict rows and per-repeat steps, and the console
could list runs and show verdicts. Milestone 4 must let a reviewer edit a
scenario YAML safely, inspect the baseline and candidate evidence behind a
verdict, and see whether a scenario is getting healthier or worse over time.
The server still never executes agent code or scenario content, and no new
dependencies are allowed.

## Decision

- **Stateless YAML validation** (`POST /v1/scenarios/validate`): request body
  `{"yaml": "..."}` (1..131,072 chars, `extra="forbid"`). The endpoint uses the
  same `parse_scenario_yaml` path as creation (safe loader, no aliases, core
  booleans, 128 KiB / 20k-node / depth-32 caps, strict scenario schema). It
  always answers 200 with `valid`, `kind`
  (`ok|too_large|invalid_yaml|too_deep|validation`), an optional `message`,
  per-field `errors` (`location`, `message`, `type`) and, when valid, a compact
  `summary` (name, description, tags, user turns, checks, recorded calls, read
  and write tools). It requires a project key but reads or writes no rows, so
  the editor can validate on every debounce without creating audit noise or
  race conditions. Python predicate checks are still only checked as strings.
- **Run comparison evidence** (`GET /v1/runs/{run_id}/scenarios/{scenario_id}`):
  returns `{run, verdict, baseline, candidate}`. `run` and `verdict` reuse the
  existing summary/verdict models; `baseline` and `candidate` are the stored
  `run_items` for that run/scenario, ordered by `repeat_index`, each with
  status, passed, error, final answer, step/check counts, cost, latency, checks,
  flags and the full replay steps. Lookup starts from the authenticated
  project's run (`404 run-not-found`), then requires a verdict row for the
  scenario in that run (`404 scenario-comparison-not-found`), so a run id from
  another project or a scenario that was never part of the run cannot be
  probed for existence.
- **Trends as read-only projections**:
  - `GET /v1/scenarios/{scenario_id}/trends` checks the scenario exists in the
    caller's project (`404 scenario-not-found`), then returns the scenario
    summary, lifetime `totals` (`pass_count`, `regression_count`,
    `flaky_count`, `improved_count`), `total`, and a keyset-paginated
    (`limit` 1-100, default 50, `cursor`) list of `TrendPointOut` rows
    newest-first by `(created_at, verdict_id)`. Each point carries verdict id,
    run id/name, candidate name, scenario id/name/version, verdict,
    `blocks_release`, `quarantined`, repeats, pass counts and rates, flakiness
    score, noise margin, reason and created time.
  - `GET /v1/trends` lists scenarios with at least one verdict, ordered by
    `(latest_at, scenario_id)` newest-first with the same pagination. Each
    item carries the scenario summary, `latest_at`, lifetime `total`/`totals`,
    the latest point and up to 20 recent points newest-first. Scenarios without
    verdicts are excluded so the list reflects observed history, not the
    catalog.
  - Both queries join through runs and filter by the authenticated `project_id`;
    malformed cursors return 400 `invalid-cursor`. No new tables or migrations
    are needed: trends are computed from existing `verdicts`, `runs`,
    `candidates` and `scenarios` using the existing verdict/run indexes and
    project-scoped joins.
- **Web console** (no new dependencies):
  - `/scenarios` lists scenarios with tag filter, newest/oldest sort, cursor
    pagination, truncation of long tag lists, empty/loading/error/401 states
    and links to the editor and scenario trends.
  - `/scenarios/new` and `/scenarios/:scenarioId` are one editor page: a
    monospace YAML textarea with a byte counter, debounced validation against
    `POST /v1/scenarios/validate`, a validation card with per-field errors and
    summary, create/save-new-version actions (Ctrl/Cmd+S, unsaved-change guard
    on unload), and an immutable version history list. Invalid YAML disables
    saving. The UI never imports or executes scenario content.
  - `/runs/:runId/scenarios/:scenarioId` is the compare screen: verdict summary,
    release-block statement, independent baseline/candidate repeat selectors
    (defaulting to a passing baseline and failing candidate when present),
    per-variant stat cards and final answers, a checks table, a tool-call
    sequence diff (longest-common-subsequence alignment by tool name in
    `lib/diff.ts`), recursive argument diffs for matched calls with changed
    arguments (`lib/diff.ts::diffJson`), and expandable replay step payloads.
    Payloads are pretty-printed lazily on expand.
  - `/trends` and `/scenarios/:scenarioId/trends` show verdict history with
    counts, a CSS/DOM verdict strip (oldest to newest with an accessible text
    label), dense history tables, pagination ("load more"/"load older"), and
    links back to the scenario, run and compare evidence.
  - Diffing is pure TypeScript with unit tests; argument paths are built with
    readable dotted segments and bracket notation for non-identifier keys.
  - The API key still lives only in `sessionStorage` for the tab until M7.

## Consequences

- Validation is pure and cheap, but the editor is not a full YAML language
  server (no completion or schema hover); it reports the same errors the save
  path would.
- Comparison responses inline the stored steps for one scenario in one run.
  That is bounded by the existing run limits (50 scenarios, 20 repeats, 200
  steps per repeat) and HTTP response size; S3 offloading and streaming remain
  later work.
- Trends are computed on read. Current scale (project-scoped verdict rows with
  indexed joins and keyset pagination) is fine for PostgreSQL; materialized
  aggregates or worker rollups are deferred until measurements require them.
- The recent verdict strip summarizes at most 20 points in the list view and
  the page summary; full history is available through pagination.
- No new migration was required; schema history remains `0001`-`0003`.
