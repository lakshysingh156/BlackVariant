# Security policy and threat model

Blackvariant replays recorded AI agent runs. Traces, scenarios and tool
payloads are attacker-controlled data. This document lists the threats we
design against, the controls for each, and honestly marks what is implemented
today (Milestone 1) versus planned.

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
| 1 | Malicious traces | Pydantic validation of every payload; size and JSON depth limits; never `eval`, `exec` or `pickle`; UI renders data as text, never as raw HTML | Done M1: strict schema, 256 KiB cap, depth 32, 200 steps, 40-char tags; UI rendering rules M3+ |
| 2 | Leaked secrets in traces | Redaction of known secret shapes before storage and in logs; raw trace content never logged; retention and deletion controls | Done M1: SDK redacts at finalize with key-name rules + credential regexes, log redaction in `redaction.py`, logs never include trace bodies; retention and deletion M7 |
| 3 | Compromised API key | API keys shown once, stored hashed, project-scoped, revocable, with last-used time; write endpoints rate limited; audit log | Done M1: SHA-256 hash at rest, shown once (CLI-only creation), revocable, `last_used_at`, project scope; rate limiting and audit log M7 |
| 4 | Cross-project data access | Role model owner/member/viewer; every query project-scoped; tests proving cross-project isolation; session cookies HttpOnly, Secure, SameSite with CSRF protection, argon2id passwords, login rate limiting | Project scoping + isolation tests Done M1; roles, sessions, CSRF, login rate limiting M7 |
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

## Implemented in Milestone 1 (trace ingest)

- Trace payloads are validated by strict Pydantic models (`extra="forbid"`);
  a body that tries to set `project_id` or other server-owned fields is
  rejected with 422.
- Size and depth limits before validation: 256 KiB body cap (also checked
  against `Content-Length`, returning 413), JSON depth 32, at most 200 steps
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

## Planned hardening (Milestone 7)

- Session auth, CSRF, role checks (owner/member/viewer), login rate limiting
  and argon2id passwords.
- Rate limits on write endpoints.
- Provider key encryption at rest (AES-GCM, key from environment), never
  logged, never returned by the API.
- Spend budgets, concurrency caps and kill switch.
- Strict CORS allowlist.
- CSP for the web app, audit log, retention policy, backups.
- A test that fails if any outbound network call other than the provider
  interface occurs.

Items marked planned are TODO, not implemented. Each will be linked to its
test when it lands.
