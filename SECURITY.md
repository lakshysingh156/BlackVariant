# Security policy and threat model

Blackvariant replays recorded AI agent runs. Traces, scenarios and run
payloads are attacker-controlled data. The repository's current milestone is
Milestone 6. This document lists the threats we design against, the controls
for each, and honestly marks what is implemented today versus planned.

Report vulnerabilities privately to the maintainers through GitHub security
advisories on this repository. Do not open a public issue for a vulnerability.

## Core design constraints

- The server never executes user agent code. Agent code runs only in the
  user's process (laptop or CI). See ADR 0002.
- The simulator never touches real systems: any tool classified as write-class
  must resolve to a fake implementation; otherwise the run raises
  `RealSideEffectError` and fails.
- The server performs no outbound requests to user-supplied URLs (no SSRF
  surface). It makes no LLM provider calls yet; when provider adapters are
  added they go through one interface (ADR 0004 / future ADR), not arbitrary
  URLs.

## Threats and controls

| # | Threat | Controls | Status |
|---|---|---|---|
| 1 | Malicious traces, scenarios and run payloads | Strict Pydantic validation with `extra="forbid"`; byte, JSON-depth, count and string limits; never `eval`, `exec` or `pickle`; UI renders data as text through React, never as HTML | Done M1: strict trace schema, 256 KiB cap, depth 32, 200 steps. Done M2: scenario YAML safe loader (no anchors/aliases, core booleans, 128 KiB / 20k-node / depth-32 caps), strict scenario schema, regex compiled at validation, Python predicates stored as strings and never resolved server-side. Done M3: strict run schema, 2 MiB cap, depth 32, max 50 scenarios / 20 repeats / 100 checks / 200 flags / 200 steps per repeat / 5,000 total steps; server recomputes verdicts; UI uses React text rendering only (no `dangerouslySetInnerHTML` or `innerHTML`). Done M5: Markdown reports escape HTML entities and Markdown special characters and only embed clean `http(s)` links; JUnit XML sanitizes control characters and escapes text; PR comments are plain Markdown bodies |
| 2 | Leaked secrets in traces | Redaction of known secret shapes before storage and in logs; raw trace/scenario/run content never logged; retention and deletion controls | Done M1: SDK redacts at finalize with key-name rules + credential regexes, log redaction in `redaction.py`, logs never include trace bodies. Done M3: run payloads and verdict reasons are never logged; access logs contain ids/paths only. Retention and deletion M7 |
| 3 | Compromised API key | API keys shown once, stored hashed, project-scoped, revocable, with last-used time; write endpoints rate limited; audit log; console keeps key only for the tab | Done M1: SHA-256 hash at rest, shown once (CLI-only creation), revocable, `last_used_at`, project scope. Done M3: console sends the key only in an `Authorization` header to same-origin `/v1`, stores it in `sessionStorage` (not `localStorage`, cookies or URLs), masks it in the UI and clears it on Disconnect; documented residual XSS risk until M7 cookies/CSP. Rate limiting, audit log and CSP M7. Done M5: the GitHub Action passes `BV_API_KEY` via the environment, never argv; PR comment token lives in `GITHUB_TOKEN`/env, is sent only in the `Authorization` header to the configured HTTPS GitHub API URL, and is never echoed in errors, reports or JSON |
| 4 | Cross-project data access | Role model owner/member/viewer; every query project-scoped; tests proving cross-project isolation; session cookies HttpOnly, Secure, SameSite with CSRF protection, argon2id passwords, login rate limiting | Project scoping + isolation tests Done M1 (traces/keys), M2 (scenarios/versions/from-trace), M3 (runs, verdict rows, scenario resolution, idempotency keys) and M4 (comparison evidence starts from the project's run; scenario trends and project trends join through runs; foreign scenario/run ids get 404); roles, sessions, CSRF, login rate limiting M7 |
| 5 | Prompt injection in traced content | Judge and replay calls treat content as data: structured outputs, no tools exposed to the judge, no secrets in the prompt context | No judge or LLM provider calls exist yet. When judges are added (later/v1.5), content is passed as data and never as instructions |
| 6 | Runaway LLM spend | Max repeats and bounded payloads; per-run and per-project token and cost budgets, timeout, concurrency caps, project kill switch | Done M3: repeats bounded 1-20, at most 50 scenarios and 5,000 steps per run, synchronous in-request work bounded by the 2 MiB cap. Budgets, timeouts, concurrency caps and kill switch M7 (no LLM spend is possible yet because no provider adapters exist) |
| 7 | Malicious content in the console | Text-only rendering, no raw HTML, strict TypeScript, strict CORS/same-origin proxy, CSP | Done M3: React escapes all API fields (scenario names, candidate names, reasons, error details); no HTML injection sinks exist; UI served same-origin and API called via relative `/v1` so no cross-origin CORS is opened. Done M5: generated Markdown escapes untrusted text and restricts link targets, so comment bodies and reports cannot inject HTML or arbitrary Markdown links. CSP and session cookies M7 |

## Implemented in Milestone 0

- Request ids on every response; unhandled errors return RFC 7807 problem
  documents with no stack traces or internal messages.
- Baseline response headers: `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`. Caddy adds the same
  baseline for the web build and API proxy responses.
- Log redaction processor for secrets in structured log values.
- Configuration from environment only; URLs validated; no secrets in code.
- Containers run as non-root (`uid 10001`) with pinned base images.
- Web build enforces a strict TypeScript config, and a guard test rejects
  CSS that relies on gradients, shadows, backdrop filters or blur.
- Supply chain: `uv.lock` and `package-lock.json` committed; Dependabot for
  uv, npm, GitHub Actions and docker-compose; CI runs `pip-audit`,
  `npm audit`, gitleaks and CodeQL.

## Implemented in Milestone 1 (trace ingest)

- Trace payloads are validated by strict Pydantic models (`extra="forbid"`);
  a body that tries to set `project_id` or other server-owned fields is
  rejected with 422.
- Size and depth limits before validation: 256 KiB body cap (checked against
  `Content-Length`, read chunk by chunk so a missing or wrong length still
  stops at the cap, returning 413), JSON depth 32, at most 200 steps
  and 200 messages, 65,536-char strings, 50 metadata keys, 20 tags. No
  recursion on untrusted depth; no `eval`/`exec`/`pickle`.
- SDK redaction runs before validation at `finish()`: sensitive key names
  (`authorization`, `api_key`, `password`, `secret`, `token`, `cookie`,
  `credential`) are replaced whole, and free text is scrubbed for Bearer/Basic
  headers, provider key shapes (`sk-`, `sk-ant-`, `sk-proj-`, `bv_`),
  credentials in connection URLs and `key=value` pairs. Input dicts are never
  mutated.
- API keys: `bv_` + 32 random bytes; only the SHA-256 hex digest and a 12-char
  prefix are stored. Plaintext is printed once by `bv keys create` and cannot
  be retrieved again. Rejected when revoked; `last_used_at` is recorded.
- Every trace and key query takes `project_id` from the authenticated key.
  Integration tests assert tenant A gets 404 for tenant B's trace and never
  sees tenant B's traces or keys.
- `POST /v1/traces` requires `Idempotency-Key`; reuse with a different body is
  409, not a silent overwrite.
- Trace content and request bodies are never logged; access logs contain only
  method, path, status, duration and request id.

Rate limiting on write endpoints is **not** implemented yet (Milestone 7), and
there is no retention/deletion API yet.

## Implemented in Milestone 2 (scenarios, simulation and local replay)

- Scenario YAML is untrusted input parsed by a `yaml.SafeLoader` subclass:
  anchors and aliases are rejected outright, YAML 1.1 boolean and timestamp
  resolvers are replaced with core-schema rules, input is capped at 128 KiB
  and 20,000 nodes, JSON depth is limited to 32 and the document is validated
  by strict Pydantic models (`extra="forbid"`) with bounded counts, string
  lengths and regex length. No `eval`, `exec`, `pickle` or dynamic import runs
  on the server.
- Python predicate checks (`type: python`) are accepted only as
  `package.module:function` strings matching a strict pattern; a test asserts
  the API stores them without importing or calling anything. `bv replay` and
  `run_scenario` resolve them locally in the user's own process. Replay agent
  and fakes entry points are likewise loaded only by the local CLI.
- Scenario versions are immutable: the API exposes no update or delete route;
  uploads append version N+1 and a failed validation leaves `latest_version`
  and existing versions unchanged. Every scenario/version query is scoped to
  the authenticated key's `project_id`; integration tests prove tenant A gets
  404 for tenant B's scenario and for a from-trace request naming tenant B's
  trace, and lists never include other projects. `source_trace_id` is
  `ON DELETE SET NULL`.
- Replay safety guard: `ToolSimulator` owns no real tool implementations, and
  the handler map handed to the agent routes every non-empty tool name to the
  simulator. `fallback` with a `write` tool, or any unclassified tool (which
  defaults to `write`), raises `RealSideEffectError` and fails the run.
  Unmatched calls under `fail` raise `UnmatchedToolCallError` and fail the run
  even when the agent catches the exception. Unit tests cover each policy and
  the write guard.
- Outbound network isolation in local replay: unit tests replace
  `socket.socket.connect`/`connect_ex` and `socket.getaddrinfo` with guards
  that raise and record the address, then run both `run_scenario` and
  `compare_scenario` on the example refund scenario and require zero attempts.
  A companion test proves the guard fails a real outbound attempt. No provider
  adapters exist yet; when they are added they must be the only allowlisted
  transport.
- Simulated fakes receive a deep copy of `initial_state` and each run gets a
  fresh fake; the agent never sees the original scenario state, and recorded
  results are deep-copied to callers.
- Scenario payloads, YAML and replay steps are never logged by the API.

## Implemented in Milestone 3 (repeats, verdicts, run uploads and console)

- **Run payloads are untrusted.** `POST /v1/runs` checks `Content-Length` and
  streams the body against a 2 MiB cap (413 `run-too-large`), parses JSON, rejects
  nesting over depth 32 (422 `run-too-deep`), then validates strict Pydantic
  models (`extra="forbid"`) with bounded scenarios (50), repeats (1-20), checks
  (100), flags (200), steps per repeat (200), total step rows (5,000), metadata
  keys (50) and strings. Step payloads reuse the already-hardened trace `Step`
  schema. `Idempotency-Key` must match `[A-Za-z0-9._:-]{1,128}` or the request
  is rejected with 400.
- **Server-side verdicts only.** The wire schema has no verdict field. Each
  repeat's `passed` must equal `status == "ok" and all(checks passed)` or the
  request is rejected; the server recomputes every scenario verdict and the run
  aggregate from pass counts with the same pure verdict function used locally.
  A client cannot upload a passing run containing failing checks. Malformed
  payloads (non-contiguous indexes, mixed repeat counts, duplicate scenarios,
  status/error mismatch) return 422 with no rows written.
- **Idempotency and scoping.** Same project + key + body replays the stored run
  (200, `Idempotent-Replayed: true`); a different body returns 409; key reuse
  across projects is independent. Referenced scenarios must exist in the
  caller's project and their `scenario_version` is validated against stored
  versions, otherwise 422 `run-scenario-not-found` with no rows created. Run
  list, detail and verdict queries always filter by the authenticated key's
  `project_id`; integration tests prove tenant B cannot see tenant A's runs,
  cannot attach to tenant A's scenarios, and that run routes reject missing,
  malformed and revoked keys. Idempotency records keep only the key hash and
  `run_id` (`ON DELETE SET NULL`); payloads are never logged.
- **Repeat safety.** Every repeat builds a fresh fake world from
  `initial_state` and a fresh recorder, so uploads cannot carry state between
  repeats. Agent and fakes callables are reused across repeats and documented
  as required to be stateless.
- **Console connection and rendering.** The web app uses same-origin relative
  `/v1` requests. In local development Vite proxies `/v1` to the API; in
  Compose, Caddy serves the SPA and proxies `/v1/*` to `api:8000`, so no CORS
  relaxation is needed. The project API key is verified with
  `GET /v1/runs?limit=1` before being shown, stored only in `sessionStorage`
  under `bv-api-key` for the tab, masked in the sidebar (for long keys, first 8
  and last 4 characters), sent only in the `Authorization` header, and removed
  with the query cache on Disconnect. It is never placed in `localStorage`,
  cookies, URLs, logs or client-side HTML. All API-provided text (run names,
  candidate text, scenario names, verdict reasons, RFC 7807 detail and request
  id) is rendered as React text nodes; the codebase contains no
  `dangerouslySetInnerHTML` or `innerHTML`. A design guard test keeps gradients,
  shadows, backdrop filters and blur out of the CSS.
- **Known residual risk (explicit M3 limitation):** because the key lives in
  `sessionStorage`, a script injection on the console origin could read it.
  The key is project-scoped and revocable, the UI has no HTML injection sink,
  and CSP arrives in M7; M7 replaces the key field with login and HttpOnly
  Secure SameSite cookies plus CSRF protection.

## Implemented in Milestone 4 (scenario validation, comparison evidence, trends and editor)

- **A global request body cap backs every endpoint.** Middleware rejects any
  body over 4 MiB with 413 `request-too-large` before routing when
  `Content-Length` declares it, and counts streamed chunks when the length is
  missing or understated. It sits inside the request-context middleware so the
  problem document still carries `X-Request-ID` and baseline security headers.
  Endpoint caps (256 KiB traces, 2 MiB runs, 131,072-character / 131,072-UTF-8-byte
  scenario YAML) stay tighter and return their specific error codes. FastAPI JSON endpoints
  with no streaming reader of their own are bounded by the 4 MiB cap before
  Pydantic parses them.
- **Validation is stateless and inert.** `POST /v1/scenarios/validate` accepts
  a strict `{"yaml": "..."}` body capped at 131,072 characters at the schema
  and 131,072 UTF-8 bytes in the parser, then feeds it through the same hardened `parse_scenario_yaml` path as scenario creation
  (safe loader, no anchors/aliases, core booleans, 128 KiB / 20k-node /
  depth-32 caps, strict schema). It returns a validation result or per-field
  errors; it creates no rows, calls no agent code, and does not resolve or
  import `python` predicate checks. Requires a valid project API key.
- **Comparison evidence is scoped twice.** `GET /v1/runs/{run_id}/scenarios/
  {scenario_id}` resolves the run inside the authenticated project first
  (`404 run-not-found`), then requires a verdict row for that scenario in that
  run (`404 scenario-comparison-not-found`). A foreign run or an unrelated
  scenario cannot be used to probe existence or read baseline/candidate steps,
  checks, answers or errors. Integration tests cover cross-project and
  unrelated-scenario cases.
- **Trends are project-scoped read-only projections.** `GET /v1/trends` and
  `GET /v1/scenarios/{id}/trends` join stored verdicts through runs filtered by
  the authenticated `project_id`; a scenario from another project returns 404,
  scenarios with no verdicts never appear in the project list, and malformed
  cursors return 400. No scenario content or steps are logged or echoed beyond
  the stored verdict reason and ids.
- **Editor and evidence UI render as text only.** The scenario editor sends
  YAML text to the validation/save endpoints and never evaluates, renders as
  HTML or stores it in the DOM as markup. Compare diffs (tool-call sequences,
  argument leaves, expanded step payloads) are computed as data and rendered as
  React text nodes; no `dangerouslySetInnerHTML` or `innerHTML` exists. The CSS
  guard test still forbids gradients, shadows, backdrop filters and blur.
- **Key handling is unchanged from M3.** The console still keeps the project
  API key in `sessionStorage` for the tab and sends it only in the
  `Authorization` header to same-origin `/v1`; the residual XSS risk and M7
  session-cookie replacement remain as documented above.

## Implemented in Milestone 5 (CI, reports, PR comments and Action)

- **No server trust boundary changed.** `bv ci` and the report renderers run in
  the user's CI process; no agent code, YAML, report or comment content is sent
  to the Blackvariant server beyond the same validated `POST /v1/runs` payload
  as M3. The server gains no endpoint, no outbound request path and no
  migration.
- **Report injection is neutralised.** Markdown and JUnit renderers treat
  scenario names, verdict reasons, candidate names, run names and upload errors
  as untrusted: Markdown collapses whitespace and escapes `&`, `<`, `>`, `\`,
  backticks, `*`, `_`, `[`, `]` and `|`; embedded links require `http(s)` and
  reject `()`, `<>` and backslashes. JUnit replaces XML-invalid control
  characters with U+FFFD before escaping. A human-controlled GitHub PR comment
  therefore cannot be tricked into arbitrary HTML or link injection by a
  malicious scenario or error message.
- **PR comment token handling.** `--post-pr-comment` validates the token,
  `owner/name` repository, positive PR number and comment author before any
  replay starts. The token is sent only in the `Authorization: Bearer` header
  to the GitHub REST API base URL; that URL must be HTTPS except loopback
  (`localhost`, `127.0.0.1`, `::1`), so the token is not sent in plaintext.
  Error messages and JSON output include only HTTP status, GitHub's `message`
  field and comment ids/URLs, never the token or request headers. Only a
  comment containing the hidden Blackvariant marker authored by the configured
  login (`github-actions[bot]` by default) can be updated; markers posted by
  other users are ignored and create a new comment.
- **GitHub Action input safety.** Inputs are passed to the single Bash step as
  environment variables; the script never interpolates `${{ inputs.* }}` into
  shell source, passes the project API key only as `BV_API_KEY` (not an
  option in argv), passes scenario specs after `--`, and trims CR/outer spaces
  from scenario lines. The manifest unit test asserts these invariants and
  that the token is not echoed.
- **Local failure behavior.** Upload failure still writes local reports before
  the command exits `1`; comment failure prints a warning to stderr and is
  reported in JSON but does not change the verdict exit code. Report paths are
  created with UTF-8 writes; invalid paths exit `2`.
- **CSV export.** `--csv`, `GET /v1/runs/{id}/export.csv` and the console Export
  CSV button share the same renderer. Untrusted text cells are quoted per RFC
  4180 and any cell starting with a spreadsheet formula prefix (`=`, `+`, `-`,
  `@`, tab, CR after optional spaces) is prefixed with `'`. The API export uses
  project-scoped auth, `Content-Disposition: attachment`, `Cache-Control:
  no-store` and the global `nosniff` header.
- **Known limitation (explicit):** The composite Action has not yet been observed on a GitHub-hosted runner or
  against a live pull request; its manifest and local CLI invocation are
  tested. Comment creation depends on the workflow granting
  `pull-requests: write`.

## Implemented in Milestone 6 (planted-regression benchmark)

- **No server trust boundary changed.** `bv benchmark` runs entirely in the
  local CLI process through the existing `compare_scenario` pipeline. It adds
  no HTTP endpoint, database table, migration, outbound request or evaluation
  of untrusted content on the server.
- **Candidate policies stay on simulated tools.** The refund and calendar
  policies in `benchmark/policies.py` receive only the replay runner's
  simulated `tools` handler mapping and never import or call the real example
  write tools. Every benchmark replay uses the example stateful fake worlds;
  the real `refund_order` and `book_meeting` tools are not reachable from
  replay.
- **Real-side-effect measurement is explicit.** Both example agents expose a
  module counter that increments only when their real write tool mutates real
  demo state. The benchmark records the total delta before and after the run as
  `real_side_effects`; the committed result is `0`. This counter is
  instrumentation on the example tools, not a syscall tracer; the unit
  `test_replay_isolation.py` suite separately blocks sockets and DNS and proves
  local replay/compare makes zero outbound attempts.
- **Baseline integrity.** The benchmark aborts with `BenchmarkError` if any
  baseline repeat fails, so a benchmark result cannot silently count checks
  that do not pass on the unmodified agent. No new dependency was added.

Not yet implemented from the broader spec: rate limiting on write endpoints,
scenario/run audit events, retention, spend controls, CSP and strict CORS
allowlist (all Milestone 7). LLM provider adapters, judge checks and
LLM-simulated users are not implemented; replay is local against recorded
calls and stateful fakes, and the server makes no outbound LLM calls. There is
no background worker, response cache, pinned sampling params, per-run
budget/timeout or SSE progress yet.

## Planned hardening (Milestone 7)

- Session auth, CSRF, role checks (owner/member/viewer), login rate limiting
  and argon2id passwords; replace `sessionStorage` API keys in the console
  with HttpOnly, Secure, SameSite cookies.
- Rate limits on write endpoints.
- Provider key encryption at rest (AES-GCM, key from environment), never
  logged, never returned by the API.
- Spend budgets, concurrency caps and kill switch.
- Strict CORS allowlist.
- CSP for the web app, audit log, retention policy, backups.
- Extend the outbound-network guard to allow only the provider interface once
  LLM provider adapters exist (local replay and compare are already covered by
  a socket/DNS-blocking test that must stay at zero attempts).

Items marked planned are TODO, not implemented. Each will be linked to its
test when it lands.
