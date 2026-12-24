# CI, GitHub Action, PR comments and reports

Milestone 5 adds `bv ci` for replaying a suite of scenarios as one run, Markdown,
JUnit XML and CSV writers, a JSON suite report, PR comment upsert and a composite
GitHub Action. Stored runs can also be exported as CSV from the API and console.
Decisions are in ADR 0011.

The server still never executes agent code. `bv ci` runs locally or in a CI
runner, imports the configured agent and fakes entry points in that process and
uploads only validated run evidence to the API.

## `bv ci`

```bash
uv run bv ci \
  scenarios/refund.yaml=0190f5c8-5f80-7a00-8000-000000000001 \
  scenarios/refund-already-refunded.yaml=0190f5c8-5f80-7a00-8000-000000000002@3 \
  --baseline-agent my_agent.baseline:run \
  --candidate-agent my_agent.candidate:run \
  --baseline-fakes my_agent.fakes:baseline_world \
  --candidate-fakes my_agent.fakes:candidate_world \
  --repeats 5 \
  --api-url https://blackvariant.example \
  --api-key "$BV_API_KEY" \
  --web-url https://console.blackvariant.example \
  --candidate-name prompt-v2 \
  --run-name "PR 42" \
  --markdown blackvariant-report.md \
  --junit blackvariant-junit.xml
```

### Scenario specs

Each positional argument is either a local path or an upload target:

| Spec | Meaning |
|---|---|
| `PATH` | Replay the local YAML file only; no upload |
| `PATH=SCENARIO_UUID` | Replay `PATH`, upload it as `SCENARIO_UUID` using its latest version |
| `PATH=SCENARIO_UUID@VERSION` | Same, pinned to `VERSION` (1 or later) |

Limits and rules:

- 1 to 50 scenarios per invocation (matching the run API limit).
- Either every spec has an upload id or none does. Mixed local/upload specs and
  duplicate scenario ids exit `2` before anything runs.
- The spec is split on the last `=`, so paths containing earlier `=` characters
  are accepted.
- In upload mode the API key and URL are required: `--api-url`/`--api-key` or
  `BV_API_URL`/`BV_API_KEY`.
- Scenarios are replayed by the local entry points; the uploaded ids only label
  the results and are resolved by the server inside the key's project.

### Replay and upload

`bv ci` loads all scenarios and entry points once, then runs
`compare_scenario` for each scenario with the configured repeat count (default
5, range 1-20). Each repeat builds a fresh fake world and recorder. Agent and
fakes callables are reused across scenarios and repeats, so they must be
stateless.

In upload mode the suite builds one combined `POST /v1/runs` payload with all
scenarios in spec order, validates it with the same `RunCreate` model as
`bv compare`, and uploads it once with a fresh UUIDv7 `Idempotency-Key`. The
server recomputes every scenario verdict and the run aggregate; the CLI never
sends local verdicts.

`--web-url` (or `BV_WEB_URL`) sets the console base for the run permalink; it
defaults to the API URL. A successful upload yields
`<web-url>/runs/<run-id>`.

### Exit codes

| Code | Meaning |
|---|---|
| `0` | Suite has no `regression` verdict, and any requested upload and report writing succeeded |
| `1` | At least one scenario is `regression`, or the run upload failed |
| `2` | Invalid input, scenario spec, config, scenario file, entry point or report path |

A `flaky` verdict is quarantined and does not block. `improved` and `pass` do
not block. A PR comment failure prints a warning to stderr, is recorded in JSON
output, and does not change the exit code; an upload failure still writes local
reports before exiting `1`.

## Reports

### Markdown (`--markdown PATH`)

Written by `bv compare` and `bv ci`. The report contains:

- overall verdict and scenario counts;
- candidate label, run name, run link when uploaded (or `Upload failed: ...` /
  local-run status);
- a table with scenario name, verdict (flaky marked `quarantined`), baseline
  and candidate pass counts, flakiness score and reason.

Untrusted text (scenario names, reasons, candidate names, errors) is collapsed
to single lines and escaped: `&`, `<`, `>` as HTML entities and Markdown
special characters (`\`, backtick, `*`, `_`, `[`, `]`, `|`) with backslashes.
Only `http(s)` URLs without `()`, `<>` or backslashes are embedded as links.

### JUnit XML (`--junit PATH`)

Written by `bv compare` and `bv ci`. One `<testsuite>` contains one `<testcase>`
per scenario:

| Verdict | JUnit element |
|---|---|
| `regression` | `<failure type="regression">` with reason and counts |
| `flaky` | `<skipped>` (quarantined) |
| `pass`, `improved` | `<system-out>` summary |

Suite `<properties>` record overall `verdict`, `candidate`, `run_name`,
`run_url` (when available) and `upload_error` (when upload failed). Times are
the sum of baseline and candidate repeat latencies in seconds. XML-invalid
control characters in untrusted text are replaced with U+FFFD before escaping.

### CSV (`--csv PATH`)

Written by `bv compare` and `bv ci`. The header is fixed:

```text
run_name,run_id,candidate_name,scenario_id,scenario_name,scenario_version,verdict,blocks_release,quarantined,baseline_passed,baseline_repeats,baseline_pass_rate,candidate_passed,candidate_repeats,candidate_pass_rate,flakiness_score,noise_margin,reason,run_url
```

Each scenario is one row. Rates, flakiness and noise margin are formatted with
four decimals; booleans are `true`/`false`. `run_id` is empty in CLI reports
(the upload response id is not part of the pre-upload suite) and set in server
exports. Untrusted text cells that begin with `=`, `+`, `-`, `@`, tab or CR
(after optional leading spaces) are prefixed with `'` so spreadsheet software
does not evaluate them as formulas; commas, quotes and newlines are handled by
standard CSV quoting.

### CSV export from the API and console

- `GET /v1/runs/{run_id}/export.csv` returns `text/csv; charset=utf-8` with
  `Content-Disposition: attachment` and `Cache-Control: no-store`. It uses the
  same project-scoped authentication as the other run endpoints and returns
  `404 run-not-found` for runs outside the caller's project.
- The run detail page has an **Export CSV** button that fetches the endpoint
  with the session API key, downloads `blackvariant-run-<id>.csv`, and shows an
  inline error while keeping the run view if the export fails.

### JSON (`--json`)

`bv ci --json` prints one JSON object on stdout (warnings go to stderr):

```json
{
  "run": "PR 42",
  "candidate": "prompt-v2",
  "verdict": "regression",
  "blocks_release": true,
  "counts": {"total": 2, "regression": 1, "flaky": 0, "improved": 0, "pass": 1},
  "uploaded": true,
  "run_url": "https://console.example/runs/<id>",
  "upload_error": null,
  "scenarios": [ ... per-scenario comparison dicts ... ],
  "uploaded_run": { ... server response ... },
  "pr_comment": {"status": "posted", "id": 123, "url": "https://github.com/..."}
}
```

`pr_comment` is present when PR commenting was requested and is
`{"status": "failed", "error": "..."}` on failure. `bv compare --json` remains
the single-scenario comparison output, with `uploaded_run` and `run_url` added
when applicable.

## PR comments

```bash
uv run bv ci ... \
  --api-url https://blackvariant.example \
  --api-key "$BV_API_KEY" \
  --post-pr-comment \
  --pr-number 42 \
  --github-repository acme/agent
```

Options and environment fallbacks:

| Option | Environment | Notes |
|---|---|---|
| `--post-pr-comment` | — | Required to post or update a comment |
| `--github-token` | `GITHUB_TOKEN` | Prefer the environment so the token is not in argv |
| `--github-repository` | `GITHUB_REPOSITORY` | `owner/name` |
| `--pr-number` | `BV_PR_NUMBER` | Pull request number (>= 1) |
| `--github-api-url` | `GITHUB_API_URL` | Defaults to `https://api.github.com`; must be HTTPS except loopback |
| `--github-comment-author` | `BV_GITHUB_COMMENT_AUTHOR` | Defaults to `github-actions[bot]`; only this login's marked comment is updated |

Behavior:

- The Markdown report is posted as the comment body with a hidden marker,
  `<!-- blackvariant:pr-comment -->`.
- Existing PR comments are listed with pagination (100 per page, up to 20
  pages). Only a comment whose body contains the marker and whose author login
  equals `--github-comment-author` is updated; a marker posted by another user
  is ignored and a new comment is created.
- If updating the existing comment returns `403` or `404`, the CLI falls back
  to creating a new comment.
- The token is sent only in the `Authorization: Bearer ...` header to the
  configured GitHub API URL (HTTPS required), and is never included in error
  messages, report content or JSON output.
- Bodies are capped at GitHub's 65,536-character limit; longer reports fail the
  comment and print a warning.

## GitHub Action

The repository root contains a composite action in `action.yml`.

```yaml
name: Blackvariant

on:
  pull_request:

permissions:
  contents: read
  pull-requests: write

jobs:
  regression:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v6
        with:
          enable-cache: true
      - uses: lakshysingh156/BlackVariant@main
        with:
          api-url: ${{ vars.BLACKVARIANT_API_URL }}
          api-key: ${{ secrets.BLACKVARIANT_API_KEY }}
          scenarios: |
            scenarios/refund.yaml=0190f5c8-5f80-7a00-8000-000000000001
            scenarios/refund-already-refunded.yaml=0190f5c8-5f80-7a00-8000-000000000002
          baseline-agent: my_agent.baseline:run
          candidate-agent: my_agent.candidate:run
          baseline-fakes: my_agent.fakes:baseline_world
          candidate-fakes: my_agent.fakes:candidate_world
          candidate-name: prompt-v2
          run-name: "PR ${{ github.event.pull_request.number }}"
          web-url: ${{ vars.BLACKVARIANT_CONSOLE_URL }}
          markdown-report: blackvariant-report.md
          junit-report: blackvariant-junit.xml
          csv-report: blackvariant-report.csv
      - if: always()
        uses: actions/upload-artifact@v4
        with:
          name: blackvariant-reports
          path: |
            blackvariant-report.md
            blackvariant-junit.xml
            blackvariant-report.csv
```

Inputs: `api-url`, `api-key`, `scenarios`, `baseline-agent`, `candidate-agent`
(required); `baseline-fakes`, `candidate-fakes`, `repeats` (default `5`),
`candidate-name` (default `candidate`), `candidate-description`, `run-name`
(default `Blackvariant CI`), `web-url`, `markdown-report` (default
`blackvariant-report.md`), `junit-report` (default `blackvariant-junit.xml`),
`csv-report` (default `blackvariant-report.csv`), `pr-comment` (default `true`), `github-token`, `github-repository`,
`github-api-url`, `pr-number`.

Outputs: `markdown-report`, `junit-report` and `csv-report` (the chosen paths).

Implementation details:

- Inputs are passed to the shell step through environment variables; no
  `${{ inputs.* }}` expression is interpolated into the script, and the API key
  is passed as `BV_API_KEY`, never as a CLI argument. The test suite inspects
  `action.yml` for these invariants.
- Runner selection: if `uv` is available and the checked-out project has a
  `pyproject.toml`, it runs `uv run --locked --with <action path> bv` when
  `uv.lock` exists, or `uv run --with <action path> bv` otherwise. Without a
  `pyproject.toml`, it uses `bv` on `PATH`. If none is available, the step exits
  `2` with an explanatory error.
- Scenario input is split on newlines (CRLF trimmed, outer whitespace stripped,
  blank lines ignored) and passed after `--` so YAML paths cannot be parsed as
  CLI options.
- PR comments are added only when `pr-comment` is true, a PR number is
  available (input or `github.event.pull_request.number`), a token is present
  (input or `github.token`) and a repository is known. On non-PR events the
  comment step is skipped and `--post-pr-comment` is not passed.
- Tokens are passed through `GITHUB_TOKEN` in the action environment. If the
  workflow does not grant `pull-requests: write`, the GitHub API rejects comment
  creation; the CLI reports a warning and the job result still follows the
  replay verdict and upload status.

## Not in Milestone 5

- The composite action is validated locally (manifest test plus running the
  same `uv run --with <action path> bv --help` command and CLI flows). It has
  not yet been exercised on a GitHub-hosted runner or used to comment on a live
  pull request; do not claim a live Action run until one is observed.
- No GitHub Checks API annotations, SARIF upload, commit status API, inline
  review comments or artifact upload inside the action (use your own workflow
  `upload-artifact` step as above).
- Replay is still local and deterministic against fakes/recorded calls; no LLM
  provider adapters, judge checks, worker queue, retention or auth changes are
  part of M5.
