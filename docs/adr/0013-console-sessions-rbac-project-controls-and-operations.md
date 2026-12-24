# ADR 0013: Console sessions, RBAC, project controls and production operations

- Status: accepted
- Date: 2026-12-24

## Context

Through Milestone 6 the API authenticated every route with a project API key,
and the console kept that key in `sessionStorage`. That was documented as an
explicit Milestone 3 limitation: any script injection on the console origin
could read the key, and there were no user accounts, roles, CSRF protection,
CSP, rate limits, audit events, retention controls, spend limits, encrypted
provider credentials, backups or production Compose topology. Milestone 7 must
close those gaps without introducing new dependencies, without letting the
server execute agent code, and without claiming a live hosted demo or live
backup drill that the repository cannot verify.

## Decision

Milestone 7 adds user accounts and cookie sessions for the console, retains
API keys for CLI/CI only, enforces roles and project controls server-side, and
ships a production Compose topology with backup/restore scripts.

Specifics:

- **Accounts and passwords.** `users` rows hold normalized lowercase emails and
  argon2id hashes (`time_cost=3`, `memory_cost=65536`, `parallelism=4`,
  12-256 character passwords). Unknown-email logins verify against a dummy hash
  for timing parity. Users are created and updated through the admin CLI
  (`bv users create|list|set-password`); changing a password revokes all of the
  user's sessions. There is no public signup, email reset, SSO or MFA in v1.
- **Sessions and CSRF.** `POST /v1/auth/login` applies Redis rate limits per
  client IP and per hashed email, creates a random session token (stored only
  as SHA-256 in `sessions`), and sets `bv_session` as HttpOnly, `SameSite=Lax`,
  `Path=/`, `Secure` in production or when `BV_COOKIE_SECURE=true`, with TTL
  from `BV_SESSION_TTL_HOURS`. `GET /v1/auth/me` returns user, memberships,
  active project and the session's CSRF token but never the cookie value.
  Unsafe cookie-authenticated requests must send `X-CSRF-Token`, compared in
  constant time. Logout is CSRF-protected and revokes the row. Bearer API-key
  requests keep working, skip CSRF and authenticate as `member` on the key's
  project.
- **Roles and project context.** `project_members` carries
  `owner|member|viewer`; roles order `viewer < member < owner`. Cookie sessions
  resolve the project from `X-BV-Project-ID`, or from a single membership when
  the header is absent. Missing membership returns 403, ambiguous context
  returns 400. Project settings, retention purge, members, provider secrets
  and audit endpoints require `owner`; scenario/trace/run writes require
  `member`; reads require `viewer`. Every query stays scoped to the resolved
  project.
- **Rate limits, concurrency and proxy trust.** A Redis Lua fixed-window
  limiter protects login (IP + hashed email, default 5 per 300 s) and
  authenticated writes per project (default 120 per 60 s). A Redis sorted-set
  lease limits in-flight `POST /v1/runs` per project (`max_concurrent_runs` or
  `BV_MAX_CONCURRENT_RUNS`, default 8), released in `finally`. Both fail closed
  with 503 `security-store-unavailable` when Redis is missing or errors;
  exhausted limits return 429 with `Retry-After`. `X-Real-IP` is trusted only
  when `BV_TRUST_PROXY_HEADERS=true`; Caddy overwrites it with the peer address.
- **Spend controls and retention.** Projects gain `kill_switch`,
  `monthly_budget_usd`, `max_cost_per_run_usd`, `retention_days` and
  `max_concurrent_runs`. Idempotent run replays return before policy checks; a
  new run is rejected with 403 `kill-switch-enabled` or 402 `per_run_budget` /
  `monthly_budget`. Costs are the sum of client-reported `cost_usd` values on
  the uploaded repeats because no provider adapters exist yet; these are
  upload gates, not metered invoices, and do not stop local replay. Retention
  purge deletes expired traces, runs (cascading items/steps/verdicts) and
  idempotency keys; global purge also deletes expired audit events and
  dead/revoked sessions. Scenarios, versions, memberships and secrets are
  retained. Purge runs via `bv retention purge`, the owner endpoint, or the
  optional in-process scheduler enabled by `BV_RETENTION_INTERVAL_SECONDS`
  (0 disables it; production and Render templates enable it). (Amended: the
  scheduler runs one global purge at startup and then repeats on the configured
  interval.)
- **Provider secrets.** `provider_secrets` stores AES-256-GCM ciphertext with a
  random 12-byte nonce per write and associated data
  `bv:provider-secret:v1:{project_id}:{provider}`. The key is a base64 32-byte
  `BV_ENCRYPTION_KEY`; absent/invalid keys block writes with 503
  `encryption-not-configured`. The API returns metadata only and never logs the
  plaintext. Providers are limited to `anthropic` and `openai`. Overwrites use
  a fresh nonce; key-version re-encryption is future work.
- **Audit events.** `audit_events` records login/logout globally and project
  actions (`trace.uploaded`, `scenario.created`, `scenario.version_added`,
  `run.uploaded`, `api_key.revoked`, project settings/member/provider-secret
  changes, `retention.purged`) in the same transaction as the action. Metadata
  holds ids, counts and safe fields only, never secrets or raw payloads. The
  owner-only `GET /v1/project/audit` endpoint is keyset-paginated and filtered
  to the caller's project.
- **HTTP and browser hardening.** CORS is off unless `BV_CORS_ORIGINS` is set,
  and accepts only exact `http(s)` origins (no wildcard, path, query or
  userinfo), credentialed, with an explicit header allowlist. Middleware adds
  CSP (`default-src 'none'` on API, relaxed on `/v1/docs`), baseline security
  headers and `Cache-Control: no-store` for `/v1/*`. Caddy applies the console
  CSP and baseline headers in the web image; `deploy/Caddyfile.prod` adds TLS
  and HSTS. The console keeps all session, token and project state in memory;
  it introduces no browser storage for sensitive values. (Amended: project
  selection is no longer persisted to `localStorage` at all.)
- **Frontend.** `LoginScreen` + `AuthProvider` bootstrap `/v1/auth/me`, keep
  CSRF/active project in memory/client config, refresh on 401 and logout on
  Disconnect. A project switcher clears cached queries; viewers get read-only
  chrome; owners get `/settings` with General, Spend, Members, Provider keys
  and Audit log tabs. The existing CSS guard and text-only rendering rules
  remain in force.
- **Deployment and backup.** `deploy/compose.production.yml` runs postgres,
  redis, api and web; only web publishes ports; api is read-only with
  `cap_drop: ALL`, `no-new-privileges` and a healthcheck.
  `deploy/env.production.example` documents required secrets.
  `scripts/backup-postgres.sh` writes a custom-format dump and SHA-256 sidecar
  with private permissions; `scripts/restore-postgres.sh` validates checksum
  and dump header, requires confirmation, then restores. `bv demo seed` fills
  the console with synthetic data for local demos.

Database changes are Alembic revision `0004_security_controls` (new tables,
project columns and check constraints), reversible and covered by migration
tests.

## Consequences

- The console no longer exposes a reusable API key to page scripts; API keys
  remain for automation and are project-scoped and revocable.
- Users must be bootstrapped with the CLI (or `bv demo seed`). That is an
  explicit v1 scope limit, not an invitation system.
- Redis is now on the request hot path for login, authenticated writes and run
  uploads; an unavailable Redis fails closed rather than allowing unlimited
  attempts. Tests use a real Redis container to cover the Lua scripts.
- Budgets and concurrency limits protect the upload plane only. Because replay
  and provider calls do not run on the server, a client can still spend its own
  resources locally, and client-reported costs can be understated until real
  provider adapters meter usage.
- Purge is optional automatically via the single-process scheduler; operators
  can disable it and schedule `bv retention purge` (or an owner call) instead.
  Global purge deletes old audit rows.
- Rotating `BV_ENCRYPTION_KEY` invalidates existing provider ciphertexts;
  secrets must be re-entered until a key-version re-encryption job exists.
- Production Compose, backup and restore are configuration/guard tested only.
  No public demo host, TLS certificate or live database restore was performed
  from this repository; README and SECURITY.md state that limitation.

## Alternatives considered

- **Keep API keys in the console and only add CSP:** simpler, but leaves a
  reusable project credential readable by any same-origin script and gives no
  per-user audit or role boundary.
- **JWT session cookies:** stateless and easy to scale, but logout and
  password-change revocation need a denylist; a server-side session table
  gives immediate revocation and last-seen tracking with the existing Postgres.
- **Header-only CSRF or SameSite=Strict:** SameSite=Lax already blocks most
  cross-site unsafe requests, but an explicit per-session CSRF token protects
  against same-site subdomain cases and makes the contract testable; Strict
  would break top-level return navigations from external links.
- **Fail open when Redis is down:** avoids outages but silently removes login
  and spend/concurrency protections; the spec's security posture favors fail
  closed with a clear 503.
- **Metering provider spend inside the API now:** there are no provider
  adapters and adding token metering would imply server-side model calls; the
  chosen approach gates uploads using the existing `cost_usd` fields and labels
  the limitation everywhere.
