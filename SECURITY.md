# Security policy and threat model

Blackvariant replays recorded AI agent runs. Traces, scenarios and run
payloads are attacker-controlled data. The repository's current milestone is
Milestones 0-8 plus client-side provider adapters and console/CLI
enhancements. This document lists the threats we design against, the controls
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
  surface). It makes no LLM provider calls. Client-side `blackvariant.providers`
  adapters run only in the user's process and call fixed OpenAI or Anthropic
  endpoints (or a deterministic mock); they are never imported or invoked by
  the server.

## Threats and controls

| # | Threat | Controls | Status |
|---|---|---|---|
| 1 | Malicious traces, scenarios and run payloads | Strict Pydantic validation with `extra="forbid"`; byte, JSON-depth, count and string limits; never `eval`, `exec` or `pickle`; UI renders data as text through React, never as HTML | Done M1: strict trace schema, 256 KiB cap, depth 32, 200 steps. Done M2: scenario YAML safe loader (no anchors/aliases, core booleans, 128 KiB / 20k-node / depth-32 caps), strict scenario schema, regex compiled at validation, Python predicates stored as strings and never resolved server-side. Done M3: strict run schema, 2 MiB cap, depth 32, max 50 scenarios / 20 repeats / 100 checks / 200 flags / 200 steps per repeat / 5,000 total steps; server recomputes verdicts; UI uses React text rendering only (no `dangerouslySetInnerHTML` or `innerHTML`). Done M5: Markdown reports escape HTML entities and Markdown special characters and only embed clean `http(s)` links; JUnit XML sanitizes control characters and escapes text; PR comments are plain Markdown bodies |
| 2 | Leaked secrets in traces | Redaction of known secret shapes before storage and in logs; raw trace/scenario/run content never logged; retention and deletion controls | Done M1: SDK redacts at finalize with key-name rules + credential regexes, log redaction in `redaction.py`, logs never include trace bodies. Done M3: run payloads and verdict reasons are never logged; access logs contain ids/paths only. Done M7: configurable per-project/default retention purge deletes expired traces and runs and records an audit count; provider secrets are encrypted at rest and never logged or returned |
| 3 | Compromised API key | API keys shown once, stored hashed, project-scoped, revocable, with last-used time; write endpoints rate limited; audit log; console uses short-lived server-side sessions instead of storing keys | Done M1: SHA-256 hash at rest, shown once (CLI-only creation), revocable, `last_used_at`, project scope. Done M3: console sent the key only in an `Authorization` header to same-origin `/v1` and kept it in `sessionStorage` for the tab. Done M5: the GitHub Action passes `BV_API_KEY` via the environment, never argv; PR comment token lives in `GITHUB_TOKEN`/env, is sent only in the `Authorization` header to the configured HTTPS GitHub API URL, and is never echoed in errors, reports or JSON. Done M7: the console no longer stores API keys and uses HttpOnly session cookies (API keys remain for CI/CLI); authenticated writes share a Redis per-project rate limit; key revocation, run upload, scenario writes and project changes emit audit events |
| 4 | Cross-project data access | Role model owner/member/viewer; every query project-scoped; tests proving cross-project isolation; session cookies HttpOnly, Secure, SameSite with CSRF protection, argon2id passwords, login rate limiting | Project scoping + isolation tests Done M1 (traces/keys), M2 (scenarios/versions/from-trace), M3 (runs, verdict rows, scenario resolution, idempotency keys) and M4 (comparison evidence starts from the project's run; scenario trends and project trends join through runs; foreign scenario/run ids get 404). Done M7: cookie sessions with role checks (viewer/member/owner), project membership resolution via `X-BV-Project-ID`, CSRF tokens on unsafe cookie requests, argon2id passwords and Redis login rate limits; integration tests cover role boundaries and foreign projects |
| 5 | Prompt injection in traced content | Judge and replay calls treat content as data: structured outputs, no tools exposed to the judge, no secrets in the prompt context | The server makes no judge or provider calls. Client-side provider adapters record returned content as data; when LLM judges are added (later/v1.5), content is passed as data and never as instructions |
| 6 | Runaway LLM spend | Max repeats and bounded payloads; per-run and per-project token and cost budgets, timeout, concurrency caps, project kill switch | Done M3: repeats bounded 1-20, at most 50 scenarios and 5,000 steps per run, synchronous in-request work bounded by the 2 MiB cap. Done M7: owner-configurable per-run and monthly cost budgets, project kill switch and per-project concurrency leases enforced at `POST /v1/runs`; budgets use client-reported replay `cost_usd` from the local replay/provider-capable client; the server makes no provider calls. Still absent: server-side timeouts, worker queue and real provider invoice accounting |
| 7 | Malicious content in the console | Text-only rendering, no raw HTML, strict TypeScript, strict CORS/same-origin proxy, CSP | Done M3: React escapes all API fields (scenario names, candidate names, reasons, error details); no HTML injection sinks exist; UI served same-origin and API called via relative `/v1` so no cross-origin CORS is opened. Done M5: generated Markdown escapes untrusted text and restricts link targets, so comment bodies and reports cannot inject HTML or arbitrary Markdown links. Done M7: login sessions with CSRF, CSP on API, docs and console responses (through Caddy), strict credentialed CORS allowlist and `Cache-Control: no-store` on `/v1/*`; console CSP allows `style-src 'self' 'unsafe-inline'` for inline style attributes |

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

At Milestone 1, rate limiting on write endpoints was **not** implemented yet
and there was no retention/deletion API. Both arrived in Milestone 7 below.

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
- **Known residual risk at Milestone 3 (superseded in Milestone 7):** because
  the key lived in `sessionStorage`, a script injection on the console origin
  could read it. Milestone 7 removed the browser-stored API key and moved the
  console to HttpOnly session cookies with CSRF protection and CSP; see
  "Implemented in Milestone 7" below. API keys still exist for CLI/CI use.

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
- **Key handling was unchanged from M3 at Milestone 4.** The console kept the
  project API key in `sessionStorage` for the tab and sent it only in the
  `Authorization` header to same-origin `/v1`. Milestone 7 replaced this with
  session login and HttpOnly cookies (below).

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

At Milestone 6, rate limiting on write endpoints, audit events, retention,
spend controls, CSP and a strict CORS allowlist were not yet implemented. All
of those landed in Milestone 7 below.

## Implemented in Milestone 7 (accounts, console sessions, project controls and operations)

**Authentication and accounts**

- Users are created only through the admin CLI (`bv users create`, reviewed
  with `bv users list`). There is no public signup, invitation email,
  self-service password reset or SSO. `bv users set-password` replaces the
  argon2id hash and revokes every active session for that user. `bv members
  add|set-role|remove` manages project memberships with owner/member/viewer
  roles.
- Passwords are hashed with argon2id (`time_cost=3`, `memory_cost=65536`,
  `parallelism=4`, per-password salt) and must be 12-256 characters. Unknown
  email logins verify against a dummy hash so response timing does not reveal
  whether an account exists. Hashes and passwords are never logged.
- `POST /v1/auth/login` validates credentials, applies Redis rate limits per
  client IP and per hashed email (default 5 attempts per 300 s), creates a
  session and sets `bv_session` as an HttpOnly, `SameSite=Lax`, `Path=/`
  cookie. `Secure` is on in production (or when `BV_COOKIE_SECURE=true`).
  Session tokens are 32 random bytes; only their SHA-256 digest is stored, with
  `expires_at` (default 12 h, `BV_SESSION_TTL_HOURS`), last-seen updates and
  revocation. Login and logout write global `auth.login` / `auth.logout` audit
  events with no project id.
- `GET /v1/auth/me` returns the current user, CSRF token, memberships and
  active project; it does not return the session token. `POST /v1/auth/logout`
  is CSRF-protected, revokes the session row and clears the cookie.
- Every unsafe cookie-authenticated request (`POST`, `PUT`, `PATCH`, `DELETE`)
  must send the session's CSRF token in `X-CSRF-Token`, compared in constant
  time. Bearer API-key requests are not cookie-authenticated and do not use
  CSRF, but they authenticate as the `member` role.
- Project context for cookie sessions comes from `X-BV-Project-ID`. A missing
  header resolves only when the user belongs to exactly one project; multiple
  memberships without the header return 400 `project-context-required`, and a
  project the user is not a member of returns 403 `project-access-denied`.
  Roles rank `viewer < member < owner`. Viewer routes are read-only for project
  data; member routes cover traces, scenarios and runs; owner routes cover
  project settings, retention purge, members, provider secrets and the audit
  log. Tests in `tests/integration/test_auth_api.py` cover the role matrix and
  session expiry/revocation.

**Rate limits, concurrency and proxy trust**

- Authenticated unsafe requests are limited per project in Redis using a
  fixed-window counter (default 120 per 60 s, `BV_WRITE_RATE_LIMIT` /
  `BV_WRITE_RATE_WINDOW_SECONDS`). Over-limit requests get 429 with
  `Retry-After`. Login limits use the same store and Lua script. Anonymous
  public reads have their own per-IP limit (see Milestone 8 below).
- `POST /v1/runs` acquires a per-project Redis lease (sorted-set membership
  with 60 s expiry, released in `finally`) against the project's
  `max_concurrent_runs` or `BV_MAX_CONCURRENT_RUNS` (default 8). Over-limit
  uploads get 429 `run-concurrency-limit`; the lease is per in-flight request,
  not per replay duration.
- Both limiters fail closed: if Redis is unavailable or returns an error, the
  request gets 503 `security-store-unavailable` ("Security controls are
  temporarily unavailable" / "Run admission controls are temporarily
  unavailable") rather than bypassing the control. Request bodies are bounded
  before routing by the 4 MiB global cap as in Milestone 4.
- `X-Real-IP` is honored only when `BV_TRUST_PROXY_HEADERS=true`; the default
  is false so a direct client cannot spoof the client address for login rate
  limits. The bundled Caddy configurations overwrite `X-Real-IP` from the
  connection remote address.

**Browser and HTTP hardening**

- CORS is disabled unless `BV_CORS_ORIGINS` is set. Configured origins must be
  exact `http(s)://host[:port]` values: wildcards, paths, queries, fragments
  and userinfo are rejected at settings load. Credentialed CORS allows only
  the explicit methods and the API headers (`Authorization`, `Content-Type`,
  `Idempotency-Key`, `X-BV-Project-ID`, `X-CSRF-Token`, `X-Request-ID`) and
  exposes only `X-Request-ID`, `Retry-After`, `Idempotent-Replayed` and
  `Content-Disposition`. Normal single-origin deployments leave the allowlist
  empty because the console calls relative `/v1`.
- API responses carry `X-Request-ID`, `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`
  and `Cache-Control: no-store` for `/v1/*`; API routes get
  `default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`
  while `/v1/docs` gets a relaxed docs CSP. Error responses produced by the
  middleware include the same headers.
- The Caddy web configuration adds the console CSP
  (`default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline';
  img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none';
  base-uri 'none'; frame-ancestors 'none'; form-action 'self'`) and baseline
  security headers. The production Caddyfile terminates TLS with automatic
  certificates and adds HSTS. When the API serves the built console directly
  (`BV_WEB_DIR`, used by the Render image), it sends the same console CSP on
  non-API routes and keeps the strict API CSP on `/v1`, `/healthz` and
  `/readyz`. The theme pre-paint script is the external same-origin
  `/theme-boot.js`, so no inline script is needed. `style-src 'unsafe-inline'`
  is required for inline style attributes used by the UI; there is no unsafe
  script or eval.
- Console auth: after login the active project is held in memory from
  `GET /v1/auth/me`. Session and CSRF tokens remain in HttpOnly cookies and API
  responses; the app writes no session, token or project identifier to
  `localStorage`/`sessionStorage` (only the non-sensitive theme preference is
  stored). A 401 clears the session and query cache and
  shows an expiry notice. Viewers see read-only chrome: writes and owner
  settings are not offered and owner endpoints return 403. The owner settings
  screen covers General, Spend, Members, Provider keys and Audit log.

**Provider secrets**

- `PUT /v1/project/provider-secrets/{provider}` encrypts an `anthropic` or
  `openai` secret with AES-256-GCM before storage. The 32-byte key comes from
  base64 `BV_ENCRYPTION_KEY`; a fresh 12-byte random nonce is generated on
  every write. Ciphertexts are bound with associated data
  `bv:provider-secret:v1:{project_id}:{provider}`, so copying a row to another
  project or provider fails authentication on decrypt. Plaintext is capped at
  4096 bytes; empty secrets are rejected.
- The API returns metadata only (`provider`, `label`, `key_version`,
  created/updated timestamps, `configured=true`); it never returns or logs the
  secret. Missing or invalid `BV_ENCRYPTION_KEY` blocks writes with 503
  `encryption-not-configured`; reads/deletes still work on metadata. Deleting a
  secret removes the row; a new `PUT` overwrites the ciphertext and nonce
  (rotation under the same env key). There is no key-version re-encryption job
  yet: `key_version` stays 1, and rotating `BV_ENCRYPTION_KEY` requires
  re-entering secrets.
- Provider secrets are stored for future server-side use; the server makes no
  provider calls. Client-side adapters read `OPENAI_API_KEY` /
  `ANTHROPIC_API_KEY` from the local process environment instead.

**Spend controls and retention**

- Per-project settings (`GET/PATCH /v1/project/settings`, owner only):
  `kill_switch`, `monthly_budget_usd`, `max_cost_per_run_usd`, `retention_days`
  (1-3650 or null) and `max_concurrent_runs` (1-1000 or null); API keys and
  non-owners cannot change them. Updates are validated and audited
  (`project.settings_updated`).
- `POST /v1/runs` enforces these inside the same transaction that stores a new
  run. Existing idempotent replays are returned before policy checks. Kill
  switch returns 403 `kill-switch-enabled`; per-run or month-to-date cost over
  budget returns 402 with problem types `per_run_budget` or `monthly_budget`.
  Cost is the sum of client-reported `cost_usd` on the run's baseline and
  candidate repeats; because the server makes no LLM provider calls, these
  values are declared by the uploading client, not metered invoices.
  Budgets and the kill switch do not stop any local replay; they gate uploads.
- Retention purge (`bv retention purge [--project UUID]` or owner-only
  `POST /v1/project/retention/purge`) deletes traces, runs (cascading items,
  steps and verdicts), and idempotency keys older than each project's
  `retention_days` or `BV_DEFAULT_RETENTION_DAYS` (default 30), in a bounded
  transaction. Global purge (no project argument) also deletes audit events
  older than `BV_AUDIT_RETENTION_DAYS` (default 365) and expired/revoked
  session rows. Scenarios, versions, memberships and provider secrets are kept.
  A `retention.purged` audit event records counts. There is no background
  scheduler, so purges run only when an operator invokes the CLI or endpoint.
- Audit events are append-only rows written in the same transaction as the
  action they describe: `auth.login`, `auth.logout`, `trace.uploaded`,
  `scenario.created`, `scenario.version_added`, `run.uploaded`,
  `api_key.revoked`, `project.settings_updated`, `project.member_added`,
  `project.member_role_changed`, `project.member_removed`,
  `provider_secret.configured`, `provider_secret.deleted` and
  `retention.purged`. They store actor type and id, action, target id, request
  id and small metadata counts/booleans; they never store raw payloads,
  secrets, passwords or trace content. `GET /v1/project/audit` is owner-only,
  project-scoped, keyset-paginated and filterable by action; global auth events
  are not exposed by that endpoint.

**Deployment and backup operations**

- `deploy/compose.production.yml` runs postgres, redis, api and web with no
  published ports except web (Caddy on 80/443, automatic TLS when a domain is
  configured). The API mounts no host volumes, runs read-only with `cap_drop:
  ALL`, `no-new-privileges`, a tmpfs `/tmp`, and has a healthcheck; Postgres
  and Redis data use named volumes. `deploy/env.production.example` documents
  required values, including a stable `BV_ENCRYPTION_KEY` and cookie/security
  settings. Compose configuration is validated in CI/verification; this
  self-hosted Compose stack has not been deployed publicly. The separate Render
  Blueprint is live at https://blackvariant.onrender.com (free plans).
- `scripts/backup-postgres.sh` (local `pg_dump` or inside the Compose
  `postgres` service) writes a custom-format dump plus a SHA-256 sidecar with
  `umask 077`. `scripts/restore-postgres.sh` verifies the sidecar checksum and
  PGDMP header before connecting, requires interactive confirmation or
  `--yes`, and restores with `pg_restore`. Guard behavior is covered by
  `tests/unit/test_ops_scripts.py`; a live dump/restore against a production
  database is still an operator drill, not an automated test.
- `bv demo seed --email ...` creates an owner account (hidden password prompt
  or `--password-stdin`), a workspace project, four scenarios, two traces, six
  runs and audit history for the deterministic sample dataset; it is idempotent
  on the same slug. The Render Blueprint uses it to seed the public read-only
  workspace at https://blackvariant.onrender.com.

**What is still not implemented**

- No self-service signup, email verification, password-reset email, SSO, MFA,
  device/session management UI or account lockout beyond rate limits.
- No encryption-key rotation/re-encryption workflow; no server-side LLM
  provider execution or LLM judges. Client-side `blackvariant.providers`
  adapters exist for OpenAI, Anthropic and mock recording; provider secrets are
  stored but unused server-side, and budgets rely on client-reported
  `cost_usd`.
- No background worker, scheduled retention job, server-side replay timeout,
  SSE progress, response cache or real provider spend metering. Purge is manual
  (CLI or owner endpoint). The composite GitHub Action is tested locally but
  has not been observed on a GitHub-hosted runner or live PR. S3/MinIO offload
  is still not wired; traces and run payloads are inline within their caps.
- Security headers/CSP are added by Caddy in the built web image and by the
  FastAPI single-container mode used on Render; the Vite dev server does not
  send the console CSP or HSTS. The Render Blueprint is live over HTTPS with
  `BV_COOKIE_SECURE=true` and `BV_TRUST_PROXY_HEADERS=true`; the self-hosted
  Compose production stack has not been deployed publicly, and its TLS/HSTS
  behavior depends on the operator's domain and Caddy certificates.
- `tests/integration/test_auth_api.py` covers login/logout, CSRF, expiry,
  proxy trust, role checks and rate limits; `tests/integration/test_project_controls_api.py`
  covers settings, spend/kill switch, provider secrets, concurrency and
  retention; `tests/integration/test_security_headers.py` covers headers and
  CORS; `tests/integration/test_cli_admin.py` covers users/members/retention/demo
  seed; `tests/unit/test_security_primitives.py` covers argon2id, secret-box
  AAD/bounds, limiters and key decoding; `tests/unit/test_config.py` covers
  settings validation. Outbound-network isolation for local replay remains
  covered by `tests/unit/test_replay_isolation.py`. Client-side provider
  adapters live in `blackvariant.providers`; `tests/unit/test_providers.py`
  covers mock recording, OpenAI/Anthropic response parsing and HTTP failures
  using `httpx.MockTransport`, so the test suite makes no outbound calls.

## Implemented in Milestone 8 (public read-only guest access)

- **Opt-in and scoped.** `BV_PUBLIC_READ_PROJECT_SLUG` is off by default. When
  set, only that one project's read-only routes accept anonymous visitors:
  runs list/detail/scenario comparison/CSV export, scenario list/detail/version
  list/version detail and project/scenario trends (`require_reader`). Raw
  traces, API keys, project settings, members, provider secrets, audit log and
  every write remain behind `require_viewer` / `require_member` /
  `require_owner` and return 401 without credentials. The slug is trimmed,
  lowercased and validated at settings load (`test_config.py`).
- **Credentials never downgrade.** Any request carrying an `Authorization`
  header or `bv_session` cookie takes the strict authentication path, even if
  the value is empty or invalid; bad credentials return 401 instead of falling
  back to guest. Valid API keys and user sessions keep their real role and
  permissions. A project header that is malformed returns 400
  `invalid-project-id`; a different project returns 403
  `project-access-denied`; cross-project path ids still return 404. An unknown
  or disabled slug behaves as if public read were off.
- **Abuse limits and disclosure.** Anonymous reads consume a per-IP Redis
  fixed-window limit (default 300 per 60 s, `BV_PUBLIC_READ_RATE_LIMIT` /
  `BV_PUBLIC_READ_RATE_WINDOW_SECONDS`) that fails closed with 503 when Redis
  is unavailable and returns 429 with `Retry-After`. `GET /v1/auth/public`
  exposes only `enabled`, the public project's id/name/slug and the `viewer`
  role. Guest responses still carry the normal security headers/CSP and
  `Cache-Control: no-store`. The public config is an explicit deployment
  choice; operators who do not want anonymous reads leave the variable unset.
- **Console.** Anonymous boot enters a read-only guest preview only when
  `/v1/auth/public` reports it enabled; the shell labels it "Read-only
  preview", sends `X-BV-Project-ID` with no auth or CSRF headers, hides write
  actions, and offers Sign in. Signing out returns to the preview. No new
  browser storage is introduced.
- **Tests.** `tests/integration/test_public_read_api.py` covers anonymous
  reads across runs/scenarios/trends, 401 on every write and sensitive read
  with no rows created, cross-project 404 isolation, header validation,
  disabled/unknown slug, empty/invalid `Authorization` and stale cookie
  rejection, 429 rate limiting with `Retry-After` while API-key reads stay
  unaffected, valid credentials taking precedence, and the exact
  `/v1/auth/public` payload. `web/src/components/AppShell.test.tsx` covers
  guest bootstrap, preview-to-login and sign-out return.

## Implemented after Milestone 8 (client-side providers, CLI and console)

- **Client-side provider adapters.** `blackvariant.providers` (`MockProviderAdapter`,
  `OpenAIAdapter`, `AnthropicAdapter`) run only in the user's process, record
  calls through `bv.model_call` with pinned sampling parameters, raise
  `ProviderError` on upstream failures, read keys from the local environment
  and are never imported by server routes. Replay isolation tests still fail
  any outbound network call or DNS lookup made by replay itself; provider
  adapter tests use `httpx.MockTransport` and make no network calls.
- **CLI helpers.** `bv init` refuses to overwrite existing starter files unless
  `--force` is passed. `bv doctor` reports only whether `BV_DATABASE_URL` and
  `BV_API_KEY` are configured (never their values) and optionally probes
  `/healthz` and `/readyz`.
- **Console.** `/overview`, the `Ctrl+K` / `⌘K` command palette, trend
  sparklines and verdict distribution bars render API data as text through the
  existing React/CSP surface; guest preview permissions are unchanged.
