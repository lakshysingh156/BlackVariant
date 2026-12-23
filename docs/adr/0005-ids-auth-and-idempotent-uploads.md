# ADR 0005: UUIDv7, keyset pagination, API key auth and idempotent uploads

- Status: accepted
- Date: 2026-12-23

## Context

The spec requires UUIDv7 ids, cursor pagination, idempotency keys on uploads,
API keys stored hashed and scoped to one project, and RFC 7807 errors. It also
says not to add dependencies without approval.

## Decision

- **UUIDv7** is implemented in `src/blackvariant/ids.py` (RFC 9562: 48-bit
  Unix milliseconds, 12-bit monotonic sequence, version 7, variant 10, 62
  random bits) rather than pulling in a library. The sequence makes ids
  strictly increasing within a process.
- **Pagination** lists traces by keyset on `(created_at, id)` with an opaque
  base64url cursor (`{"c": iso8601, "i": uuid}`). Filters: `agent`, `status`,
  `order=newest|oldest`, `limit` 1..100. A malformed cursor returns 400
  `urn:blackvariant:problem:invalid-cursor`.
- **API keys**: `bv_` + `secrets.token_urlsafe(32)`. Only the SHA-256 hex
  digest is stored plus a 12-character display prefix. Plaintext is shown once
  at creation. `authenticate_api_key` rejects revoked keys and updates
  `last_used_at` on every successful use. Keys are project-scoped; every
  repository query takes `project_id`.
- **Key creation is CLI-only in M1** (`bv keys create PROJECT_ID`). The HTTP
  API exposes list and revoke (`GET /v1/api-keys`, `DELETE
  /v1/api-keys/{id}`) and never returns a secret. Creating keys over HTTP
  needs the session/role model from M7.
- **Idempotency** on `POST /v1/traces`: `Idempotency-Key` header required
  (`[A-Za-z0-9._:-]{1,128}`), request body hashed with SHA-256. Same key and
  same hash replays the original response (200 + `Idempotent-Replayed: true`);
  same key with a different body returns 409
  `urn:blackvariant:problem:idempotency-conflict`. A unique constraint on
  `(project_id, key)` resolves races; the loser re-reads the winner's row.
- **SHA-256, not argon2id, for API keys** because keys are 256-bit random
  tokens; argon2id is reserved for user passwords in M7. Keys are not
  reversible and cannot be recovered.

## Consequences

- No new dependency for UUIDs.
- Deleting a trace sets `idempotency_keys.trace_id` to NULL; a replay of that
  key then acts as a fresh request. Acceptable until retention exists (M7).
- Rate limiting on write endpoints is not implemented yet (M7), so a stolen
  key can be used without throttling until then.
