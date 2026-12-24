# ADR 0014: Public read-only guest access (superseded)

- Status: superseded
- Date: 2026-12-24

> Historical decision record. Anonymous project reads, their deployment
> settings, and the guest console session were removed. All project data now
> requires an authenticated user or API key. See the current authentication
> and OAuth behavior in [docs/operations.md](../operations.md).

## Context

The console and hosted demo required signing in with a seeded viewer account
before any run, scenario, comparison or trend could be seen. That adds friction
for a public demo: a visitor who only wants to read the product's data had to
use a shared password. At the same time, the product promise is read-only
regression data for one project, not public writes, API keys, raw traces,
provider secrets, members, project settings or audit events. Authentication
must remain strict for anything presented by the caller: an invalid API key or
stale session cookie must never silently fall back to anonymous access.

## Decision

Add an opt-in, read-only guest context for a single configured project.

- **Configuration.** `BV_PUBLIC_READ_PROJECT_SLUG` (default `None`, disabled)
  names one project by slug; `BV_PUBLIC_READ_RATE_LIMIT` (default 300) and
  `BV_PUBLIC_READ_RATE_WINDOW_SECONDS` (default 60) bound anonymous reads. The
  slug is trimmed, lowercased and validated as 3-60 lowercase letters, digits
  or hyphens at settings load. Compose and Render set it to `demo`; production
  templates leave it commented and off by default.
- **Public routes.** Anonymous visitors can call the read endpoints for runs
  (list, detail, scenario comparison, CSV export), scenarios (list, detail,
  version list, version detail) and trends (project and per-scenario) through a
  new `require_reader` dependency. Writes and every other read stay on
  `require_viewer` / `require_member` / `require_owner`, so API keys, raw
  traces, project settings, members, provider secrets, audit log and all
  mutations return 401 without credentials.
- **Strict credentials.** `require_reader` takes the normal authenticated path
  whenever an `Authorization` header or `bv_session` cookie is present, even if
  it is empty or invalid. Bad credentials get 401; they never downgrade to a
  guest session. Valid API keys and sessions keep their real role and
  permissions; a viewer session and a guest share the read-only surface.
- **Project scoping.** Guest requests resolve the single configured project,
  reject a malformed `X-BV-Project-ID` with 400 `invalid-project-id`, and reject
  a different project id with 403 `project-access-denied`. Cross-project ids in
  paths continue to return 404. If the configured slug does not exist, guest
  reads return 401 rather than exposing anything.
- **Rate limiting.** Guest reads consume a Redis fixed-window limiter keyed by
  client IP, failing closed with 503 when Redis is unavailable and returning
  429 with `Retry-After` when exhausted. `GET /v1/auth/public` reports whether
  public read is enabled and the public project's metadata so the console can
  offer a preview without guessing.
- **Console.** On an anonymous boot (`GET /v1/auth/me` returns 401) the console
  calls `GET /v1/auth/public`; when enabled it enters a read-only guest shell
  labelled "Read-only preview", sends `X-BV-Project-ID` without auth or CSRF
  headers, hides write actions and offers "Sign in". The login screen also keeps
  a "Browse <project> read-only" entry, and signing out returns to the preview.
  Project selection is held in memory only; no project identifier is written
  to browser storage.

## Consequences

- A public deployment (including the one-click Render demo) is readable without
  an account for the seeded demo project, while the demo remains
  non-mutatable by visitors and every non-listed route stays private.
- The public surface is explicitly enumerated by which routes use
  `require_reader`; adding a route there is a deliberate, reviewable change.
- Anonymous reads are rate limited per IP and depend on Redis being available,
  matching the fail-closed behavior of login and write limits.
- The public project must be chosen intentionally. When the variable is unset,
  behavior is identical to before: every read requires authentication.
- Tests: `tests/integration/test_public_read_api.py` covers anonymous reads,
  private routes remaining 401, cross-project isolation, invalid credentials
  not downgrading, project header validation, rate limiting and credential
  precedence; `tests/unit/test_config.py` covers slug and limiter validation;
  `web/src/components/AppShell.test.tsx` covers the guest preview bootstrap,
  preview-to-login transition and sign-out return.

## Alternatives considered

- **Make every project publicly readable:** rejected; one project per
  deployment is enough for a demo and keeps private tenants private by default.
- **Issue a long-lived demo API key to the browser:** rejected; it would put a
  bearer credential in client code and grant write/member scope the demo does
  not need.
- **Fall back to guest on any failed auth:** rejected; swallowing invalid or
  expired credentials hides configuration mistakes and makes tests ambiguous.
