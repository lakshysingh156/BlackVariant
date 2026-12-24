# ADR 0011: CI suite command, report formats, PR comments and GitHub Action

- Status: accepted
- Date: 2026-12-24

## Context

Milestones 3 and 4 made single-scenario comparisons, uploads and console
evidence work. The product promise is that a pull request change can be checked
automatically: replay every scenario against baseline and candidate, upload one
run, publish readable evidence and block the pull request only on a regression.
The existing `bv compare` handles one scenario and local reports were only
human-readable stdout or JSON. The server must continue to never execute agent
code or make outbound requests motivated by user data.

## Decision

- **`bv ci` is a client-side suite runner.** It accepts one or more scenario
  specs (`PATH` or `PATH=UUID[@VERSION]`), requires all specs to upload or all
  to run locally, enforces the run API's 50-scenario limit and rejects
  duplicate ids before replay. It loads entry points once, calls
  `compare_scenario` per scenario, and (in upload mode) builds one combined
  `POST /v1/runs` payload validated by `RunCreate` and uploaded once with a
  fresh UUIDv7 `Idempotency-Key`. The server still recomputes all verdicts.
- **Suite aggregation is a pure local projection.** `reporting.suite.SuiteReport`
  combines existing per-scenario `ScenarioComparisonResult`s with optional
  scenario ids/versions and report context (candidate, run name, run URL,
  upload status/error). Its verdict uses the existing
  `aggregate_verdict` severity (`regression > flaky > improved > pass`); counts
  and JSON output are deterministic. `build_run_payload` reuses
  `ScenarioComparisonResult.to_scenario_payload`, so single-scenario and suite
  uploads produce the same wire shape.
- **Reports are generated locally from validated result objects.**
  - Markdown (`reporting.markdown.render_markdown`) shows verdict counts,
    candidate/run/link/upload status and a per-scenario table. Untrusted strings
    are whitespace-collapsed and escaped against HTML and Markdown syntax; only
    clean `http(s)` URLs without parentheses or angle brackets become links.
  - JUnit XML (`reporting.junit.render_junit`) maps `regression` to
    `<failure type="regression">`, `flaky` to `<skipped>`, and `pass`/`improved`
    to `<system-out>`, with suite properties for verdict, candidate, run name,
    run URL and upload error. Invalid XML control characters are replaced with
    U+FFFD before ElementTree serialisation.
  - JSON is the suite object plus optional `uploaded_run` and `pr_comment`
    blocks. Report files are still written when upload fails, and the CLI exits
    `1`; a verdict regression exits `1` after reports and optional comment are
    produced.
- **PR comments use the GitHub REST API directly with a hidden marker.** The
  Markdown report is posted with `<!-- blackvariant:pr-comment -->`. The client
  paginates PR comments, updates only a marked comment authored by the
  configured login (default `github-actions[bot]`), and otherwise creates a new
  comment. A `403`/`404` on update falls back to create. The token is sent only
  in the `Authorization` header to the configured API URL, which must be HTTPS
  except loopback; tokens, bodies and raw API responses are never logged or
  echoed in error messages. Comment failures warn on stderr and do not change
  the verdict exit code. Requesting a comment validates all target settings
  before replay (exit `2` if invalid).
- **GitHub Action is a thin composite wrapper.** `action.yml` documents inputs
  and report outputs and runs one Bash step that:
  - receives every input through environment variables, never direct
    `${{ inputs.* }}` interpolation or API-key arguments;
  - resolves the CLI via `uv run --locked --with <action path> bv`,
    `uv run --with <action path> bv`, project `uv run bv`, or `bv` on `PATH`;
  - passes scenario lines after `--` and enables `--post-pr-comment` only when
    the toggle is true and PR number, token and repository are available;
  - does not upload artifacts or annotate checks itself; workflows add their
    own `upload-artifact` step.
- **No new dependencies or migrations.** The implementation uses existing
  `httpx`, `Typer`, Pydantic models and the standard library. No database schema
  changed; server APIs are untouched.

## Consequences

- A CI job needs Python/uv (or a preinstalled `bv`) plus access to the project's
  agent and fakes entry points; replay remains local and deterministic.
- One `bv ci` invocation creates one run containing all scenarios, so the
  console shows a single release-blocking verdict and per-scenario evidence
  under one permalink.
- Markdown is intentionally a compact table, not a full diff; users follow the
  run permalink for compare evidence. JUnit carries reasons, not per-check
  detail.
- The composite action is covered by manifest tests and a local uv execution
  check, but a live GitHub-hosted run and real PR comment remain to be observed
  and must not be claimed until verified.

## Addendum: CSV export

CSV export was added after the initial M5 cut to close the reporting gap:

- `bv ci --csv PATH` and `bv compare --csv PATH` write one row per scenario with
  a fixed header, four-decimal rates and `true`/`false` booleans.
- `GET /v1/runs/{run_id}/export.csv` exports stored verdicts under project-scoped
  authentication with attachment and `no-store` headers. The run detail page
  downloads the same endpoint with the session API key.
- Untrusted text cells are neutralized against spreadsheet formula injection by
  prefixing formula starters with `'`; standard CSV quoting handles commas,
  quotes and newlines. No dependency was added; the renderer uses Python's
  standard `csv` module.
