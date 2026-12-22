# Security policy and threat model

Blackvariant replays recorded AI agent runs. Traces, scenarios and tool
payloads are attacker-controlled data. This document lists the threats we
design against, the controls for each, and honestly marks what is implemented
today (Milestone 0) versus planned.

Report vulnerabilities privately to the maintainers through GitHub security
advisories on this repository. Do not open a public issue for a vulnerability.

## Core design constraints

- The server never executes user agent code. Agent code runs only in the
  user's process (laptop or CI). See ADR 0002.
- The simulator never touches real systems: any tool classified as write-class
  must resolve to a fake implementation; otherwise the run raises
  `RealSideEffectError` and fails.
- The server performs no outbound requests to user-supplied URLs (no SSRF
  surface). The only outbound calls are to the configured LLM provider.

## Threats and controls

| # | Threat | Controls | Status |
|---|---|---|---|
| 1 | Malicious traces | Pydantic validation of every payload; size and JSON depth limits; never `eval`, `exec` or `pickle`; UI renders data as text, never as raw HTML | Planned M1 (schema), M7 (limits) |
| 2 | Leaked secrets in traces | Redaction of known secret shapes before storage and in logs; raw trace content never logged; retention and deletion controls | Log redaction in M0 (`src/blackvariant/redaction.py`); trace redaction M1; retention M7 |
| 3 | Compromised API key | API keys shown once, stored hashed, project-scoped, revocable, with last-used time; write endpoints rate limited; audit log | Planned M1, M7 |
| 4 | Cross-project data access | Role model owner/member/viewer; every query project-scoped; tests proving cross-project isolation; session cookies HttpOnly, Secure, SameSite with CSRF protection, argon2id passwords, login rate limiting | Planned M7 (roles, sessions); project scoping from M1 |
| 5 | Prompt injection in traced content | Judge and replay calls treat trace content as data: structured outputs, no tools exposed to the judge, no secrets in the prompt context | Planned M3 judge / M7 review |
| 6 | Runaway LLM spend | Per-run and per-project token and cost budgets, max repeats, concurrency caps, project kill switch | Planned M7 |

## Implemented in Milestone 0

- Request ids on every response; unhandled errors return RFC 7807 problem
  documents with no stack traces or internal messages.
- Baseline response headers: `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`. Caddy adds the same
  baseline for the web build.
- Log redaction processor for secrets in structured log values.
- Configuration from environment only; URLs validated; no secrets in code.
- Containers run as non-root (`uid 10001`) with pinned base images.
- Web build enforces a strict TypeScript config, and a guard test rejects
  CSS that relies on gradients, shadows, backdrop filters or blur.
- Supply chain: `uv.lock` and `package-lock.json` committed; Dependabot for
  uv, npm, GitHub Actions and docker-compose; CI runs `pip-audit`,
  `npm audit`, gitleaks and CodeQL.

## Planned hardening (Milestone 7)

- Authentication, sessions, CSRF, role checks and cross-project isolation
  tests.
- API key hashing and revocation.
- Trace size limits and redaction at ingest.
- Provider key encryption at rest (AES-GCM, key from environment), never
  logged, never returned by the API.
- Spend budgets, concurrency caps and kill switch.
- Strict CORS allowlist and write-endpoint rate limits.
- CSP for the web app, audit log, retention policy, backups.
- A test that fails if any outbound network call other than the provider
  interface occurs.

Items marked planned are TODO, not implemented. Each will be linked to its
test when it lands.
